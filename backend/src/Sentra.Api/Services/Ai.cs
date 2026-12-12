using System.Net.Http.Json;
using System.Text.Json;
using System.Threading.Channels;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;

namespace Sentra.Api.Services;

public enum AiOutcome { Ok, Unavailable, Misconfigured, ContractViolation }
public record AiResult<T>(T? Value, AiOutcome Outcome) where T : struct;
public record AiAdvice(DispatchDto? Value, AiOutcome Outcome);

/// Operator-visible state of the integration with M3: ok, degraded (transient), misconfigured (permanent) or contract_violation.
/// A permanent or contract failure never looks like a success; it clears only after a valid answer.
public sealed class AiHealth(TimeProvider clock)
{
    private readonly object _gate = new();
    private DateTime _lastCall = DateTime.MinValue;
    public string State { get; private set; } = "unknown";
    public DateTime? Since { get; private set; }
    public int ConsecutiveFailures { get; private set; }
    public int ContractViolations { get; private set; }

    public void Report(AiOutcome o)
    {
        lock (_gate)
        {
            var next = o switch { AiOutcome.Ok => "ok", AiOutcome.Unavailable => "degraded", AiOutcome.Misconfigured => "misconfigured", _ => "contract_violation" };
            if (next != State) { State = next; Since = clock.GetUtcNow().UtcDateTime; }
            ConsecutiveFailures = o == AiOutcome.Ok ? 0 : ConsecutiveFailures + 1;
            if (o == AiOutcome.ContractViolation) ContractViolations++;
        }
    }

    /// A permanent failure is not retried until the configuration or the request changes; one low-rate probe every 30 s is allowed.
    public bool SkipCall()
    {
        lock (_gate)
        {
            var now = clock.GetUtcNow().UtcDateTime;
            if (State != "misconfigured" || now - _lastCall >= TimeSpan.FromSeconds(30)) { _lastCall = now; return false; }
            return true;
        }
    }

    public object Snapshot() { lock (_gate) return new { state = State, since = Since, consecutive_failures = ConsecutiveFailures, contract_violations = ContractViolations }; }
}

/// Section 8 of docs/contracts/ai-integration.md: every answer is checked before it is used; the first failed rule rejects the whole answer.
public static class AiContract
{
    private static readonly HashSet<string> AnalysisProps = ["id", "event_id", "source_message_id", "is_incident", "category", "priority_suggestion", "reported_location",
        "recommended_department", "missing_fields", "explanation", "confidence", "requires_human_review", "model_version", "created_at"];
    private static readonly string[] Categories = ["medical", "security", "fire_safety", "crowd", "infrastructure", "logistics", "other"];
    private static readonly string[] Priorities = ["critical", "urgent", "normal", "low"];

    public static string? Analysis(JsonElement a, Message m)
    {
        if (a.ValueKind != JsonValueKind.Object) return "not an object";
        var names = a.EnumerateObject().Select(x => x.Name).ToList();
        if (names.Any(n => !AnalysisProps.Contains(n))) return "unknown property";
        if (AnalysisProps.Any(n => !names.Contains(n))) return "missing property";
        if (!Guid(a, "id", out _) || !Guid(a, "event_id", out var ev) || !Guid(a, "source_message_id", out var src)) return "bad identifier";
        if (ev != m.EventId) return "event mismatch";
        if (src != m.Id) return "source message mismatch";
        if (a.GetProperty("is_incident").ValueKind is not (JsonValueKind.True or JsonValueKind.False)) return "is_incident";
        if (a.GetProperty("requires_human_review").ValueKind != JsonValueKind.True) return "requires_human_review";
        if (!OneOfOrNull(a.GetProperty("category"), Categories) || !OneOfOrNull(a.GetProperty("priority_suggestion"), Priorities)) return "vocabulary";
        foreach (var n in new[] { "reported_location", "recommended_department" })
            if (a.GetProperty(n).ValueKind is not (JsonValueKind.String or JsonValueKind.Null)) return n;
        if (a.GetProperty("missing_fields") is not { ValueKind: JsonValueKind.Array } mf || mf.EnumerateArray().Any(x => x.ValueKind != JsonValueKind.String || x.GetString() is not { Length: > 0 })) return "missing_fields";
        if (a.GetProperty("explanation") is not { ValueKind: JsonValueKind.String } ex || string.IsNullOrEmpty(ex.GetString())) return "explanation";
        if (a.GetProperty("model_version") is not { ValueKind: JsonValueKind.String } mv || string.IsNullOrEmpty(mv.GetString())) return "model_version";
        var conf = a.GetProperty("confidence");
        if (conf.ValueKind != JsonValueKind.Null && (conf.ValueKind != JsonValueKind.Number || conf.GetDouble() is < 0 or > 1)) return "confidence";
        if (a.GetProperty("created_at") is not { ValueKind: JsonValueKind.String } ca || ca.GetString() is not { } t || !t.EndsWith('Z') || !DateTime.TryParse(t, out _)) return "created_at";
        return null;
    }

    public static string? Summary(JsonElement a, Guid eventId, string snapshotId)
    {
        if (a.ValueKind != JsonValueKind.Object) return "not an object";
        foreach (var n in new[] { "snapshot_id", "event_id", "as_of", "summary_version", "requires_human_review", "provenance", "observed", "derived", "experimental", "unavailable_sections" })
            if (!a.TryGetProperty(n, out _)) return $"missing {n}";
        if (a.GetProperty("snapshot_id").GetString() != snapshotId) return "snapshot mismatch";
        if (!Guid(a, "event_id", out var ev) || ev != eventId) return "event mismatch";
        if (a.GetProperty("requires_human_review").ValueKind != JsonValueKind.True) return "requires_human_review";
        if (a.GetProperty("derived").ValueKind != JsonValueKind.Object || a.GetProperty("derived").GetProperty("briefing").ValueKind != JsonValueKind.String) return "briefing";
        return null;
    }

    public static string? Dispatch(DispatchDto d, Incident i, IReadOnlyList<Staff> roster)
    {
        if (d.EventId != i.EventId || d.IncidentId != i.Id) return "identity mismatch";
        if (!d.RequiresHumanReview) return "requires_human_review";
        if (d.Candidates is null || d.Excluded is null) return "missing candidates or excluded";
        var byId = roster.ToDictionary(s => s.Id);
        var seen = new HashSet<Guid>();
        var expectedRank = 1;
        foreach (var c in d.Candidates)
        {
            if (!byId.TryGetValue(c.StaffId, out var s)) return "candidate outside the roster";
            if (!seen.Add(c.StaffId)) return "duplicate person";
            if (c.Rank != expectedRank++) return "ranks are not 1..n in order";
            if (c.Reasons is not { Count: > 0 } || c.Reasons.Any(string.IsNullOrWhiteSpace)) return "empty reason";
            // the authoritative policy decides who may be advised; an answer that ranks someone it would not rank is rejected
            if (DispatchPolicy.Blockers(i, s).Count > 0) return "candidate ineligible under the approved policy";
        }
        foreach (var x in d.Excluded)
        {
            if (!byId.ContainsKey(x.StaffId)) return "excluded person outside the roster";
            if (!seen.Add(x.StaffId)) return "duplicate person";
            if (x.Reasons is not { Count: > 0 } || x.Reasons.Any(string.IsNullOrWhiteSpace)) return "empty reason";
        }
        return seen.Count == roster.Count ? null : "submitted person missing from both lists";
    }

    private static bool Guid(JsonElement o, string n, out Guid g) { g = default; return o.GetProperty(n) is { ValueKind: JsonValueKind.String } v && System.Guid.TryParse(v.GetString(), out g); }
    private static bool OneOfOrNull(JsonElement v, string[] allowed) => v.ValueKind == JsonValueKind.Null || (v.ValueKind == JsonValueKind.String && allowed.Contains(v.GetString()));
}

/// Local AI service (M3, shared/api/ai.openapi.yaml). Short timeout; any failure means "no proposal" and the manual flow continues (M2-14).
/// Failures are classified (docs/contracts/ai-integration.md section 9) and reported to AiHealth; logs carry status and operation only.
public class AiClient(HttpClient http, AiHealth health, ILogger<AiClient> log)
{
    public async Task<AiResult<JsonElement>> Analyze(Message m, CancellationToken ct = default)
    {
        var (body, outcome) = await Post("analyze", new { message = m.Dto() }, ct);
        if (body is not { } text) return Done<JsonElement>(null, outcome, "analyze");
        try
        {
            using var doc = JsonDocument.Parse(text);
            if (AiContract.Analysis(doc.RootElement, m) is { } why) { log.LogWarning("AI analyze answer rejected: {Rule}", why); return Done<JsonElement>(null, AiOutcome.ContractViolation, "analyze"); }
            return Done<JsonElement>(doc.RootElement.Clone(), AiOutcome.Ok, "analyze");
        }
        catch (JsonException) { return Done<JsonElement>(null, AiOutcome.ContractViolation, "analyze"); }
    }

    /// Situation summary of a snapshot the hub built from its own records (contract 0.3.0). The answer is validated before it is shown.
    public async Task<AiResult<JsonElement>> Summarize(Guid eventId, string snapshotId, object request, CancellationToken ct = default)
    {
        var (body, outcome) = await Post("summary", request, ct);
        if (body is not { } text) return Done<JsonElement>(null, outcome, "summary");
        try
        {
            using var doc = JsonDocument.Parse(text);
            if (AiContract.Summary(doc.RootElement, eventId, snapshotId) is { } why) { log.LogWarning("AI summary answer rejected: {Rule}", why); return Done<JsonElement>(null, AiOutcome.ContractViolation, "summary"); }
            return Done<JsonElement>(doc.RootElement.Clone(), AiOutcome.Ok, "summary");
        }
        catch (Exception e) when (e is JsonException or KeyNotFoundException or InvalidOperationException) { return Done<JsonElement>(null, AiOutcome.ContractViolation, "summary"); }
    }

    public async Task<AiAdvice> Dispatch(Incident i, IReadOnlyList<Staff> staff, CancellationToken ct = default)
    {
        var (body, outcome) = await Post("dispatch", new { incident = i.Dto(), staff = staff.Select(s => s.Dto()) }, ct);
        if (body is not { } text) { Done<int>(null, outcome, "dispatch"); return new AiAdvice(null, outcome); }
        try
        {
            var d = JsonSerializer.Deserialize<DispatchDto>(text, Json.Options);
            if (d is null || AiContract.Dispatch(d, i, staff) is { } why)
            {
                log.LogWarning("AI dispatch answer rejected: {Rule}", d is null ? "empty" : AiContract.Dispatch(d, i, staff));
                health.Report(AiOutcome.ContractViolation);
                return new AiAdvice(null, AiOutcome.ContractViolation);
            }
            health.Report(AiOutcome.Ok);
            return new AiAdvice(d, AiOutcome.Ok); // a valid answer with no candidates is a complete answer
        }
        catch (Exception e) when (e is JsonException or NotSupportedException) { health.Report(AiOutcome.ContractViolation); return new AiAdvice(null, AiOutcome.ContractViolation); }
    }

    private AiResult<T> Done<T>(T? value, AiOutcome outcome, string op) where T : struct
    {
        health.Report(outcome);
        if (outcome != AiOutcome.Ok) log.LogInformation("AI {Operation}: {Outcome}", op, outcome);
        return new AiResult<T>(value, outcome);
    }

    /// 200 with a JSON body → text; everything else is classified: 408/5xx and transport errors are transient, other 4xx permanent, any other 2xx/3xx a contract violation.
    private async Task<(string? Body, AiOutcome Outcome)> Post(string path, object payload, CancellationToken ct)
    {
        if (health.SkipCall()) return (null, AiOutcome.Misconfigured);
        try
        {
            using var res = await http.PostAsJsonAsync(path, payload, Json.Options, ct);
            var status = (int)res.StatusCode;
            if (status == 200)
            {
                if (res.Content.Headers.ContentType?.MediaType != "application/json") return (null, AiOutcome.ContractViolation);
                return (await res.Content.ReadAsStringAsync(ct), AiOutcome.Ok);
            }
            log.LogInformation("AI {Operation} answered {Status}", path, status);
            return (null, status is 408 or >= 500 ? AiOutcome.Unavailable : status is >= 400 ? AiOutcome.Misconfigured : AiOutcome.ContractViolation);
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or IOException) { log.LogInformation("AI {Operation} unavailable", path); return (null, AiOutcome.Unavailable); }
    }
}

/// One eligibility policy for AI advice, the fallback and assignment (docs/contracts/ai-integration.md section 6.2).
/// Medical incidents need the role medical_responder AND the qualification first_aid, with no override. Other categories have no approved policy.
/// Position freshness and quality never decide eligibility; they only order candidates.
public static class DispatchPolicy
{
    public static List<string> Blockers(Incident i, Staff s)
    {
        var r = new List<string>();
        if (i.Status is IncidentStatus.Resolved or IncidentStatus.Cancelled) r.Add($"INCIDENT_CLOSED: incident status is {AuditLog.Name(i.Status)}.");
        if (s.EventId != i.EventId) r.Add("EVENT_MISMATCH: staff member belongs to another event.");
        if (s.Status != StaffStatus.Available) r.Add($"NOT_AVAILABLE: status is {AuditLog.Name(s.Status)}.");
        if (i.Category != Category.Medical) r.Add($"POLICY_UNDEFINED: no approved requirements for category {AuditLog.Name(i.Category)}.");
        else
        {
            if (!s.Roles.Contains("medical_responder")) r.Add("ROLE_MISSING: medical_responder.");
            if (!s.Qualifications.Contains("first_aid")) r.Add("QUALIFICATION_MISSING: first_aid.");
        }
        return r;
    }
}

/// Fallback when the AI service cannot answer: the same policy, same output shape. Distance appears only between usable coordinates; nothing is derived from a zone centre.
public static class DispatchRules
{
    public static DispatchDto Rank(Incident i, IReadOnlyList<Staff> staff, Event ev, DateTime now)
    {
        var eligible = staff.Where(s => DispatchPolicy.Blockers(i, s).Count == 0).ToList();
        var excluded = staff.Where(s => DispatchPolicy.Blockers(i, s).Count > 0).Select(s => new DispatchExcluded(s.Id, DispatchPolicy.Blockers(i, s))).ToList();
        var target = Usable(i.Location, now, Math.Max(900, ev.StaleLocationSeconds));
        var scored = target is not null && eligible.All(s => Usable(s.Location, now, ev.StaleLocationSeconds) is not null);
        var ordered = scored
            ? eligible.Select(s => (S: s, D: Distance(target, Usable(s.Location, now, ev.StaleLocationSeconds))!.Value)).OrderBy(x => x.D).ThenBy(x => x.S.Id).ToList()
            : eligible.OrderBy(s => s.Id).Select(s => (S: s, D: double.NaN)).ToList();
        var ranked = ordered.Select((x, n) => new DispatchCandidate(x.S.Id, n + 1, scored
            ? [$"ELIGIBLE: available, role {string.Join("/", x.S.Roles.Where(r => r == "medical_responder"))}, qualifications first_aid.",
               $"GEOMETRIC_DISTANCE_ORDER: approximately {Math.Round(x.D, 1).ToString("0.0", System.Globalization.CultureInfo.InvariantCulture)} m between usable reported coordinates. Rank uses geometric distance only."]
            : [$"ELIGIBLE: available, role {string.Join("/", x.S.Roles.Where(r => r == "medical_responder"))}, qualifications first_aid.",
               "UNSCORED_ORDER: a position is missing, stale or inaccurate, so no distance is shown; listed in identifier order."])).ToList();
        return new DispatchDto(i.EventId, i.Id, ranked, excluded, true, now);
    }

    /// A position is usable for ordering when it has coordinates, is not in the future, is fresh enough and reports an accuracy of at most 50 m.
    private static (double Lat, double Lon)? Usable(Location l, DateTime now, int maxAgeSeconds) =>
        l.Latitude is { } la && l.Longitude is { } lo && l.ObservedAt <= now && (now - l.ObservedAt).TotalSeconds <= maxAgeSeconds && l.AccuracyM is <= 50 ? (la, lo) : null;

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
                var result = await scope.ServiceProvider.GetRequiredService<AiClient>().Analyze(m, stop);
                if (result.Value is not { } a) continue; // the original message is already stored and delivered; a gap stays a gap
                db.AiAnalyses.Add(new AiAnalysisRecord { Id = Guid.NewGuid(), EventId = m.EventId, SourceMessageId = m.Id, Json = a.GetRawText(), CreatedAt = DateTime.UtcNow });
                await db.SaveChangesAsync(stop);
                await scope.ServiceProvider.GetRequiredService<Notifier>().AiAnalysisSuggested(m, a);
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
