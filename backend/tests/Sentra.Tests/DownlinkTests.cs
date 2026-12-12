using System.Diagnostics;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Sentra.Api.Services;

namespace Sentra.Tests;

/// Hub → gateway → phone: the outbox, its authentication and signatures, and the phone's answers coming back up.
public class DownlinkTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    public DownlinkTests(TestApp app) => this.app = app;

    private HttpRequestMessage Pull(long after, int wait = 0, string keyId = "phone1", byte[]? key = null, long? ts = null)
    {
        var t = ts ?? app.Clock.Now.ToUnixTimeSeconds();
        var sig = HubSigner.Base64Url(HMACSHA256.HashData(key ?? TestApp.GatewayKey, Encoding.UTF8.GetBytes(GatewayRequestAuth.Canonical(TestApp.Event.ToString("D"), after, t))));
        var req = new HttpRequestMessage(HttpMethod.Get, $"/api/gateway/outbox?event_id={TestApp.Event}&after={after}&wait={wait}");
        req.Headers.Add(GatewayRequestAuth.KeyHeader, keyId);
        req.Headers.Add(GatewayRequestAuth.TimeHeader, t.ToString());
        req.Headers.Add(GatewayRequestAuth.SigHeader, sig);
        return req;
    }

    private async Task<(List<JsonElement> Envs, long Next)> Read(long after, int wait = 0)
    {
        var r = await app.CreateClient().SendAsync(Pull(after, wait));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var body = await r.Read();
        return (body.GetProperty("entries").EnumerateArray().Select(e => e.GetProperty("envelope")).ToList(), body.GetProperty("next_after").GetInt64());
    }

    private async Task<long> Last() { long c = 0; while (true) { var (e, n) = await Read(c); if (e.Count == 0) return c; c = n; } }

    private async Task<ECDsa> HubKey()
    {
        var k = await (await app.CreateClient().GetAsync("/api/gateway/hub-key")).Read();
        var ec = ECDsa.Create();
        ec.ImportFromPem(k.GetProperty("public_key_pem").GetString());
        return ec;
    }

    private static bool Verify(ECDsa key, JsonElement e)
    {
        string S(string n) => e.GetProperty(n).ValueKind == JsonValueKind.Null ? "" : e.GetProperty(n).ToString();
        var canon = string.Join('\n', S("protocol_version"), S("message_id"), S("event_id"), S("sender_id"), S("recipient_id"), S("channel_id"),
            S("type"), S("priority"), S("created_at"), S("expires_at"), S("payload"));
        var tag = S("authentication_tag").Replace('-', '+').Replace('_', '/');
        var sig = Convert.FromBase64String(tag.PadRight(tag.Length + (4 - tag.Length % 4) % 4, '='));
        return key.VerifyData(Encoding.UTF8.GetBytes(canon), sig, HashAlgorithmName.SHA256, DSASignatureFormat.Rfc3279DerSequence);
    }

    private async Task<Guid> Channel(string name) =>
        (await (await app.Admin().GetAsync($"/api/channels?event_id={TestApp.Event}")).Read()).EnumerateArray()
            .First(c => c.GetProperty("name").GetString() == name).GetProperty("id").GetGuid();

    private Envelope Up(string type, object payload, int sender)
    {
        var e = new Envelope
        {
            ProtocolVersion = 1, MessageId = Guid.NewGuid(), EventId = TestApp.Event, SenderId = TestApp.StaffNo(sender), Type = type, Priority = "normal",
            CreatedAt = J.Iso(app.Clock.Now), ExpiresAt = J.Iso(app.Clock.Now.AddMinutes(10)), HopLimit = 3,
            Payload = JsonSerializer.Serialize(payload, Sentra.Api.Contracts.Json.Options), KeyId = "phone1", AuthenticationTag = "",
        };
        return new Envelope
        {
            ProtocolVersion = 1, MessageId = e.MessageId, EventId = e.EventId, SenderId = e.SenderId, Type = e.Type, Priority = e.Priority, CreatedAt = e.CreatedAt,
            ExpiresAt = e.ExpiresAt, HopLimit = 3, Payload = e.Payload, KeyId = "phone1", AuthenticationTag = Gateway.Sign(e, TestApp.GatewayKey),
        };
    }

    private async Task<string> Send(Envelope e)
    {
        var r = await (await app.CreateClient().PostAsync("/api/gateway/envelopes", J.Body(new GatewayBatch { GatewayId = "pi-1", Envelopes = [e] }))).Read();
        var x = r.GetProperty("results")[0];
        return x.GetProperty("result").GetString() + (x.GetProperty("reason").ValueKind == JsonValueKind.String ? ":" + x.GetProperty("reason").GetString() : "");
    }

    [Fact]
    public async Task Only_an_authenticated_gateway_may_read_the_outbox()
    {
        var c = app.CreateClient();
        Assert.Equal(HttpStatusCode.Unauthorized, (await c.GetAsync($"/api/gateway/outbox?event_id={TestApp.Event}")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await c.SendAsync(Pull(0, keyId: "nope"))).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await c.SendAsync(Pull(0, key: new byte[32]))).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await c.SendAsync(Pull(0, ts: app.Clock.Now.AddMinutes(-10).ToUnixTimeSeconds()))).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await c.SendAsync(Pull(0))).StatusCode);
    }

    [Fact]
    public async Task A_cursor_beyond_the_hub_shows_up_as_latest_seq_below_it()
    {
        var r = await (await app.CreateClient().SendAsync(Pull(1_000_000))).Read();
        Assert.True(r.GetProperty("latest_seq").GetInt64() < 1_000_000); // the gateway resets its cursor to 0
        Assert.Equal(1_000_000, r.GetProperty("next_after").GetInt64());
    }

    [Fact]
    public async Task Console_message_goes_down_signed_by_the_hub_and_comes_back_delivered()
    {
        var start = await Last();
        var admin = app.Admin();
        await admin.GetAsync($"/api/me?event_id={TestApp.Event}"); // demo: links the admin to the supervisor
        var id = Guid.NewGuid();
        var sent = await (await admin.PostAsync("/api/messages", J.Body(new { id, event_id = TestApp.Event, recipient_id = TestApp.StaffNo(2), channel_id = (Guid?)null,
            body = "Go to gate 3", priority = "urgent" }))).Read();
        Assert.Equal("queued", sent.GetProperty("delivery_state").GetString()); // nothing has carried it yet

        var (envs, _) = await Read(start);
        var down = Assert.Single(envs, e => e.GetProperty("message_id").GetGuid() == id);
        Assert.Equal("hub", down.GetProperty("key_id").GetString());
        Assert.True(Verify(await HubKey(), down));
        Assert.Equal("Go to gate 3", JsonDocument.Parse(down.GetProperty("payload").GetString()!).RootElement.GetProperty("body").GetString());

        async Task<string> Delivery() => (await (await app.Admin().GetAsync($"/api/messages/direct?event_id={TestApp.Event}")).Read())
            .EnumerateArray().First(m => m.GetProperty("id").GetGuid() == id).GetProperty("delivery_state").GetString()!;
        Assert.Equal("relayed", await Delivery()); // a gateway took it

        Assert.Equal("accepted", await Send(Up("ack", new { message_id = id }, sender: 2)));
        Assert.Equal("delivered", await Delivery());
        Assert.Empty((await Read(await Last())).Envs); // state changes are not sent down again
    }

    [Fact]
    public async Task Assignment_reaches_the_responder_who_accepts_from_the_phone()
    {
        var start = await Last();
        var admin = app.Admin();
        var inc = await (await admin.PostAsync("/api/incidents", J.Body(new
        {
            id = Guid.NewGuid(), event_id = TestApp.Event, category = "medical", priority = "critical", description = "SIMULATION: fan down",
            location = new { zone_id = Guid.Parse("00000000-0000-0000-0000-000000000201"), coordinates = (object?)null, observed_at = J.Iso(app.Clock.Now), accuracy_m = (double?)null, source = "manual" },
            reporter_id = TestApp.StaffNo(15), source_message_id = (Guid?)null, created_at = J.Iso(app.Clock.Now),
        }))).Read();
        var incId = inc.GetProperty("id").GetGuid();
        var r = await admin.PostAsync($"/api/incidents/{incId}/assign", J.Body(new { request_id = Guid.NewGuid(), staff_id = TestApp.StaffNo(4), expected_version = 1 }));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);

        var (envs, next) = await Read(start);
        var a = Assert.Single(envs, e => e.GetProperty("type").GetString() == "assignment");
        Assert.Equal(TestApp.StaffNo(4), a.GetProperty("recipient_id").GetGuid());
        Assert.True(Verify(await HubKey(), a));
        var p = JsonDocument.Parse(a.GetProperty("payload").GetString()!).RootElement;
        Assert.Equal(incId, p.GetProperty("incident_id").GetGuid());

        // only the assignee may accept, through the gateway too
        Assert.Equal("rejected:forbidden", await Send(Up("incident_ack", new { incident_id = incId, accepted = true, expected_version = 2 }, sender: 5)));
        Assert.Equal("accepted", await Send(Up("incident_ack", new { incident_id = incId, accepted = true, expected_version = 2 }, sender: 4)));
        var now = await (await admin.GetAsync($"/api/incidents/{incId}")).Read();
        Assert.Equal("acknowledged", now.GetProperty("status").GetString());

        // the responder is told about later changes, including the one that releases them
        r = await admin.PostAsync($"/api/incidents/{incId}/status", J.Body(new { request_id = Guid.NewGuid(), status = "cancelled", reason = "False alarm", expected_version = 3 }));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var later = (await Read(next)).Envs.Where(e => e.GetProperty("type").GetString() == "incident_update").ToList();
        Assert.Equal(new[] { "acknowledged", "cancelled" }, later.Select(e => JsonDocument.Parse(e.GetProperty("payload").GetString()!).RootElement.GetProperty("status").GetString()));
        Assert.All(later, e => Assert.Equal(TestApp.StaffNo(4), e.GetProperty("recipient_id").GetGuid()));
    }

    [Fact]
    public async Task Long_poll_returns_as_soon_as_something_is_queued()
    {
        var start = await Last();
        var general = await Channel("general");
        var pending = Read(start, wait: 20);
        await Task.Delay(300);
        Assert.False(pending.IsCompleted);
        var sw = Stopwatch.StartNew();
        var admin = app.Admin();
        await admin.GetAsync($"/api/me?event_id={TestApp.Event}");
        Assert.Equal(HttpStatusCode.OK, (await admin.PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = TestApp.Event, channel_id = general,
            recipient_id = (Guid?)null, body = "All gates open", priority = "normal" }))).StatusCode);
        var (envs, _) = await pending;
        Assert.True(sw.Elapsed < TimeSpan.FromSeconds(5), $"took {sw.Elapsed}");
        Assert.Contains(envs, e => e.GetProperty("channel_id").ToString() == general.ToString());
    }
}
