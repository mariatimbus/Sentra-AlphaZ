using System.Net;
using System.Text;
using System.Text.Json;
using Sentra.Api.Services;

namespace Sentra.Tests;

public class GatewayAndChannelTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    public GatewayAndChannelTests(TestApp app) => this.app = app;

    private Envelope Env(string type, object payload, int sender = 2, Guid? id = null, Guid? recipient = null, Guid? channel = null, TimeSpan? ttl = null, string priority = "urgent")
    {
        var e = new Envelope
        {
            ProtocolVersion = 1, MessageId = id ?? Guid.NewGuid(), EventId = TestApp.Event, SenderId = TestApp.StaffNo(sender), RecipientId = recipient, ChannelId = channel,
            Type = type, Priority = priority, CreatedAt = J.Iso(app.Clock.Now), ExpiresAt = J.Iso(app.Clock.Now + (ttl ?? TimeSpan.FromMinutes(15))), HopLimit = 4,
            Payload = JsonSerializer.Serialize(payload, Sentra.Api.Contracts.Json.Options), KeyId = "phone1", AuthenticationTag = "",
        };
        return Clone(e, Gateway.Sign(e, TestApp.GatewayKey));
    }
    private static Envelope Clone(Envelope e, string tag, int? hop = null, string? payload = null) => new()
    {
        ProtocolVersion = e.ProtocolVersion, MessageId = e.MessageId, EventId = e.EventId, SenderId = e.SenderId, RecipientId = e.RecipientId, ChannelId = e.ChannelId, Type = e.Type,
        Priority = e.Priority, CreatedAt = e.CreatedAt, ExpiresAt = e.ExpiresAt, HopLimit = hop ?? e.HopLimit, Payload = payload ?? e.Payload, KeyId = e.KeyId, AuthenticationTag = tag,
    };

    private async Task<List<(string Result, string? Reason)>> Send(params Envelope[] envs)
    {
        var r = await app.CreateClient().PostAsync("/api/gateway/envelopes", J.Body(new GatewayBatch { GatewayId = "phone-gw-1", Envelopes = envs.ToList() }));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        return (await r.Read()).GetProperty("results").EnumerateArray()
            .Select(x => (x.GetProperty("result").GetString()!, x.TryGetProperty("reason", out var why) && why.ValueKind == JsonValueKind.String ? why.GetString() : null)).ToList();
    }

    private async Task<Guid> Channel(string name)
    {
        var chans = await (await app.Admin().GetAsync($"/api/channels?event_id={TestApp.Event}")).Read();
        return chans.EnumerateArray().First(c => c.GetProperty("name").GetString() == name).GetProperty("id").GetGuid();
    }

    [Fact]
    public async Task Authenticates_before_processing_and_processes_each_message_once()
    {
        var general = await Channel("general");
        var e = Env("message", new { body = "Turnstile 4 jammed" }, channel: general);
        Assert.Equal(new[] { ("accepted", (string?)null), ("duplicate", null) }, await Send(e, Clone(e, e.AuthenticationTag, hop: 1))); // relays change only the hop count
        Assert.Equal("bad_authentication_tag", (await Send(Clone(Env("message", new { body = "x" }, channel: general), "forged")))[0].Reason);
        var tampered = Env("message", new { body = "original" }, channel: general);
        Assert.Equal("bad_authentication_tag", (await Send(Clone(tampered, tampered.AuthenticationTag, payload: "{\"body\":\"changed\"}")))[0].Reason);
        Assert.Equal("expired", (await Send(Env("message", new { body = "old" }, channel: general, ttl: TimeSpan.FromMinutes(-1))))[0].Reason);
        var msgs = await (await app.Admin().GetAsync($"/api/channels/{general}/messages")).Read();
        Assert.Single(msgs.EnumerateArray(), m => m.GetProperty("body").GetString() == "Turnstile 4 jammed");
    }

    [Fact]
    public async Task Phone_messages_follow_the_same_channel_rules_as_the_console()
    {
        // staff 2 is medical; staff 15 is the supervisor (security)
        Assert.Equal("not_a_channel_member", (await Send(Env("message", new { body = "x" }, sender: 2, channel: await Channel("security"))))[0].Reason);
        Assert.Equal("announcements_are_for_supervisors", (await Send(Env("message", new { body = "x" }, sender: 2, channel: await Channel("announcements"))))[0].Reason);
        Assert.Equal("unknown_recipient", (await Send(Env("message", new { body = "x" }, sender: 2, recipient: Guid.NewGuid())))[0].Reason);
        Assert.Equal("accepted", (await Send(Env("message", new { body = "Teams to positions" }, sender: 15, channel: await Channel("announcements"))))[0].Result);
        Assert.Equal("accepted", (await Send(Env("message", new { body = "Need a stretcher" }, sender: 2, channel: await Channel("medical"))))[0].Result);
    }

    [Fact]
    public async Task Reports_and_sos_become_incidents_with_a_stable_id()
    {
        var report = Env("incident_report", new { category = "medical", description = "Fan fainted at Essence" });
        Assert.Equal("accepted", (await Send(report))[0].Result);
        var sos = Env("sos", new { });
        Assert.Equal("accepted", (await Send(sos))[0].Result);
        var list = await (await app.Admin().GetAsync($"/api/incidents?event_id={TestApp.Event}")).Read();
        var fromSos = list.EnumerateArray().First(i => i.GetProperty("source_message_id").GetString() == sos.MessageId.ToString());
        Assert.Equal("critical", fromSos.GetProperty("priority").GetString());
        Assert.Contains(list.EnumerateArray(), i => i.GetProperty("source_message_id").GetString() == report.MessageId.ToString());
    }

    [Fact]
    public async Task Late_positions_never_overwrite_newer_ones_and_relay_acks_do_not_count_as_delivery()
    {
        var now = app.Clock.Now;
        Assert.Equal("accepted", (await Send(Env("location", new { location = new { zone_id = (Guid?)null, coordinates = new { latitude = 44.2484, longitude = 28.6359 }, observed_at = J.Iso(now.AddSeconds(5)), accuracy_m = 6.0, source = "gps" } }, sender: 1)))[0].Result);
        var late = await Send(Env("location", new { location = new { zone_id = (Guid?)null, coordinates = new { latitude = 1.0, longitude = 1.0 }, observed_at = J.Iso(now.AddSeconds(-60)), accuracy_m = 6.0, source = "gps" } }, sender: 1));
        Assert.Equal("older_than_current_position", late[0].Reason);
        var staff = await (await app.Admin().GetAsync($"/api/staff?event_id={TestApp.Event}")).Read();
        Assert.Equal(44.2484, staff.EnumerateArray().First(s => s.GetProperty("id").GetGuid() == TestApp.StaffNo(1)).GetProperty("location").GetProperty("coordinates").GetProperty("latitude").GetDouble());

        var dm = Env("message", new { body = "Need you at gate 2" }, sender: 15, recipient: TestApp.StaffNo(6));
        await Send(dm);
        Assert.Equal("ack_not_from_recipient_ignored", (await Send(Env("ack", new { message_id = dm.MessageId }, sender: 2)))[0].Reason);
        Assert.Equal("accepted", (await Send(Env("ack", new { message_id = dm.MessageId }, sender: 6)))[0].Result);
        var vlad = await app.Volunteer(6);
        var direct = await (await vlad.GetAsync($"/api/messages/direct?event_id={TestApp.Event}")).Read();
        Assert.Equal("delivered", direct.EnumerateArray().First(m => m.GetProperty("id").GetGuid() == dm.MessageId).GetProperty("delivery_state").GetString());
    }

    [Fact]
    public async Task Channel_access_follows_department_and_role()
    {
        var medic = await app.Volunteer(1);
        var names = (await (await medic.GetAsync($"/api/channels?event_id={TestApp.Event}")).Read()).EnumerateArray().Select(c => c.GetProperty("name").GetString()).ToList();
        Assert.Contains("medical", names);
        Assert.Contains("general", names);
        Assert.DoesNotContain("security", names);
        Assert.DoesNotContain("supervisors", names);
        Assert.Equal(HttpStatusCode.Forbidden, (await medic.GetAsync($"/api/channels/{await Channel("security")}/messages")).StatusCode);
        var post = await medic.PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = TestApp.Event, channel_id = await Channel("supervisors"), body = "hi", priority = "normal" }));
        Assert.Equal(HttpStatusCode.Forbidden, post.StatusCode);
        var ok = await medic.PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = TestApp.Event, channel_id = await Channel("medical"), body = "On my way", priority = "normal" }));
        Assert.Equal(HttpStatusCode.OK, ok.StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await medic.PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = TestApp.Event, channel_id = await Channel("announcements"), body = "x", priority = "normal" }))).StatusCode);
    }

    [Fact]
    public async Task Csv_import_reports_bad_lines_and_keeps_good_ones()
    {
        var csv = "display_name,email,roles,qualifications,department,status\n" +
                  "Maria T.,maria@example.com,medical_responder,first_aid;nurse,medical,available\n" +
                  ",nobody@example.com,staff,,,\n" +
                  "Bad Role,bad@example.com,wizard,,,\n" +
                  "\"Pop, Ion\",ion@example.com,security_responder;staff,,security,busy\n" +
                  "Dup,maria@example.com,staff,,,\n";
        var r = await (await app.Admin().PostAsync($"/api/staff/import?event_id={TestApp.Event}", new StringContent(csv, Encoding.UTF8, "text/csv"))).Read();
        Assert.Equal(2, r.GetProperty("imported").GetInt32());
        Assert.Equal(new[] { 3, 4, 6 }, r.GetProperty("errors").EnumerateArray().Select(e => e.GetProperty("line").GetInt32()).ToArray());
        var staff = await (await app.Admin().GetAsync($"/api/staff?event_id={TestApp.Event}")).Read();
        Assert.Contains(staff.EnumerateArray(), s => s.GetProperty("display_name").GetString() == "Pop, Ion");
        // the imported email links the Supabase account on first use
        var maria = app.As("maria-user", "volunteer", "Maria@Example.com");
        var me = await (await maria.GetAsync($"/api/me?event_id={TestApp.Event}")).Read();
        Assert.Equal("Maria T.", me.GetProperty("staff").GetProperty("display_name").GetString());
        Assert.Equal(HttpStatusCode.Forbidden, (await (await app.Volunteer(1)).PostAsync($"/api/staff/import?event_id={TestApp.Event}", new StringContent(csv, Encoding.UTF8, "text/csv"))).StatusCode);
    }
}
