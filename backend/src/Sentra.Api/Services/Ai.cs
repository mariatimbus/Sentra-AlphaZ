using System.Net.Http.Json;
using System.Text.Json;
using System.Threading.Channels;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;

namespace Sentra.Api.Services;

/// Local AI service (M3, shared/api/ai.openapi.yaml). Short timeout; any failure means "no proposal" and the manual flow continues (M2-14).
public class AiClient(HttpClient http, ILogger<AiClient> log)
{
    public async Task<JsonElement?> Analyze(Message m, CancellationToken ct = default)
    {
        try
        {
            var res = await http.PostAsJsonAsync("analyze", new { message = m.Dto() }, Json.Options, ct);
            if (!res.IsSuccessStatusCode) { log.LogWarning("AI analyze answered {Status}", (int)res.StatusCode); return null; }
            var doc = await res.Content.ReadFromJsonAsync<JsonElement>(ct);
            // every AI result is a proposal: refuse anything that does not say so
            return doc.TryGetProperty("requires_human_review", out var r) && r.ValueKind == JsonValueKind.True ? doc : null;
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException) { log.LogInformation("AI analyze unavailable: {Reason}", e.Message); return null; }
    }

    public async Task<DispatchDto?> Dispatch(Incident i, IEnumerable<Staff> staff, CancellationToken ct = default)
    {
        try
        {
            var res = await http.PostAsJsonAsync("dispatch", new { incident = i.Dto(), staff = staff.Select(s => s.Dto()) }, Json.Options, ct);
            if (!res.IsSuccessStatusCode) return null;
            var d = await res.Content.ReadFromJsonAsync<DispatchDto>(Json.Options, ct);
            return d is { RequiresHumanReview: true } && d.IncidentId == i.Id ? d : null;
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException or NotSupportedException) { log.LogInformation("AI dispatch unavailable: {Reason}", e.Message); return null; }
    }
}

/// Rule-based fallback when the AI service is down: matching role, available, fresh position, nearest first. Same output shape.
public static class DispatchRules
{
    public static DispatchDto Rank(Incident i, IReadOnlyList<Staff> staff, IReadOnlyDictionary<Guid, Zone> zones, Event ev, DateTime now)
    {
        var target = Point(i.Location, zones);
        var roles = Roles.For[i.Category];
        var ok = new List<(Staff S, double? D)>();
        var excluded = new List<DispatchExcluded>();
        foreach (var s in staff)
        {
            string? why = !s.Roles.Intersect(roles).Any() ? $"Role does not match {AuditLog.Name(i.Category)}"
                : s.Status != StaffStatus.Available ? $"Status: {AuditLog.Name(s.Status)}"
                : (now - s.Location.ObservedAt).TotalSeconds > ev.StaleLocationSeconds ? "Position is stale, reachability unknown"
                : null;
            if (why is null) ok.Add((s, Distance(target, Point(s.Location, zones))));
            else if (s.Roles.Intersect(roles).Any()) excluded.Add(new DispatchExcluded(s.Id, [why])); // only list people who were plausible
        }
        var ranked = ok.OrderBy(x => x.D ?? double.MaxValue).Select((x, n) =>
        {
            var reasons = new List<string> { $"Role {string.Join("/", x.S.Roles.Intersect(roles))}, available", x.D is { } d ? $"About {Math.Round(d)} m away (straight line)" : "Distance unknown" };
            if (x.S.Qualifications.Count > 0) reasons.Add($"Qualifications: {string.Join(", ", x.S.Qualifications)}");
            return new DispatchCandidate(x.S.Id, n + 1, reasons);
        }).ToList();
        return new DispatchDto(i.EventId, i.Id, ranked, excluded, true, now);
    }

    private static (double Lat, double Lon)? Point(Location l, IReadOnlyDictionary<Guid, Zone> zones) =>
        l.Latitude is { } la && l.Longitude is { } lo ? (la, lo) : l.ZoneId is { } z && zones.TryGetValue(z, out var zone) ? (zone.Latitude, zone.Longitude) : null;

    /// haversine, metres
    public static double? Distance((double Lat, double Lon)? a, (double Lat, double Lon)? b)
    {
        if (a is not { } p || b is not { } q) return null;
        const double R = 6_371_000;
        double rad(double d) => d * Math.PI / 180;
        var h = Math.Pow(Math.Sin(rad(q.Lat - p.Lat) / 2), 2) + Math.Cos(rad(p.Lat)) * Math.Cos(rad(q.Lat)) * Math.Pow(Math.Sin(rad(q.Lon - p.Lon) / 2), 2);
        return 2 * R * Math.Asin(Math.Sqrt(h));
    }
}

/// Messages are analysed in the background so senders and the gateway never wait on the AI.
public class AiQueue : BackgroundService
{
    private readonly System.Threading.Channels.Channel<Guid> _q = System.Threading.Channels.Channel.CreateBounded<Guid>(new BoundedChannelOptions(500) { FullMode = BoundedChannelFullMode.DropOldest });
    private readonly IServiceScopeFactory _scopes;
    private readonly ILogger<AiQueue> _log;
    public AiQueue(IServiceScopeFactory scopes, ILogger<AiQueue> log) { _scopes = scopes; _log = log; }

    public void Enqueue(Guid messageId) => _q.Writer.TryWrite(messageId);

    protected override async Task ExecuteAsync(CancellationToken stop)
    {
        await foreach (var id in _q.Reader.ReadAllAsync(stop))
        {
            try
            {
                using var scope = _scopes.CreateScope();
                var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
                var m = await db.Messages.FindAsync([id], stop);
                if (m is null) continue;
                var analysis = await scope.ServiceProvider.GetRequiredService<AiClient>().Analyze(m, stop);
                if (analysis is not { } a) continue;
                db.AiAnalyses.Add(new AiAnalysisRecord { Id = Guid.NewGuid(), EventId = m.EventId, SourceMessageId = m.Id, Json = a.GetRawText(), CreatedAt = DateTime.UtcNow });
                await db.SaveChangesAsync(stop);
                await scope.ServiceProvider.GetRequiredService<Notifier>().AiAnalysisSuggested(m.EventId, a);
            }
            catch (Exception e) when (e is not OperationCanceledException) { _log.LogWarning(e, "AI analysis of {Message} failed", id); }
        }
    }
}

public class EscalationEngine(IServiceScopeFactory scopes, IConfiguration cfg, ILogger<EscalationEngine> log) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stop)
    {
        if (!cfg.GetValue("Escalation:Enabled", true)) return;
        var every = TimeSpan.FromSeconds(cfg.GetValue("Escalation:TickSeconds", 5));
        while (!stop.IsCancellationRequested)
        {
            try
            {
                using var scope = scopes.CreateScope();
                var n = await scope.ServiceProvider.GetRequiredService<Incidents>().Escalate();
                if (n > 0) log.LogInformation("Escalated {Count} incident(s)", n);
            }
            catch (Exception e) when (e is not OperationCanceledException) { log.LogError(e, "Escalation tick failed"); }
            await Task.Delay(every, stop);
        }
    }
}
