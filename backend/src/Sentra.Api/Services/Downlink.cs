using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;

namespace Sentra.Api.Services;

/// The hub's own signing key for downlink envelopes (ECDSA P-256, SHA-256, DER signature).
/// Phones hold only the public key: they can check that an order came from the hub but cannot forge one.
public sealed class HubSigner
{
    public const string KeyId = "hub";
    private readonly ECDsa _key;

    public HubSigner(IConfiguration cfg)
    {
        var file = cfg["Gateway:HubSigningKeyFile"] ?? Path.Combine(AppContext.BaseDirectory, "data", "hub-signing-key.pem");
        _key = ECDsa.Create();
        if (File.Exists(file)) _key.ImportFromPem(File.ReadAllText(file));
        else
        {
            _key.GenerateKey(ECCurve.NamedCurves.nistP256);
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            File.WriteAllText(file, _key.ExportPkcs8PrivateKeyPem());
            if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(file, UnixFileMode.UserRead | UnixFileMode.UserWrite);
        }
    }

    public string PublicKeyPem => _key.ExportSubjectPublicKeyInfoPem();
    public string Sign(string canonical) =>
        Base64Url(_key.SignData(Encoding.UTF8.GetBytes(canonical), HashAlgorithmName.SHA256, DSASignatureFormat.Rfc3279DerSequence));
    public static string Base64Url(byte[] b) => Convert.ToBase64String(b).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}

/// Wakes long-polling gateways when the outbox grows.
public sealed class OutboxSignal
{
    private TaskCompletionSource _tcs = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public Task Next => Volatile.Read(ref _tcs).Task;
    public void Pulse() => Interlocked.Exchange(ref _tcs, new(TaskCreationOptions.RunContinuationsAsynchronously)).TrySetResult();
}

/// Builds and stores downlink envelopes (shared/protocols/gateway.md, "Downlink"). Writes in its own scope so it never
/// saves half-finished changes of the caller's DbContext.
public class Outbox(IServiceScopeFactory scopes, HubSigner signer, OutboxSignal signal, TimeProvider clock)
{
    public static readonly Guid HubSender = Guid.Empty;
    private DateTime Now => clock.GetUtcNow().UtcDateTime;
    public static string Iso(DateTime t) => t.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'");

    /// Every message goes down: console messages reach the field, and phone messages reach phones behind other gateways.
    public Task Message(Message m) => Add(m.EventId, "message", $"message:{m.Id}", m.Id, m.SenderId, m.RecipientId, m.ChannelId, m.Priority,
        m.CreatedAt, m.ExpiresAt, new { body = m.Body }, null);

    /// The responder learns about an assignment and every later change of that incident, including the one that releases them.
    public async Task Incident(Incident i)
    {
        var recipient = i.AssigneeId;
        if (recipient is null)
        {
            using var scope = scopes.CreateScope();
            var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
            recipient = await db.Outbox.Where(o => o.IncidentId == i.Id && o.RecipientId != null).OrderByDescending(o => o.Seq).Select(o => o.RecipientId).FirstOrDefaultAsync();
            if (recipient is null) return; // nobody in the field holds it
        }
        var type = i.Status == IncidentStatus.Assigned && i.AssigneeId is not null ? "assignment" : "incident_update";
        var id = DeriveId($"{type}:{i.Id:D}:{i.Version}");
        object payload = type == "assignment"
            ? new { incident_id = i.Id, version = i.Version, status = AuditLog.Name(i.Status), category = AuditLog.Name(i.Category), description = i.Description,
                    zone_id = i.Location.ZoneId, latitude = i.Location.Latitude, longitude = i.Location.Longitude }
            : new { incident_id = i.Id, version = i.Version, status = AuditLog.Name(i.Status), still_assigned = i.AssigneeId == recipient };
        await Add(i.EventId, type, $"incident:{i.Id:D}:{i.Version}", id, HubSender, recipient, null, i.Priority, Now, Now.AddMinutes(30), payload, i.Id);
    }

    private async Task Add(Guid eventId, string type, string dedupe, Guid messageId, Guid sender, Guid? recipient, Guid? channel, Priority priority,
        DateTime created, DateTime expires, object payload, Guid? incidentId)
    {
        using var scope = scopes.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
        if (await db.Outbox.AnyAsync(o => o.DedupeKey == dedupe)) return;

        var env = new Envelope
        {
            ProtocolVersion = Gateway.ProtocolVersion, MessageId = messageId, EventId = eventId, SenderId = sender, RecipientId = recipient, ChannelId = channel,
            Type = type, Priority = AuditLog.Name(priority), CreatedAt = Iso(created), ExpiresAt = Iso(expires), HopLimit = 6,
            Payload = JsonSerializer.Serialize(payload, Json.Options), KeyId = HubSigner.KeyId, AuthenticationTag = "",
        };
        var node = JsonSerializer.SerializeToNode(env, Json.Options)!.AsObject();
        node["authentication_tag"] = signer.Sign(env.Canonical());

        db.Outbox.Add(new OutboxEntry { EventId = eventId, Type = type, DedupeKey = dedupe, MessageId = messageId, RecipientId = recipient, IncidentId = incidentId,
            EnvelopeJson = node.ToJsonString(), CreatedAt = Now, ExpiresAt = expires });
        try { await db.SaveChangesAsync(); } catch (DbUpdateException) { return; } // raced with the same change
        signal.Pulse();
    }

    private static Guid DeriveId(string s)
    {
        var h = SHA256.HashData(Encoding.UTF8.GetBytes("sentra-downlink:" + s));
        h[6] = (byte)((h[6] & 0x0F) | 0x50); h[8] = (byte)((h[8] & 0x3F) | 0x80);
        return new Guid(h.AsSpan(0, 16), bigEndian: true);
    }
}

/// Gateway pull authentication: HMAC over method, path, query and a timestamp, with the same per-device key as uplink.
public static class GatewayRequestAuth
{
    public const string KeyHeader = "X-Gateway-Key-Id", TimeHeader = "X-Gateway-Timestamp", SigHeader = "X-Gateway-Signature";
    private static readonly TimeSpan MaxSkew = TimeSpan.FromMinutes(5);

    public static string Canonical(string eventId, long after, long unixSeconds) => $"GET\n/api/gateway/outbox\n{eventId}\n{after}\n{unixSeconds}";

    public static string? Check(HttpRequest req, IConfiguration cfg, DateTime now, Guid eventId, long after)
    {
        var keyId = req.Headers[KeyHeader].ToString();
        if (keyId.Length == 0 || cfg[$"Gateway:Keys:{keyId}"] is not { } secret) return "unknown_key";
        if (!GatewayKeys.MayAddress(cfg, keyId, eventId)) return "key_not_bound_to_event";
        if (!long.TryParse(req.Headers[TimeHeader], out var ts)) return "missing_timestamp";
        if ((DateTimeOffset.FromUnixTimeSeconds(ts).UtcDateTime - now).Duration() > MaxSkew) return "timestamp_out_of_range";
        var expected = HubSigner.Base64Url(HMACSHA256.HashData(Convert.FromBase64String(secret), Encoding.UTF8.GetBytes(Canonical(eventId.ToString("D"), after, ts))));
        return CryptographicOperations.FixedTimeEquals(Encoding.ASCII.GetBytes(expected), Encoding.ASCII.GetBytes(req.Headers[SigHeader].ToString())) ? null : "bad_signature";
    }
}

public static class OutboxReader
{
    public record Entry(long Seq, JsonNode Envelope);

    public static Task<List<OutboxEntry>> After(SentraDb db, Guid eventId, long after, DateTime now, int take) =>
        db.Outbox.Where(o => o.EventId == eventId && o.Seq > after && o.ExpiresAt > now).OrderBy(o => o.Seq).Take(take).ToListAsync();
}
