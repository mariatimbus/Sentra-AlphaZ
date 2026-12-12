using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Extensions.DependencyInjection;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Services;

namespace Sentra.Tests;

/// Acceptance of the M2 side of the M3 integration (docs/contracts/ai-integration.md sections 6, 8, 9) and of the authorization model.
/// The AI service is replaced by a controllable stand-in, so every failure class and every contract violation can be produced.
public sealed class AiApp : WebApplicationFactory<Program>
{
    public Func<HttpRequestMessage, string, HttpResponseMessage> Answer { get; set; } = (_, _) => new HttpResponseMessage(HttpStatusCode.ServiceUnavailable);
    public int Calls;
    public readonly ManualClock Clock = new();
    private readonly string _db = Path.Combine(Path.GetTempPath(), $"sentra-ai-{Guid.NewGuid():N}.db");

    private sealed class Stand(AiApp app) : HttpMessageHandler
    {
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage r, CancellationToken ct)
        {
            Interlocked.Increment(ref app.Calls);
            return app.Answer(r, r.Content is null ? "" : await r.Content.ReadAsStringAsync(ct));
        }
    }

    protected override void ConfigureWebHost(IWebHostBuilder b)
    {
        b.UseSetting("ConnectionStrings:Sentra", $"Data Source={_db}");
        b.UseSetting("Supabase:JwtSecret", TestApp.Secret);
        b.UseSetting("Supabase:Url", "");
        b.UseSetting("Escalation:Enabled", "false");
        b.UseSetting("Sentra:Demo", "true");
        b.UseSetting("Ai:BaseUrl", "http://127.0.0.1:8010");
        b.UseSetting("Ai:Token", "temporary-test-token");
        b.UseSetting("Gateway:Keys:phone1", Convert.ToBase64String(TestApp.GatewayKey));
        b.UseSetting("Gateway:KeyEvents:phone1", TestApp.Event.ToString());
        b.UseSetting("Gateway:HubSigningKeyFile", _db + ".hub.pem");
        b.ConfigureServices(s =>
        {
            s.AddSingleton<TimeProvider>(Clock);
            s.AddHttpClient<AiClient>().ConfigurePrimaryHttpMessageHandler(() => new Stand(this));
        });
    }

    public HttpClient As(string sub, string role = "volunteer", string? email = null)
    {
        var c = CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", TestApp.Token(sub, email, role));
        return c;
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        foreach (var f in new[] { _db, _db + ".hub.pem" }) try { File.Delete(f); } catch (IOException) { }
    }
}

public class AiIntegrationTests
{
    private static HttpResponseMessage Json200(object o) =>
        new(HttpStatusCode.OK) { Content = new StringContent(JsonSerializer.Serialize(o, Sentra.Api.Contracts.Json.Options), Encoding.UTF8, "application/json") };

    private static async Task<Guid> NewIncident(AiApp app, HttpClient admin, string category = "medical")
    {
        var id = Guid.NewGuid();
        var r = await admin.PostAsync("/api/incidents", J.Body(new
        {
            id, event_id = TestApp.Event, category, priority = "urgent", description = "SIMULATION: fictional report",
            location = new { zone_id = Guid.Parse("00000000-0000-0000-0000-000000000201"), coordinates = (object?)null, observed_at = J.Iso(app.Clock.Now), accuracy_m = (double?)null, source = "manual" },
            reporter_id = TestApp.StaffNo(15), source_message_id = (Guid?)null, created_at = J.Iso(app.Clock.Now),
        }));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        return id;
    }

    /// An answer built from the request itself: nobody ranked, everybody excluded with a reason (a valid, complete, empty answer).
    private static HttpResponseMessage EmptyAdvice(string request)
    {
        using var doc = JsonDocument.Parse(request);
        var inc = doc.RootElement.GetProperty("incident");
        return Json200(new
        {
            event_id = inc.GetProperty("event_id").GetGuid(), incident_id = inc.GetProperty("id").GetGuid(), candidates = Array.Empty<object>(),
            excluded = doc.RootElement.GetProperty("staff").EnumerateArray().Select(s => new { staff_id = s.GetProperty("id").GetGuid(), reasons = new[] { "NOT_AVAILABLE: fictional" } }).ToArray(),
            requires_human_review = true, generated_at = J.Iso(DateTimeOffset.UtcNow),
        });
    }

    [Fact]
    public async Task A_valid_empty_answer_is_shown_as_AI_advice_and_never_triggers_the_fallback()
    {
        using var app = new AiApp { Answer = (_, body) => EmptyAdvice(body) };
        var admin = app.As("admin-1", "admin");
        var id = await NewIncident(app, admin);
        var r = await admin.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null);
        Assert.Equal("ai", r.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        Assert.Equal("ok", r.Headers.GetValues("X-Sentra-Ai-State").Single());
        var d = await r.Read();
        Assert.Empty(d.GetProperty("candidates").EnumerateArray());
        Assert.Equal(16, d.GetProperty("excluded").GetArrayLength());
    }

    [Fact]
    public async Task The_AI_call_carries_the_server_side_bearer()
    {
        string? seen = null;
        using var app = new AiApp { Answer = (req, body) => { seen = req.Headers.Authorization?.ToString(); return EmptyAdvice(body); } };
        var admin = app.As("admin-1", "admin");
        await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin)}/dispatch-suggestion", null);
        Assert.Equal("Bearer temporary-test-token", seen);
    }

    [Theory]
    [InlineData(500, "degraded")]
    [InlineData(503, "degraded")]
    [InlineData(401, "misconfigured")]
    [InlineData(403, "misconfigured")]
    [InlineData(404, "misconfigured")]
    [InlineData(413, "misconfigured")]
    public async Task A_failure_falls_back_with_the_right_label_and_a_visible_state(int status, string state)
    {
        using var app = new AiApp { Answer = (_, _) => new HttpResponseMessage((HttpStatusCode)status) };
        var admin = app.As("admin-1", "admin");
        var r = await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin)}/dispatch-suggestion", null);
        Assert.Equal("fallback_rules", r.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        Assert.Equal(state, r.Headers.GetValues("X-Sentra-Ai-State").Single());
        Assert.Equal(state, (await (await admin.GetAsync("/api/ai/status")).Read()).GetProperty("state").GetString());
    }

    [Fact]
    public async Task A_permanent_failure_is_not_retried_on_every_request()
    {
        using var app = new AiApp { Answer = (_, _) => new HttpResponseMessage(HttpStatusCode.Unauthorized) };
        var admin = app.As("admin-1", "admin");
        var id = await NewIncident(app, admin);
        await admin.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null);
        await admin.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null);
        Assert.Equal(1, app.Calls);
        app.Clock.Advance(TimeSpan.FromSeconds(31)); // one low-rate probe is allowed
        await admin.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null);
        Assert.Equal(2, app.Calls);
    }

    [Fact]
    public async Task An_answer_that_ranks_someone_the_policy_forbids_is_rejected_and_the_fallback_is_used()
    {
        using var app = new AiApp
        {
            Answer = (_, body) =>
            {
                using var doc = JsonDocument.Parse(body);
                var inc = doc.RootElement.GetProperty("incident");
                var staff = doc.RootElement.GetProperty("staff").EnumerateArray().Select(s => s.GetProperty("id").GetGuid()).ToList();
                var bad = TestApp.StaffNo(9); // a security responder on a medical incident
                return Json200(new
                {
                    event_id = inc.GetProperty("event_id").GetGuid(), incident_id = inc.GetProperty("id").GetGuid(),
                    candidates = new[] { new { staff_id = bad, rank = 1, reasons = new[] { "ELIGIBLE: fictional" } } },
                    excluded = staff.Where(x => x != bad).Select(x => new { staff_id = x, reasons = new[] { "NOT_AVAILABLE: fictional" } }).ToArray(),
                    requires_human_review = true, generated_at = J.Iso(DateTimeOffset.UtcNow),
                });
            },
        };
        var admin = app.As("admin-1", "admin");
        var r = await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin)}/dispatch-suggestion", null);
        Assert.Equal("fallback_rules", r.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        Assert.Equal("contract_violation", r.Headers.GetValues("X-Sentra-Ai-State").Single());
    }

    [Fact]
    public async Task An_answer_without_candidates_is_a_contract_violation_not_a_server_error()
    {
        using var app = new AiApp { Answer = (_, _) => Json200(new { event_id = TestApp.Event, incident_id = Guid.NewGuid(), requires_human_review = true }) };
        var admin = app.As("admin-1", "admin");
        var r = await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin)}/dispatch-suggestion", null);
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        Assert.Equal("fallback_rules", r.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
    }

    [Fact]
    public async Task The_fallback_applies_the_medical_policy_and_accounts_for_everybody()
    {
        using var app = new AiApp();
        var admin = app.As("admin-1", "admin");
        var d = await (await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin)}/dispatch-suggestion", null)).Read();
        var ranked = d.GetProperty("candidates").EnumerateArray().Select(c => c.GetProperty("staff_id").GetGuid()).ToList();
        Assert.Equal(new[] { 1, 2, 4 }.Select(TestApp.StaffNo).OrderBy(x => x), ranked.OrderBy(x => x)); // medical role AND first_aid AND available
        Assert.Equal(16, ranked.Count + d.GetProperty("excluded").GetArrayLength());
        foreach (var c in d.GetProperty("candidates").EnumerateArray())
            Assert.DoesNotContain("GEOMETRIC", string.Join(" ", c.GetProperty("reasons").EnumerateArray().Select(x => x.GetString()))); // no coordinates: no invented distance
        var cristi = d.GetProperty("excluded").EnumerateArray().First(e => e.GetProperty("staff_id").GetGuid() == TestApp.StaffNo(7)); // first_aid without the medical role
        Assert.Contains(cristi.GetProperty("reasons").EnumerateArray(), x => x.GetString()!.StartsWith("ROLE_MISSING"));
    }

    [Fact]
    public async Task The_fallback_invents_no_policy_for_other_categories()
    {
        using var app = new AiApp();
        var admin = app.As("admin-1", "admin");
        var d = await (await admin.PostAsync($"/api/incidents/{await NewIncident(app, admin, "security")}/dispatch-suggestion", null)).Read();
        Assert.Empty(d.GetProperty("candidates").EnumerateArray());
        Assert.All(d.GetProperty("excluded").EnumerateArray(), e => Assert.Contains(e.GetProperty("reasons").EnumerateArray(), r => r.GetString()!.StartsWith("POLICY_UNDEFINED")));
    }

    [Fact]
    public async Task Platform_administration_grants_no_access_to_another_event()
    {
        using var app = new AiApp { Answer = (_, body) => EmptyAdvice(body) };
        var admin = app.As("admin-1", "admin");
        var other = Guid.NewGuid();
        Assert.Equal(HttpStatusCode.OK, (await admin.PostAsync("/api/events", J.Body(new { id = other, name = "Fictional second event" }))).StatusCode); // platform operation
        var incident = Guid.NewGuid();
        await using (var scope = app.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
            var reporter = new Staff { Id = Guid.NewGuid(), EventId = other, DisplayName = "Fictional", Roles = ["staff"], Status = StaffStatus.Available };
            db.Staff.Add(reporter);
            db.Incidents.Add(new Incident { Id = incident, EventId = other, Category = Category.Medical, Priority = Priority.Urgent, Description = "fictional", ReporterId = reporter.Id,
                Status = IncidentStatus.Reported, CreatedAt = DateTime.UtcNow, UpdatedAt = DateTime.UtcNow, Version = 1 });
            await db.SaveChangesAsync();
        }
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.GetAsync($"/api/incidents?event_id={other}")).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.GetAsync($"/api/staff?event_id={other}")).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.GetAsync($"/api/audit?event_id={other}")).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.GetAsync($"/api/analytics?event_id={other}")).StatusCode);
        var before = app.Calls;
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.PostAsync($"/api/incidents/{incident}/dispatch-suggestion", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.PostAsync($"/api/incidents/{incident}/assign",
            J.Body(new { request_id = Guid.NewGuid(), expected_version = 1, staff_id = Guid.NewGuid() }))).StatusCode);
        Assert.Equal(before, app.Calls); // no AI call for a foreign event
        Assert.Equal(HttpStatusCode.NotFound, (await admin.PostAsync($"/api/incidents/{Guid.NewGuid()}/dispatch-suggestion", null)).StatusCode);
    }

    [Fact]
    public async Task Event_staff_without_administration_cannot_request_advice_or_assign()
    {
        using var app = new AiApp();
        var admin = app.As("admin-1", "admin");
        var id = await NewIncident(app, admin);
        await using (var scope = app.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
            (await db.Staff.FindAsync(TestApp.StaffNo(1)))!.Email = "staff1@example.com";
            await db.SaveChangesAsync();
        }
        var volunteer = app.As("user-1", "volunteer", "staff1@example.com");
        Assert.Equal(HttpStatusCode.Forbidden, (await volunteer.PostAsync($"/api/incidents/{id}/dispatch-suggestion", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await volunteer.PostAsync($"/api/incidents/{id}/assign", J.Body(new { request_id = Guid.NewGuid(), expected_version = 1, staff_id = TestApp.StaffNo(1) }))).StatusCode);
        Assert.Equal(0, app.Calls);
    }

    [Fact]
    public async Task Stored_analyses_are_returned_only_to_people_who_may_read_the_original_message()
    {
        using var app = new AiApp();
        var admin = app.As("admin-1", "admin");
        var channels = await (await admin.GetAsync($"/api/channels?event_id={TestApp.Event}")).Read();
        Guid Ch(string n) => channels.EnumerateArray().First(c => c.GetProperty("name").GetString() == n).GetProperty("id").GetGuid();
        Guid restricted = Ch("supervisors"), medical = Ch("medical");
        var restrictedMsg = Guid.NewGuid(); var medicalMsg = Guid.NewGuid();
        foreach (var (mid, ch) in new[] { (restrictedMsg, restricted), (medicalMsg, medical) })
            Assert.Equal(HttpStatusCode.OK, (await admin.PostAsync("/api/messages", J.Body(new { id = mid, event_id = TestApp.Event, channel_id = (Guid?)ch, recipient_id = (Guid?)null, body = "SIMULATION: fictional text", priority = "normal" }))).StatusCode);
        await using (var scope = app.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
            foreach (var mid in new[] { restrictedMsg, medicalMsg })
                db.AiAnalyses.Add(new AiAnalysisRecord { Id = Guid.NewGuid(), EventId = TestApp.Event, SourceMessageId = mid, Json = $$"""{"source_message_id":"{{mid}}"}""", CreatedAt = DateTime.UtcNow });
            (await db.Staff.FindAsync(TestApp.StaffNo(1)))!.Email = "staff1@example.com";
            await db.SaveChangesAsync();
        }
        var visibleToMedic = await (await app.As("user-1", "volunteer", "staff1@example.com").GetAsync($"/api/analyses?event_id={TestApp.Event}")).Read();
        Assert.Equal([medicalMsg.ToString()], visibleToMedic.EnumerateArray().Select(x => x.GetProperty("source_message_id").GetString()!).ToArray());
        var visibleToLead = await (await admin.GetAsync($"/api/analyses?event_id={TestApp.Event}")).Read();
        Assert.Equal(2, visibleToLead.GetArrayLength());
    }

    [Fact]
    public async Task A_gateway_key_addresses_only_its_own_event()
    {
        using var app = new AiApp();
        var e = new Envelope
        {
            ProtocolVersion = 1, MessageId = Guid.NewGuid(), EventId = Guid.NewGuid(), SenderId = TestApp.StaffNo(2), Type = "message", Priority = "urgent",
            CreatedAt = J.Iso(app.Clock.Now), ExpiresAt = J.Iso(app.Clock.Now.AddMinutes(15)), HopLimit = 4, Payload = """{"body":"fictional"}""", KeyId = "phone1", AuthenticationTag = "",
            ChannelId = Guid.NewGuid(),
        };
        e = new Envelope
        {
            ProtocolVersion = 1, MessageId = e.MessageId, EventId = e.EventId, SenderId = e.SenderId, ChannelId = e.ChannelId, Type = e.Type, Priority = e.Priority, CreatedAt = e.CreatedAt,
            ExpiresAt = e.ExpiresAt, HopLimit = 4, Payload = e.Payload, KeyId = "phone1", AuthenticationTag = Gateway.Sign(e, TestApp.GatewayKey),
        };
        var r = await app.CreateClient().PostAsync("/api/gateway/envelopes", J.Body(new GatewayBatch { GatewayId = "phone-gw-1", Envelopes = [e] }));
        var result = (await r.Read()).GetProperty("results")[0];
        Assert.Equal("rejected", result.GetProperty("result").GetString());
        Assert.Equal("key_not_bound_to_event", result.GetProperty("reason").GetString());
        // the outbox refuses it as well
        var outbox = await app.CreateClient().GetAsync($"/api/gateway/outbox?event_id={e.EventId}&wait=0");
        Assert.Equal(HttpStatusCode.Unauthorized, outbox.StatusCode);
    }

    [Fact]
    public async Task Manual_reporting_and_messages_work_while_the_AI_service_is_down()
    {
        using var app = new AiApp { Answer = (_, _) => throw new HttpRequestException("down") };
        var admin = app.As("admin-1", "admin");
        var id = await NewIncident(app, admin, "medical"); // manual incident, no AI involved
        Assert.Equal(HttpStatusCode.OK, (await admin.GetAsync($"/api/incidents/{id}")).StatusCode);
        var channels = await (await admin.GetAsync($"/api/channels?event_id={TestApp.Event}")).Read();
        var general = channels.EnumerateArray().First(c => c.GetProperty("name").GetString() == "general").GetProperty("id").GetGuid();
        var message = Guid.NewGuid();
        Assert.Equal(HttpStatusCode.OK, (await admin.PostAsync("/api/messages", J.Body(new { id = message, event_id = TestApp.Event, channel_id = (Guid?)general, recipient_id = (Guid?)null, body = "SIMULATION: SOS fictional", priority = "critical" }))).StatusCode);
        await Task.Delay(300);
        var list = await (await admin.GetAsync($"/api/channels/{general}/messages")).Read();
        Assert.Contains(list.EnumerateArray(), m => m.GetProperty("id").GetGuid() == message); // the original is stored whatever the AI does
    }

    private static HttpResponseMessage Summary(string body, bool valid = true)
    {
        using var doc = JsonDocument.Parse(body);
        return Json200(new
        {
            snapshot_id = doc.RootElement.GetProperty("snapshot_id").GetString(), event_id = doc.RootElement.GetProperty("event_id").GetGuid(), as_of = doc.RootElement.GetProperty("as_of").GetString(),
            summary_version = "summary-1", requires_human_review = valid, provenance = new { basis = "supplied_snapshot", note = "Computed only from the records supplied." },
            observed = new { }, derived = new { briefing = "Operational briefing (fictional)" }, experimental = new { label = "experimental", predictions = (object?)null }, unavailable_sections = new[] { "reported_messages" },
        });
    }

    [Fact]
    public async Task The_summary_snapshot_carries_ids_and_enumerations_only_and_a_valid_answer_is_returned()
    {
        string? sent = null;
        using var app = new AiApp { Answer = (req, body) => { sent = body; return Summary(body); } };
        var admin = app.As("admin-1", "admin");
        await NewIncident(app, admin);
        var r = await admin.PostAsync($"/api/ai/summary?event_id={TestApp.Event}&language=en", null);
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        Assert.Equal("Operational briefing (fictional)", (await r.Read()).GetProperty("derived").GetProperty("briefing").GetString());
        Assert.DoesNotContain("SIMULATION", sent!);   // no description or message text
        Assert.DoesNotContain("display_name", sent!); // no names
        Assert.DoesNotContain("description", sent!);
        Assert.Contains("\"incidents\"", sent!);
    }

    [Fact]
    public async Task A_summary_that_fails_validation_or_cannot_be_produced_is_unavailable_never_invented()
    {
        using var bad = new AiApp { Answer = (_, body) => Summary(body, valid: false) };
        Assert.Equal(HttpStatusCode.ServiceUnavailable, (await bad.As("admin-1", "admin").PostAsync($"/api/ai/summary?event_id={TestApp.Event}", null)).StatusCode);
        using var down = new AiApp();
        var r = await down.As("admin-1", "admin").PostAsync($"/api/ai/summary?event_id={TestApp.Event}", null);
        Assert.Equal(HttpStatusCode.ServiceUnavailable, r.StatusCode);
        Assert.Equal("ai_unavailable", (await r.Read()).GetProperty("code").GetString());
    }

    [Fact]
    public async Task The_summary_needs_event_administration_and_makes_no_AI_call_otherwise()
    {
        using var app = new AiApp { Answer = (_, body) => Summary(body) };
        var admin = app.As("admin-1", "admin");
        var other = Guid.NewGuid();
        await admin.PostAsync("/api/events", J.Body(new { id = other, name = "Fictional second event" }));
        Assert.Equal(HttpStatusCode.Forbidden, (await admin.PostAsync($"/api/ai/summary?event_id={other}", null)).StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, (await app.As("user-9", "volunteer").PostAsync($"/api/ai/summary?event_id={TestApp.Event}", null)).StatusCode);
        Assert.Equal(0, app.Calls);
    }
}
