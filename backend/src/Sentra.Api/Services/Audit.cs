using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;

namespace Sentra.Api.Services;

public record Actor(string Kind, string? Id)
{
    public static Actor System { get; } = new("system", null);
    public static Actor Gateway(string keyId) => new("gateway", keyId);
    public static Actor Human(string userId) => new("human", userId);
}

public static class AuditLog
{
    public static void Add(SentraDb db, DateTime at, Incident i, string action, Actor by, string? reason, IncidentStatus? from = null) =>
        db.Audit.Add(new AuditEntry
        {
            EventId = i.EventId, EntityType = "incident", EntityId = i.Id, Action = action,
            FromStatus = from is { } f ? Name(f) : null, ToStatus = Name(i.Status),
            ActorKind = by.Kind, ActorId = by.Id, Reason = reason, At = at,
            Snapshot = JsonSerializer.Serialize(i.Dto(), Json.Options),
        });

    public static void Add(SentraDb db, DateTime at, Staff s, string action, Actor by, string? reason) =>
        db.Audit.Add(new AuditEntry
        {
            EventId = s.EventId, EntityType = "staff", EntityId = s.Id, Action = action, ToStatus = Name(s.Status),
            ActorKind = by.Kind, ActorId = by.Id, Reason = reason, At = at, Snapshot = JsonSerializer.Serialize(s.Dto(), Json.Options),
        });

    public static string Name<T>(T e) where T : struct, Enum => JsonNamingPolicy.SnakeCaseLower.ConvertName(e.ToString());
}

/// request_id idempotency (integration-decisions.md): same id + same payload replays the first answer; another payload is a 409.
public class Idempotency(SentraDb db, TimeProvider clock)
{
    public async Task<IResult> Run(Guid requestId, string operation, object payload, Func<Task<(int Status, object Body)>> action)
    {
        var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(operation + "\n" + JsonSerializer.Serialize(payload, Json.Options))));
        var seen = await db.ProcessedRequests.FindAsync(requestId);
        if (seen is not null)
            return seen.Operation == operation && seen.PayloadHash == hash
                ? Results.Content(seen.ResponseJson, "application/json", Encoding.UTF8, seen.StatusCode)
                : Http.Error(409, "idempotency_conflict", "This request_id was already used with a different payload.");
        var (status, body) = await action();
        var json = JsonSerializer.Serialize(body, Json.Options);
        if (status < 500)
        {
            db.ChangeTracker.Clear(); // the action already saved or rolled back its own changes
            db.ProcessedRequests.Add(new ProcessedRequest { RequestId = requestId, Operation = operation, PayloadHash = hash, StatusCode = status, ResponseJson = json, At = clock.GetUtcNow().UtcDateTime });
            try { await db.SaveChangesAsync(); } catch (DbUpdateException) { /* a parallel duplicate won the race; its answer is the same */ }
        }
        return Results.Content(json, "application/json", Encoding.UTF8, status);
    }
}

public static class Http
{
    public static IResult Error(int status, string code, string message) => Results.Json(new ErrorDto(code, message), Json.Options, statusCode: status);
    public static (int, object) Fail(int status, string code, string message) => (status, new ErrorDto(code, message));
}
