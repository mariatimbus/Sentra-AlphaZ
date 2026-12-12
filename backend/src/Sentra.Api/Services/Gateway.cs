using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;

namespace Sentra.Api.Services;

// shared/protocols/gateway.md. Timestamps, priority and payload stay strings so the MAC covers exactly what the phone sent.
public class GatewayBatch { public required string GatewayId { get; init; } public required List<Envelope> Envelopes { get; init; } }
public class Envelope
{
    public required int ProtocolVersion { get; init; }
    public required Guid MessageId { get; init; }
    public required Guid EventId { get; init; }
    public required Guid SenderId { get; init; }
    public Guid? RecipientId { get; init; }
    public Guid? ChannelId { get; init; }
    public required string Type { get; init; }
    public required string Priority { get; init; }
    public required string CreatedAt { get; init; }
    public required string ExpiresAt { get; init; }
    public required int HopLimit { get; init; }
    public required string Payload { get; init; }
    public required string KeyId { get; init; }
    public required string AuthenticationTag { get; init; }

    public string Canonical() => string.Join('\n', ProtocolVersion, MessageId.ToString("D"), EventId.ToString("D"), SenderId.ToString("D"),
        RecipientId?.ToString("D") ?? "", ChannelId?.ToString("D") ?? "", Type, Priority, CreatedAt, ExpiresAt, Payload);
}
public record EnvelopeResult(Guid MessageId, string Result, string? Reason);

file class MessagePayload { public required string Body { get; init; } }
file class ReportPayload { public Guid? IncidentId { get; init; } public Category? Category { get; init; } public string? Description { get; init; } public LocationDto? Location { get; init; } }
file class StatusPayload { public required StaffStatus Status { get; init; } }
file class LocationPayload { public required LocationDto Location { get; init; } }
file class AckPayload { public required Guid MessageId { get; init; } }
file class IncidentAckPayload { public required Guid IncidentId { get; init; } public required bool Accepted { get; init; } public string? Reason { get; init; } public required int ExpectedVersion { get; init; } }

/// A gateway key is bound to the event(s) it may address (Gateway:KeyEvents:{keyId}, comma-separated UUIDs). An unbound key addresses nothing.
public static class GatewayKeys
{
    public static bool MayAddress(IConfiguration cfg, string keyId, Guid eventId) =>
        (cfg[$"Gateway:KeyEvents:{keyId}"] ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Any(x => Guid.TryParse(x, out var g) && g == eventId);
}

/// BLE gateway intake (M2-13): authenticate first, then expiry, then dedupe on (event_id, message_id), then process.
public class Gateway(SentraDb db, Incidents incidents, Notifier notify, AiQueue ai, IConfiguration cfg, TimeProvider clock)
{
    public const int ProtocolVersion = 1;
    private static readonly TimeSpan MaxClockSkew = TimeSpan.FromMinutes(5);
    private DateTime Now => clock.GetUtcNow().UtcDateTime;

    public static string Sign(Envelope e, byte[] key) => Base64Url(HMACSHA256.HashData(key, Encoding.UTF8.GetBytes(e.Canonical())));
    private static string Base64Url(byte[] b) => Convert.ToBase64String(b).TrimEnd('=').Replace('+', '-').Replace('/', '_');

    public async Task<List<EnvelopeResult>> Accept(GatewayBatch batch)
    {
        var results = new List<EnvelopeResult>();
        foreach (var e in batch.Envelopes.Take(200))
        {
            var (result, reason) = await One(e);
            results.Add(new EnvelopeResult(e.MessageId, result, reason));
        }
        return results;
    }

    private async Task<(string, string?)> One(Envelope e)
    {
        var secret = cfg[$"Gateway:Keys:{e.KeyId}"];
        if (secret is null) return ("rejected", "unknown_key");
        var expected = Encoding.ASCII.GetBytes(Sign(e, Convert.FromBase64String(secret)));
        if (!CryptographicOperations.FixedTimeEquals(expected, Encoding.ASCII.GetBytes(e.AuthenticationTag))) return ("rejected", "bad_authentication_tag");
        if (!GatewayKeys.MayAddress(cfg, e.KeyId, e.EventId)) return ("rejected", "key_not_bound_to_event");
        if (e.ProtocolVersion != ProtocolVersion) return ("rejected", "unsupported_protocol_version");

        var seen = await db.GatewaySeen.FindAsync(e.EventId, e.MessageId);
        if (seen is not null) return ("duplicate", seen.Result == "accepted" ? null : seen.Reason);

        var (result, reason) = await Process(e);
        db.ChangeTracker.Clear();
        db.GatewaySeen.Add(new GatewayEnvelopeSeen { EventId = e.EventId, MessageId = e.MessageId, Result = result, Reason = reason, ReceivedAt = Now });
        try { await db.SaveChangesAsync(); } catch (DbUpdateException) { return ("duplicate", null); }
        return (result, reason);
    }

    private async Task<(string, string?)> Process(Envelope e)
    {
        if (!TryTime(e.CreatedAt, out var created) || !TryTime(e.ExpiresAt, out var expires)) return ("rejected", "timestamps_must_be_utc_z");
        if (expires < Now) return ("rejected", "expired");
        if (created > Now + MaxClockSkew) return ("rejected", "created_in_the_future");
        if (!e.Priority.All(char.IsLetter) || !Enum.TryParse<Priority>(e.Priority, true, out var priority)) return ("rejected", "bad_priority");
        if (!await db.Events.AnyAsync(x => x.Id == e.EventId)) return ("rejected", "unknown_event");
        var sender = await db.Staff.FirstOrDefaultAsync(s => s.Id == e.SenderId && s.EventId == e.EventId);
        if (sender is null) return ("rejected", "unknown_sender");
        var by = Actor.Gateway(e.KeyId);
        try
        {
            switch (e.Type)
            {
                case "message":
                {
                    if ((e.ChannelId is null) == (e.RecipientId is null)) return ("rejected", "need_exactly_one_of_channel_or_recipient");
                    var p = Parse<MessagePayload>(e.Payload);
                    if (string.IsNullOrWhiteSpace(p.Body) || p.Body.Length > 2000) return ("rejected", "bad_body");
                    if (e.ChannelId is { } ch)
                    {
                        // same channel rules as POST /api/messages; on the phone, supervisor-type roles stand in for the console's admin
                        var c = await db.Channels.FirstOrDefaultAsync(x => x.Id == ch && x.EventId == e.EventId);
                        if (c is null) return ("rejected", "unknown_channel");
                        var lead = sender.Roles.Any(r => r is "supervisor" or "commander" or "administrator");
                        if (!Access.CanRead(c, sender, lead)) return ("rejected", "not_a_channel_member");
                        if (c.Name == "announcements" && !lead) return ("rejected", "announcements_are_for_supervisors");
                    }
                    else if (!await db.Staff.AnyAsync(s => s.Id == e.RecipientId && s.EventId == e.EventId)) return ("rejected", "unknown_recipient");
                    var m = new Message { Id = e.MessageId, EventId = e.EventId, SenderId = e.SenderId, ChannelId = e.ChannelId, RecipientId = e.RecipientId, Body = p.Body.Trim(),
                        Priority = priority, CreatedAt = created, ExpiresAt = expires, DeliveryState = DeliveryState.Relayed };
                    db.Messages.Add(m);
                    await db.SaveChangesAsync();
                    await notify.MessageReceived(m);
                    if (m.ChannelId is not null) ai.Enqueue(m.Id);
                    return ("accepted", null);
                }
                case "incident_report" or "sos":
                {
                    var p = Parse<ReportPayload>(e.Payload);
                    var sos = e.Type == "sos";
                    var description = (p.Description ?? (sos ? "SOS" : "")).Trim();
                    if (description.Length == 0 || (!sos && p.Category is null)) return ("rejected", "report_needs_category_and_description");
                    var (status, _) = await incidents.Create(new IncidentCreate
                    {
                        Id = p.IncidentId ?? DeriveId(e.MessageId), EventId = e.EventId, Category = p.Category ?? Category.Other, Priority = sos ? Priority.Critical : priority,
                        Description = description, Location = p.Location ?? sender.Location.Dto(), ReporterId = sender.Id, SourceMessageId = e.MessageId, CreatedAt = created,
                    }, by);
                    return status == 200 ? ("accepted", null) : ("rejected", "incident_rejected");
                }
                case "status":
                {
                    var p = Parse<StatusPayload>(e.Payload);
                    if (sender.Status == p.Status) return ("accepted", null);
                    sender.Status = p.Status; sender.Version++;
                    AuditLog.Add(db, Now, sender, "status", by, "From the phone");
                    await db.SaveChangesAsync();
                    await notify.StaffUpdated(sender);
                    return ("accepted", null);
                }
                case "location":
                {
                    var p = Parse<LocationPayload>(e.Payload);
                    // late or replayed positions never overwrite a newer one (M2-19)
                    if (p.Location.ObservedAt <= sender.Location.ObservedAt) return ("accepted", "older_than_current_position");
                    sender.Location = p.Location.Entity(); sender.Version++;
                    await db.SaveChangesAsync();
                    await notify.StaffUpdated(sender);
                    return ("accepted", null);
                }
                case "ack":
                {
                    var p = Parse<AckPayload>(e.Payload);
                    var m = await db.Messages.FirstOrDefaultAsync(x => x.Id == p.MessageId && x.EventId == e.EventId);
                    if (m is null) return ("rejected", "unknown_message");
                    // only the destination's ACK means delivered; a relay's ACK does not
                    if (m.RecipientId != e.SenderId) return ("accepted", "ack_not_from_recipient_ignored");
                    if (m.DeliveryState is DeliveryState.Queued or DeliveryState.Relayed) { m.DeliveryState = DeliveryState.Delivered; await db.SaveChangesAsync(); await notify.MessageReceived(m); }
                    return ("accepted", null);
                }
                case "incident_ack":
                {
                    // the responder's human decision, relayed by the gateway; same rules as POST /incidents/{id}/acknowledge
                    var p = Parse<IncidentAckPayload>(e.Payload);
                    var i = await db.Incidents.FirstOrDefaultAsync(x => x.Id == p.IncidentId && x.EventId == e.EventId);
                    if (i is null) return ("rejected", "unknown_incident");
                    var (status, body) = await incidents.Acknowledge(i.Id, new AcknowledgmentRequest { RequestId = e.MessageId, Accepted = p.Accepted, Reason = p.Reason,
                        ExpectedVersion = p.ExpectedVersion }, by, sender.Id, admin: false);
                    return status == 200 ? ("accepted", null) : ("rejected", body is ErrorDto err ? err.Code : "incident_ack_rejected");
                }
                default: return ("rejected", "unknown_type");
            }
        }
        catch (JsonException) { return ("rejected", "invalid_payload"); }
    }

    private static T Parse<T>(string json) => JsonSerializer.Deserialize<T>(json, Json.Options) ?? throw new JsonException("empty");

    private static bool TryTime(string s, out DateTime t)
    {
        t = default;
        return s.EndsWith('Z') && DateTime.TryParse(s, null, System.Globalization.DateTimeStyles.AdjustToUniversal | System.Globalization.DateTimeStyles.AssumeUniversal, out t);
    }

    /// Same report resent through another path gets the same incident id.
    private static Guid DeriveId(Guid messageId)
    {
        var h = SHA256.HashData(Encoding.UTF8.GetBytes("sentra-incident:" + messageId.ToString("D")));
        h[6] = (byte)((h[6] & 0x0F) | 0x50); h[8] = (byte)((h[8] & 0x3F) | 0x80); // RFC 4122 v5-style bits
        return new Guid(h.AsSpan(0, 16), bigEndian: true);
    }
}
