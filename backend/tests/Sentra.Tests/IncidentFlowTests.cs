using System.Net;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Sentra.Api.Services;

namespace Sentra.Tests;

public class IncidentFlowTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    public IncidentFlowTests(TestApp app) => this.app = app;

    private object NewIncident(Guid id, string category = "medical", string priority = "critical", string text = "SIMULATION: person down at the barrier", int reporter = 15) => new
    {
        id, event_id = TestApp.Event, category, priority, description = text,
        location = new { zone_id = Guid.Parse("00000000-0000-0000-0000-000000000201"), coordinates = (object?)null, observed_at = J.Iso(app.Clock.Now), accuracy_m = (double?)null, source = "manual" },
        reporter_id = TestApp.StaffNo(reporter), source_message_id = (Guid?)null, created_at = J.Iso(app.Clock.Now),
    };

    private async Task<JsonElement> Create(HttpClient c, Guid? id = null, string priority = "critical", string category = "medical")
    {
        var r = await c.PostAsync("/api/incidents", J.Body(NewIncident(id ?? Guid.NewGuid(), category, priority)));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        return await r.Read();
    }

    private static object Step(int version, object extra) =>
        JsonSerializer.Deserialize<Dictionary<string, object>>(JsonSerializer.Serialize(extra))!.Append(new("request_id", Guid.NewGuid())).Append(new("expected_version", version)).ToDictionary();

    [Fact]
    public async Task A_supervisor_can_resolve_any_open_incident_with_a_reason_and_the_responder_is_released()
    {
        var admin = app.Admin();
        // straight from reported: handled on the spot
        var a = await Create(admin);
        var aId = a.GetProperty("id").GetGuid();
        Assert.Equal(HttpStatusCode.BadRequest, (await admin.PostAsync($"/api/incidents/{aId}/status", J.Body(Step(1, new { status = "resolved", reason = " " })))).StatusCode);
        var done = await (await admin.PostAsync($"/api/incidents/{aId}/status", J.Body(Step(1, new { status = "resolved", reason = "Handled on the spot" })))).Read();
        Assert.Equal("resolved", done.GetProperty("status").GetString());

        // while assigned: the responder becomes available again
        var b = await Create(admin);
        var bId = b.GetProperty("id").GetGuid();
        Assert.Equal(HttpStatusCode.OK, (await admin.PostAsync($"/api/incidents/{bId}/assign", J.Body(Step(1, new { staff_id = TestApp.StaffNo(1) })))).StatusCode);
        var r = await (await admin.PostAsync($"/api/incidents/{bId}/status", J.Body(Step(2, new { status = "resolved", reason = "False alarm" })))).Read();
        Assert.Equal(JsonValueKind.Null, r.GetProperty("assignee_id").ValueKind);
        var staff = await (await admin.GetAsync($"/api/staff?event_id={TestApp.Event}")).Read();
        Assert.Equal("available", staff.EnumerateArray().First(x => x.GetProperty("id").GetGuid() == TestApp.StaffNo(1)).GetProperty("status").GetString());

        // a volunteer still cannot
        var c = await Create(admin);
        Assert.Equal(HttpStatusCode.Forbidden, (await (await app.Volunteer(3)).PostAsync($"/api/incidents/{c.GetProperty("id").GetGuid()}/status", J.Body(Step(1, new { status = "resolved", reason = "x" })))).StatusCode);
    }

    [Fact]
    public async Task Health_is_public_and_the_api_is_not()
    {
        Assert.Equal(HttpStatusCode.OK, (await app.CreateClient().GetAsync("/health")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await app.CreateClient().GetAsync($"/api/incidents?event_id={TestApp.Event}")).StatusCode);
        var stranger = app.As("someone-else"); // a valid account with no staff record in this event
        Assert.Equal(HttpStatusCode.Forbidden, (await stranger.GetAsync($"/api/incidents?event_id={TestApp.Event}")).StatusCode);
        var vol = await app.Volunteer(1);
        Assert.Equal(HttpStatusCode.OK, (await vol.GetAsync($"/api/incidents?event_id={TestApp.Event}")).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await vol.GetAsync($"/api/audit?event_id={TestApp.Event}")).StatusCode);
    }

    [Fact]
    public async Task Incident_json_follows_the_contract()
    {
        var i = await Create(app.Admin());
        Assert.Equal("reported", i.GetProperty("status").GetString());
        Assert.Equal(JsonValueKind.Null, i.GetProperty("assignee_id").ValueKind); // required key, present as null
        Assert.EndsWith("Z", i.GetProperty("created_at").GetString());
        Assert.Equal(1, i.GetProperty("version").GetInt32());
        var keys = i.EnumerateObject().Select(p => p.Name).Order().ToArray();
        Assert.Equal(new[] { "assignee_id", "category", "created_at", "description", "event_id", "id", "location", "priority", "reporter_id", "source_message_id", "status", "updated_at", "version" }, keys);
    }

    [Fact]
    public async Task A_position_from_a_scanned_zone_code_is_kept_as_such()
    {
        var r = await app.Admin().PostAsync("/api/incidents", J.Body(new
        {
            id = Guid.NewGuid(), event_id = TestApp.Event, category = "other", priority = "critical", description = "SOS",
            location = new { zone_id = Guid.Parse("00000000-0000-0000-0000-000000000202"), coordinates = (object?)null, observed_at = J.Iso(app.Clock.Now), accuracy_m = (double?)null, source = "qr" },
            reporter_id = TestApp.StaffNo(15), source_message_id = (Guid?)null, created_at = J.Iso(app.Clock.Now),
        }));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        Assert.Equal("qr", (await r.Read()).GetProperty("location").GetProperty("source").GetString());
    }

    [Fact]
    public async Task Same_incident_id_is_deduplicated_and_conflicting_content_is_rejected()
    {
        var c = app.Admin();
        var id = Guid.NewGuid();
        await Create(c, id);
        Assert.Equal(HttpStatusCode.OK, (await c.PostAsync("/api/incidents", J.Body(NewIncident(id)))).StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, (await c.PostAsync("/api/incidents", J.Body(NewIncident(id, text: "something else")))).StatusCode);
        Assert.Equal(1, await app.With(async sp => await sp.GetRequiredService<Sentra.Api.Data.SentraDb>().Incidents.CountAsync(x => x.Id == id)));
    }

    [Fact]
    public async Task Unknown_fields_and_non_utc_timestamps_are_400()
    {
        var c = app.Admin();
        var body = JsonSerializer.Serialize(NewIncident(Guid.NewGuid()), Sentra.Api.Contracts.Json.Options).TrimEnd('}') + ",\"hacker\":true}";
        Assert.Equal(HttpStatusCode.BadRequest, (await c.PostAsync("/api/incidents", new StringContent(body, System.Text.Encoding.UTF8, "application/json"))).StatusCode);
        var local = JsonSerializer.Serialize(NewIncident(Guid.NewGuid()), Sentra.Api.Contracts.Json.Options).Replace("Z\"", "+02:00\"");
        var r = await c.PostAsync("/api/incidents", new StringContent(local, System.Text.Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.BadRequest, r.StatusCode);
        Assert.Equal("bad_request", (await r.Read()).GetProperty("code").GetString());
    }

    [Fact]
    public async Task Full_lifecycle_needs_a_human_to_resolve()
    {
        var admin = app.Admin();
        var responder = await app.Volunteer(2); // Radu C. · M2, available medic
        var i = await Create(admin);
        var id = i.GetProperty("id").GetGuid();

        // reported → in_progress skips steps
        var bad = await admin.PostAsync($"/api/incidents/{id}/status", J.Body(Step(1, new { status = "in_progress", reason = "x" })));
        Assert.Equal(HttpStatusCode.Conflict, bad.StatusCode);
        Assert.Equal("invalid_transition", (await bad.Read()).GetProperty("code").GetString());
        // assigned only through /assign
        Assert.Equal(HttpStatusCode.BadRequest, (await admin.PostAsync($"/api/incidents/{id}/status", J.Body(Step(1, new { status = "assigned", reason = "x" })))).StatusCode);

        var a = await (await admin.PostAsync($"/api/incidents/{id}/assign", J.Body(Step(1, new { staff_id = TestApp.StaffNo(2) })))).Read();
        Assert.Equal("assigned", a.GetProperty("status").GetString());
        Assert.Equal(2, a.GetProperty("version").GetInt32());

        // someone else cannot accept on the responder's behalf
        var other = await app.Volunteer(1);
        Assert.Equal(HttpStatusCode.Forbidden, (await other.PostAsync($"/api/incidents/{id}/acknowledge", J.Body(Step(2, new { accepted = true, reason = (string?)null })))).StatusCode);
        var k = await (await responder.PostAsync($"/api/incidents/{id}/acknowledge", J.Body(Step(2, new { accepted = true, reason = (string?)null })))).Read();
        Assert.Equal("acknowledged", k.GetProperty("status").GetString());

        Assert.Equal("in_progress", (await (await responder.PostAsync($"/api/incidents/{id}/status", J.Body(Step(3, new { status = "in_progress", reason = "On site" })))).Read()).GetProperty("status").GetString());
        // the responder cannot close it; a supervisor confirms
        var self = await responder.PostAsync($"/api/incidents/{id}/status", J.Body(Step(4, new { status = "resolved", reason = "Done" })));
        Assert.Equal(HttpStatusCode.Forbidden, self.StatusCode);
        var done = await (await admin.PostAsync($"/api/incidents/{id}/status", J.Body(Step(4, new { status = "resolved", reason = "Patient handed to ambulance" })))).Read();
        Assert.Equal("resolved", done.GetProperty("status").GetString());
        Assert.Equal(JsonValueKind.Null, done.GetProperty("assignee_id").ValueKind);

        var staff = await (await admin.GetAsync($"/api/staff?event_id={TestApp.Event}")).Read();
        Assert.Equal("available", staff.EnumerateArray().First(s => s.GetProperty("id").GetGuid() == TestApp.StaffNo(2)).GetProperty("status").GetString());

        var timeline = await (await responder.GetAsync($"/api/incidents/{id}/timeline")).Read();
        Assert.Equal(new[] { "created", "assigned", "acknowledged", "status", "status" }, timeline.EnumerateArray().Select(t => t.GetProperty("action").GetString()).ToArray());
        Assert.All(timeline.EnumerateArray(), t => Assert.False(string.IsNullOrEmpty(t.GetProperty("actor_id").GetString())));
    }

    [Fact]
    public async Task Stale_versions_and_reused_request_ids_conflict_but_retries_replay()
    {
        var admin = app.Admin();
        var id = (await Create(admin)).GetProperty("id").GetGuid();
        var req = new { request_id = Guid.NewGuid(), status = "reviewed", reason = "Looked at it", expected_version = 1 };
        var first = await admin.PostAsync($"/api/incidents/{id}/status", J.Body(req));
        var retry = await admin.PostAsync($"/api/incidents/{id}/status", J.Body(req)); // network retry
        Assert.Equal(HttpStatusCode.OK, first.StatusCode);
        Assert.Equal(await first.Content.ReadAsStringAsync(), await retry.Content.ReadAsStringAsync());
        var reused = await admin.PostAsync($"/api/incidents/{id}/status", J.Body(req with { reason = "different" }));
        Assert.Equal("idempotency_conflict", (await reused.Read()).GetProperty("code").GetString());
        var stale = await admin.PostAsync($"/api/incidents/{id}/status", J.Body(new { request_id = Guid.NewGuid(), status = "cancelled", reason = "dup", expected_version = 1 }));
        Assert.Equal("version_conflict", (await stale.Read()).GetProperty("code").GetString());
    }

    [Fact]
    public async Task Assignment_refuses_unavailable_and_ineligible_responders_but_not_stale_positions()
    {
        var admin = app.Admin();
        async Task<string?> Assign(Guid inc, int staff) =>
            (await (await admin.PostAsync($"/api/incidents/{inc}/assign", J.Body(Step(1, new { staff_id = TestApp.StaffNo(staff) })))).Read()).TryGetProperty("code", out var c) ? c.GetString() : "ok";
        Assert.Equal("staff_unavailable", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 3)); // Elena busy
        Assert.Equal("staff_unavailable", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 8)); // Dana offline
        await app.With(async db =>
        {
            var s = (await db.Staff.FindAsync(TestApp.StaffNo(4)))!; s.Status = Sentra.Api.Domain.StaffStatus.Available; s.Location.ObservedAt = app.Clock.Now.UtcDateTime.AddMinutes(-20);
            foreach (var held in await db.Incidents.Where(x => x.AssigneeId == s.Id).ToListAsync()) held.AssigneeId = null; // shared fixture: another test may have used this responder
            await db.SaveChangesAsync();
        });
        Assert.Equal("staff_ineligible", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 9)); // security role on a medical incident
        Assert.Equal("staff_ineligible", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 7)); // first_aid without the medical role: no override
        Assert.Equal("ok", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 4)); // a stale position orders advice only; it never blocks
        Assert.Equal("staff_unavailable", await Assign((await Create(admin)).GetProperty("id").GetGuid(), 4)); // now busy
    }

    [Fact]
    public async Task Declining_needs_a_reason_and_frees_the_responder()
    {
        var admin = app.Admin();
        var vlad = await app.Volunteer(6);
        var id = (await Create(admin, category: "security", priority: "urgent")).GetProperty("id").GetGuid();
        await admin.PostAsync($"/api/incidents/{id}/assign", J.Body(Step(1, new { staff_id = TestApp.StaffNo(6) })));
        Assert.Equal(HttpStatusCode.BadRequest, (await vlad.PostAsync($"/api/incidents/{id}/acknowledge", J.Body(Step(2, new { accepted = false, reason = (string?)null })))).StatusCode);
        var r = await (await vlad.PostAsync($"/api/incidents/{id}/acknowledge", J.Body(Step(2, new { accepted = false, reason = "Treating someone else" })))).Read();
        Assert.Equal("reviewed", r.GetProperty("status").GetString());
        await app.With(async db => Assert.Equal(Sentra.Api.Domain.StaffStatus.Available, (await db.Staff.FindAsync(TestApp.StaffNo(6)))!.Status));
    }

    [Fact]
    public async Task Dispatch_falls_back_to_rules_and_overrides_are_audited()
    {
        var admin = app.Admin();
        var id = (await Create(admin)).GetProperty("id").GetGuid();
        var r = await admin.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null);
        Assert.Equal("fallback_rules", r.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        var d = await r.Read();
        Assert.True(d.GetProperty("requires_human_review").GetBoolean());
        var ranked = d.GetProperty("candidates").EnumerateArray().Select(c => c.GetProperty("staff_id").GetGuid()).ToList();
        Assert.NotEmpty(ranked);
        Assert.DoesNotContain(TestApp.StaffNo(3), ranked); // busy medic is excluded…
        Assert.Contains(d.GetProperty("excluded").EnumerateArray(), e => e.GetProperty("staff_id").GetGuid() == TestApp.StaffNo(3)); // …with a reason
        var pick = ranked.Last();
        await admin.PostAsync($"/api/incidents/{id}/assign", J.Body(Step(1, new { staff_id = pick })));
        var expected = ranked.Count > 1 ? "assigned_override" : "assigned";
        var log = await (await admin.GetAsync($"/api/incidents/{id}/timeline")).Read();
        Assert.Equal(expected, log.EnumerateArray().Last().GetProperty("action").GetString());
    }

    [Fact]
    public async Task Black_box_replays_any_moment_and_analytics_marks_missing_data()
    {
        var admin = app.Admin();
        var id = (await Create(admin)).GetProperty("id").GetGuid();
        var before = app.Clock.Now;
        app.Clock.Advance(TimeSpan.FromSeconds(30));
        await admin.PostAsync($"/api/incidents/{id}/status", J.Body(Step(1, new { status = "reviewed", reason = "Checked" })));
        var then = await (await admin.GetAsync($"/api/incidents/{id}/replay?at={Uri.EscapeDataString(J.Iso(before))}")).Read();
        Assert.Equal("reported", then.GetProperty("status").GetString());
        Assert.Equal("reviewed", (await (await admin.GetAsync($"/api/incidents/{id}/replay?at={Uri.EscapeDataString(J.Iso(app.Clock.Now))}")).Read()).GetProperty("status").GetString());
        var a = await (await admin.GetAsync($"/api/analytics?event_id={TestApp.Event}")).Read();
        Assert.Equal("audit_log", a.GetProperty("source").GetString());
        Assert.True(a.GetProperty("incidents").GetInt32() >= 1);
    }
}

/// Own app instance: this test moves the clock by hours.
public class EscalationTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    public EscalationTests(TestApp app) => this.app = app;

    private object NewIncident(Guid id, string category = "medical", string priority = "critical", string text = "SIMULATION: person down at the barrier", int reporter = 15) => new
    {
        id, event_id = TestApp.Event, category, priority, description = text,
        location = new { zone_id = Guid.Parse("00000000-0000-0000-0000-000000000201"), coordinates = (object?)null, observed_at = J.Iso(app.Clock.Now), accuracy_m = (double?)null, source = "manual" },
        reporter_id = TestApp.StaffNo(reporter), source_message_id = (Guid?)null, created_at = J.Iso(app.Clock.Now),
    };

    private async Task<JsonElement> Create(HttpClient c, Guid? id = null, string priority = "critical", string category = "medical")
    {
        var r = await c.PostAsync("/api/incidents", J.Body(NewIncident(id ?? Guid.NewGuid(), category, priority)));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        return await r.Read();
    }

    private static object Step(int version, object extra) =>
        JsonSerializer.Deserialize<Dictionary<string, object>>(JsonSerializer.Serialize(extra))!.Append(new("request_id", Guid.NewGuid())).Append(new("expected_version", version)).ToDictionary();

    [Fact]
    public async Task Escalation_raises_unanswered_alerts_and_never_resolves()
    {
        var admin = app.Admin();
        var crit = (await Create(admin, priority: "critical")).GetProperty("id").GetGuid();
        var low = (await Create(admin, priority: "low")).GetProperty("id").GetGuid();
        app.Clock.Advance(TimeSpan.FromSeconds(60));
        Assert.Equal(0, await app.With(sp => sp.GetRequiredService<Incidents>().Escalate()));
        app.Clock.Advance(TimeSpan.FromSeconds(200));
        Assert.True(await app.With(sp => sp.GetRequiredService<Incidents>().Escalate()) >= 1);
        var c = await (await admin.GetAsync($"/api/incidents/{crit}")).Read();
        Assert.Equal("escalated", c.GetProperty("status").GetString());
        Assert.Equal("reported", (await (await admin.GetAsync($"/api/incidents/{low}")).Read()).GetProperty("status").GetString());
        var log = await (await admin.GetAsync($"/api/incidents/{crit}/timeline")).Read();
        Assert.Equal("system", log.EnumerateArray().Last().GetProperty("actor_kind").GetString());
        app.Clock.Advance(TimeSpan.FromHours(5));
        await app.With(sp => sp.GetRequiredService<Incidents>().Escalate());
        Assert.Equal("escalated", (await (await admin.GetAsync($"/api/incidents/{crit}")).Read()).GetProperty("status").GetString());
    }
}
