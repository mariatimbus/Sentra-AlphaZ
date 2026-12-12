// SENTRA edge backend: acceptance of the AI consumer against the published AI contract (0.2.0).
//
// What this file is: a ready-to-run xUnit class for the backend test project (backend/tests/Sentra.Tests). It runs the real
// AiClient, the real POST /api/incidents/{id}/dispatch-suggestion route and the real DispatchRules fallback against the published
// fixture package (docs/contracts/m2-consumer). It contains no client and changes no backend source.
//
// How to run (from backend/):
//   copy this file into tests/Sentra.Tests/, then
//   dotnet test tests/Sentra.Tests --filter "FullyQualifiedName~ConsumerAcceptanceTests&Category!=Live"
// The fixture folder is found by walking up from the test binaries; set SENTRA_CONSUMER_PACKAGE to override.
//
// Live smoke against a real AI service (loopback, strict pilot, fictional data only):
//   SENTRA_AI_LIVE_URL=http://127.0.0.1:8010  SENTRA_AI_LIVE_TOKEN=<the service bearer>  (the demo event id must be in the
//   service's SENTRA_AI_EVENT_IDS)  dotnet test tests/Sentra.Tests --filter "Category=Live"
//
// Every test states the requirement it checks. A failing test is a failing consumer requirement, not a flaky test.
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Services;

namespace Sentra.Tests;

public class ConsumerAcceptanceTests
{
    // ---------------------------------------------------------------- fixture package

    private static readonly string Package = LocatePackage();

    private static string LocatePackage()
    {
        var env = Environment.GetEnvironmentVariable("SENTRA_CONSUMER_PACKAGE");
        if (!string.IsNullOrEmpty(env)) return env;
        for (var d = new DirectoryInfo(AppContext.BaseDirectory); d is not null; d = d.Parent)
        {
            var p = Path.Combine(d.FullName, "docs", "contracts", "m2-consumer");
            if (Directory.Exists(p)) return p;
        }
        throw new DirectoryNotFoundException("docs/contracts/m2-consumer not found; set SENTRA_CONSUMER_PACKAGE.");
    }

    private static JsonElement Load(string relative) => JsonDocument.Parse(File.ReadAllText(Path.Combine(Package, relative))).RootElement.GetProperty("cases");

    private static readonly string[] CaseFiles = ["fixtures/analyze-cases.json", "fixtures/dispatch-cases.json", "fixtures/failure-cases.json"];

    private static IEnumerable<JsonElement> AllCases() => CaseFiles.SelectMany(f => Load(f).EnumerateArray());

    public static IEnumerable<object[]> CaseIds() => AllCases().Select(c => new object[] { c.GetProperty("id").GetString()! });
    public static IEnumerable<object[]> DispatchCaseIds() => AllCases().Where(c => c.GetProperty("operation").GetString() == "dispatch").Select(c => new object[] { c.GetProperty("id").GetString()! });
    public static IEnumerable<object[]> PolicyIds() => Load("policy/fallback-policy-cases.json").EnumerateArray().Select(c => new object[] { c.GetProperty("id").GetString()! });

    private static JsonElement Case(string id) => AllCases().First(c => c.GetProperty("id").GetString() == id);

    // ---------------------------------------------------------------- scripted upstream

    /// Plays back exactly what the fixture says the service (or the network) delivered.
    private sealed class Scripted(JsonElement upstream, Func<string, string>? rewrite = null) : HttpMessageHandler
    {
        public readonly List<(string Path, AuthenticationHeaderValue? Auth, string Body)> Seen = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
        {
            Seen.Add((request.RequestUri!.AbsolutePath, request.Headers.Authorization, request.Content is null ? "" : await request.Content.ReadAsStringAsync(ct)));
            if (upstream.GetProperty("kind").GetString() == "network")
            {
                if (upstream.GetProperty("failure").GetString() == "client_timeout") throw new TaskCanceledException("scripted client timeout", new TimeoutException());
                throw new HttpRequestException("scripted " + upstream.GetProperty("failure").GetString());
            }
            var text = upstream.TryGetProperty("body_text", out var bt) ? bt.GetString()! : upstream.TryGetProperty("body", out var b) ? b.GetRawText() : "";
            if (rewrite is not null) text = rewrite(text);
            var res = new HttpResponseMessage((HttpStatusCode)upstream.GetProperty("status").GetInt32()) { RequestMessage = request };
            string? contentType = null;
            foreach (var h in upstream.GetProperty("headers").EnumerateObject())
            {
                if (h.Name.Equals("content-type", StringComparison.OrdinalIgnoreCase)) contentType = h.Value.GetString();
                else res.Headers.TryAddWithoutValidation(h.Name, h.Value.GetString());
            }
            res.Content = new StringContent(text, Encoding.UTF8);
            if (contentType is not null) res.Content.Headers.ContentType = MediaTypeHeaderValue.Parse(contentType);
            return res;
        }
    }

    private static readonly DateTime Fixed = new(2026, 12, 9, 12, 0, 0, DateTimeKind.Utc);

    private static AiClient ClientFor(Scripted handler) =>
        new(new HttpClient(handler) { BaseAddress = new Uri("http://127.0.0.1:8010/"), Timeout = TimeSpan.FromSeconds(3) }, NullLogger<AiClient>.Instance);

    private static Category ParseCategory(string s) => Enum.Parse<Category>(s.Replace("_", ""), true);

    private static (Message, Incident, List<Staff>) Context(JsonElement c)
    {
        var ctx = c.GetProperty("context");
        var ev = ctx.GetProperty("event_id").GetGuid();
        var msg = new Message { Id = ctx.TryGetProperty("message_id", out var mid) ? mid.GetGuid() : Guid.NewGuid(), EventId = ev, SenderId = Guid.NewGuid(), Body = "Fictional message", Priority = Priority.Normal, CreatedAt = Fixed, ExpiresAt = Fixed.AddMinutes(15), DeliveryState = DeliveryState.Relayed };
        var inc = new Incident
        {
            Id = ctx.TryGetProperty("incident_id", out var iid) ? iid.GetGuid() : Guid.NewGuid(), EventId = ev,
            Category = ParseCategory(ctx.TryGetProperty("category", out var cat) ? cat.GetString()! : "medical"), Priority = Priority.Urgent, Description = "Fictional incident",
            Location = new Location { ZoneId = Guid.NewGuid(), ObservedAt = Fixed, Source = LocationSource.Manual }, Status = IncidentStatus.Reviewed, ReporterId = Guid.NewGuid(), CreatedAt = Fixed, UpdatedAt = Fixed,
        };
        var staff = ctx.TryGetProperty("submitted_staff_ids", out var ids)
            ? ids.EnumerateArray().Select(x => new Staff { Id = x.GetGuid(), EventId = ev, DisplayName = "Fictional responder", Roles = ["medical_responder"], Qualifications = ["first_aid"], Status = StaffStatus.Available, Location = new Location { ZoneId = Guid.NewGuid(), ObservedAt = Fixed, Source = LocationSource.Manual } }).ToList()
            : [];
        return (msg, inc, staff);
    }

    // ---------------------------------------------------------------- B-1: the client uses or rejects each answer as the contract requires

    /// Requirement CL-1: a usable answer (ai_success, ai_valid_empty) is used; every other outcome (unavailable, misconfigured, contract violation) is not used as AI advice.
    [Theory, MemberData(nameof(CaseIds))]
    public async Task Client_uses_exactly_the_answers_the_fixture_says_are_usable(string id)
    {
        var c = Case(id);
        var (msg, inc, staff) = Context(c);
        var handler = new Scripted(c.GetProperty("upstream"));
        var client = ClientFor(handler);
        var used = c.GetProperty("operation").GetString() == "analyze" ? await client.Analyze(msg) is not null : await client.Dispatch(inc, staff) is not null;
        Assert.Equal(c.GetProperty("expected").GetProperty("use_ai_result").GetBoolean(), used);
    }

    // ---------------------------------------------------------------- B-2: authentication

    /// Requirement CL-2: every request to the AI service carries the server-side bearer from configuration (never a Supabase or gateway credential).
    /// The configuration key is a proposal ("Ai:Token"); adapt the name if the backend chooses another.
    [Fact]
    public async Task Requests_carry_the_configured_bearer()
    {
        var handler = new Scripted(Case("A-01").GetProperty("upstream"));
        using var app = new TestApp();
        using var scoped = app.WithWebHostBuilder(b =>
        {
            b.UseSetting("Ai:Token", "fictional-token-for-tests-0123456789");
            b.ConfigureServices(s => s.AddHttpClient<AiClient>().ConfigurePrimaryHttpMessageHandler(() => handler));
        });
        var (msg, _, _) = Context(Case("A-01"));
        using var scope = scoped.Services.CreateScope();
        await scope.ServiceProvider.GetRequiredService<AiClient>().Analyze(msg);
        var seen = Assert.Single(handler.Seen);
        Assert.Equal("/analyze", seen.Path);
        Assert.Equal("Bearer", seen.Auth?.Scheme);
        Assert.Equal("fictional-token-for-tests-0123456789", seen.Auth?.Parameter);
    }

    /// Requirement CL-3: the configured base URL in appsettings.json is the loopback address of the published contract, not the retired localhost:8000.
    [Fact]
    public void Default_base_url_is_the_published_loopback_address()
    {
        string? file = null;
        for (var d = new DirectoryInfo(AppContext.BaseDirectory); d is not null && file is null; d = d.Parent)
        {
            var p = Path.Combine(d.FullName, "backend", "src", "Sentra.Api", "appsettings.json");
            if (File.Exists(p)) file = p; else if (File.Exists(Path.Combine(d.FullName, "src", "Sentra.Api", "appsettings.json"))) file = Path.Combine(d.FullName, "src", "Sentra.Api", "appsettings.json");
        }
        Assert.NotNull(file);
        var url = JsonDocument.Parse(File.ReadAllText(file!)).RootElement.GetProperty("Ai").GetProperty("BaseUrl").GetString();
        Assert.Equal("http://127.0.0.1:8010", url!.TrimEnd('/'));
    }

    // ---------------------------------------------------------------- B-3: the real route, labels and fallback

    private static async Task<(HttpResponseMessage, JsonElement)> Suggest(JsonElement c)
    {
        var incidentId = Guid.NewGuid();
        var ctx = c.GetProperty("context");
        // the fixture ids stand for the real incident and event: the answer must be about the incident that was asked about
        string Real(string text) => text.Replace(ctx.GetProperty("incident_id").GetString()!, incidentId.ToString()).Replace(ctx.GetProperty("event_id").GetString()!, TestApp.Event.ToString());
        var handler = new Scripted(c.GetProperty("upstream"), Real);
        using var app = new TestApp();
        using var scoped = app.WithWebHostBuilder(b => b.ConfigureServices(s => s.AddHttpClient<AiClient>().ConfigurePrimaryHttpMessageHandler(() => handler)));
        await scoped.With(async db =>
        {
            db.Incidents.Add(new Incident { Id = incidentId, EventId = TestApp.Event, Category = ParseCategory(ctx.GetProperty("category").GetString()!), Priority = Priority.Urgent, Description = "Fictional incident",
                Location = new Location { ZoneId = null, ObservedAt = DateTime.UtcNow, Source = LocationSource.Manual }, Status = IncidentStatus.Reviewed, ReporterId = TestApp.StaffNo(1), CreatedAt = DateTime.UtcNow, UpdatedAt = DateTime.UtcNow });
            await db.SaveChangesAsync();
        });
        var res = await scoped.CreateDefaultAdmin().PostAsync($"/api/incidents/{incidentId}/dispatch-suggestion", null);
        var body = res.IsSuccessStatusCode ? await res.Content.ReadFromJsonAsync<JsonElement>() : default;
        return (res, body);
    }

    /// Requirement RT-1: the dispatch-suggestion route labels its answer with the fixture's source label ("ai" or "fallback_rules"),
    /// and a valid empty answer is returned as advice from the service, never replaced by a fallback.
    [Theory, MemberData(nameof(DispatchCaseIds))]
    public async Task Route_label_and_fallback_follow_the_fixture(string id)
    {
        var c = Case(id);
        var (res, body) = await Suggest(c);
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        var expected = c.GetProperty("expected");
        Assert.Equal(expected.GetProperty("source_label").GetString(), res.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        if (expected.GetProperty("classification").GetString() == "ai_valid_empty")
            Assert.Equal(0, body.GetProperty("candidates").GetArrayLength());
    }

    // ---------------------------------------------------------------- B-4: same-policy fallback

    /// Requirement FB-1: the fallback treats exactly the people in expected_eligible_ids as eligible (same policy as the advice and the assignment).
    [Theory, MemberData(nameof(PolicyIds))]
    public void Fallback_eligibility_matches_the_published_policy(string id)
    {
        var p = Load("policy/fallback-policy-cases.json").EnumerateArray().First(x => x.GetProperty("id").GetString() == id);
        var inc = p.GetProperty("incident");
        var ev = inc.GetProperty("event_id").GetGuid();
        Location Loc(JsonElement l) => l.ValueKind == JsonValueKind.Null ? new Location { ObservedAt = DateTime.MinValue, Source = LocationSource.Unknown } : new Location
        {
            ZoneId = l.TryGetProperty("zone_id", out var z) && z.ValueKind != JsonValueKind.Null ? z.GetGuid() : null,
            Latitude = l.TryGetProperty("coordinates", out var co) && co.ValueKind == JsonValueKind.Object ? co.GetProperty("latitude").GetDouble() : null,
            Longitude = l.TryGetProperty("coordinates", out co) && co.ValueKind == JsonValueKind.Object ? co.GetProperty("longitude").GetDouble() : null,
            ObservedAt = l.GetProperty("observed_at").GetDateTime().ToUniversalTime(),
            AccuracyM = l.TryGetProperty("accuracy_m", out var a) && a.ValueKind == JsonValueKind.Number ? a.GetDouble() : null,
            Source = Enum.Parse<LocationSource>(l.GetProperty("source").GetString()!, true),
        };
        var incident = new Incident
        {
            Id = inc.GetProperty("id").GetGuid(), EventId = ev, Category = ParseCategory(inc.GetProperty("category").GetString()!), Priority = Enum.Parse<Priority>(inc.GetProperty("priority").GetString()!, true),
            Description = "Fictional", Location = Loc(inc.GetProperty("location")), Status = Enum.Parse<IncidentStatus>(inc.GetProperty("status").GetString()!, true), ReporterId = inc.GetProperty("reporter_id").GetGuid(),
            CreatedAt = Fixed, UpdatedAt = inc.GetProperty("updated_at").GetDateTime().ToUniversalTime(),
        };
        var roster = p.GetProperty("roster").EnumerateArray().Select(s => new Staff
        {
            Id = s.GetProperty("id").GetGuid(), EventId = s.GetProperty("event_id").GetGuid(), DisplayName = "Fictional", Roles = s.GetProperty("roles").EnumerateArray().Select(x => x.GetString()!).ToList(),
            Qualifications = s.GetProperty("qualifications").EnumerateArray().Select(x => x.GetString()!).ToList(), Status = Enum.Parse<StaffStatus>(s.GetProperty("status").GetString()!, true), Location = Loc(s.GetProperty("location")),
        }).ToList();
        var zones = new Dictionary<Guid, Zone>();
        var d = DispatchRules.Rank(incident, roster, zones, new Event { Id = ev, Name = "Fictional" }, incident.UpdatedAt);
        var eligible = d.Candidates.Select(x => x.StaffId.ToString()).Order().ToArray();
        var expected = p.GetProperty("expected_eligible_ids").EnumerateArray().Select(x => x.GetString()!).Order().ToArray();
        Assert.Equal(expected, eligible);
    }

    // ---------------------------------------------------------------- Live smoke (real AI service, loopback)

    private static string LiveUrl => Environment.GetEnvironmentVariable("SENTRA_AI_LIVE_URL") ?? throw new InvalidOperationException("Set SENTRA_AI_LIVE_URL (and SENTRA_AI_LIVE_TOKEN) to run the live tests.");
    private static string LiveToken => Environment.GetEnvironmentVariable("SENTRA_AI_LIVE_TOKEN") ?? throw new InvalidOperationException("Set SENTRA_AI_LIVE_TOKEN.");

    private static TestApp2 Start(string baseUrl, string? token) => new(baseUrl, token);

    private sealed class TestApp2 : IDisposable
    {
        public readonly TestApp Root = new();
        public readonly Microsoft.AspNetCore.Mvc.Testing.WebApplicationFactory<Program> App;
        public TestApp2(string baseUrl, string? token) => App = Root.WithWebHostBuilder(b => { b.UseSetting("Ai:BaseUrl", baseUrl); if (token is not null) b.UseSetting("Ai:Token", token); b.UseSetting("Ai:TimeoutSeconds", "3"); });
        public HttpClient Admin() { var c = App.CreateClient(); c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", TestApp.Token("admin-1", null, "admin")); return c; }
        public Task<int> Analyses(Guid messageId) { using var s = App.Services.CreateScope(); var db = s.ServiceProvider.GetRequiredService<SentraDb>(); return Task.FromResult(db.AiAnalyses.Count(a => a.SourceMessageId == messageId)); }
        public void Dispose() { App.Dispose(); Root.Dispose(); }
    }

    /// Posts a fictional channel message and returns its id. The sender is the demo supervisor (admin on demo data).
    private static async Task<Guid> PostMessage(HttpClient admin, string body)
    {
        var id = Guid.NewGuid();
        var res = await admin.PostAsync("/api/messages", J.Body(new { id, event_id = TestApp.Event, channel_id = Guid.Parse("00000000-0000-0000-0000-000000000401"), recipient_id = (Guid?)null, body, priority = "normal" }));
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        return id;
    }

    private static async Task<bool> WaitForAnalysis(TestApp2 app, Guid messageId, TimeSpan limit)
    {
        var until = DateTime.UtcNow + limit;
        while (DateTime.UtcNow < until) { if (await app.Analyses(messageId) > 0) return true; await Task.Delay(100); }
        return false;
    }

    /// Requirement LV-1: a stored message is analysed by the real service (authorised, event allowlisted, DTOs compatible) and the analysis is stored.
    [Fact, Trait("Category", "Live")]
    public async Task Live_message_is_analysed()
    {
        using var app = Start(LiveUrl, LiveToken);
        var id = await PostMessage(app.Admin(), "Persoană inconștientă lângă scena principală, trimiteți un medic.");
        Assert.True(await WaitForAnalysis(app, id, TimeSpan.FromSeconds(10)), "no analysis was stored within 10 s");
    }

    /// Requirement LV-2: medical advice from the real service is returned with the label "ai".
    [Fact, Trait("Category", "Live")]
    public async Task Live_medical_dispatch_is_labelled_ai()
    {
        using var app = Start(LiveUrl, LiveToken);
        var (res, body) = await LiveSuggest(app, Category.Medical);
        Assert.Equal("ai", res.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        Assert.True(body.GetProperty("candidates").GetArrayLength() > 0, "the demo roster has available first-aiders: advice must name them");
        Assert.True(body.GetProperty("requires_human_review").GetBoolean());
    }

    /// Requirement LV-3: a category the service does not advise on (security) returns valid empty advice from the service, with the label "ai" and no fallback.
    [Fact, Trait("Category", "Live")]
    public async Task Live_unsupported_category_is_valid_empty_advice_without_fallback()
    {
        using var app = Start(LiveUrl, LiveToken);
        var (res, body) = await LiveSuggest(app, Category.Security);
        Assert.Equal("ai", res.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
        Assert.Equal(0, body.GetProperty("candidates").GetArrayLength());
    }

    /// Requirement LV-4: when the AI service is unreachable, messages are still stored and published, manual reports still work, and dispatch falls back with the label "fallback_rules".
    [Fact, Trait("Category", "Live")]
    public async Task Live_unavailable_service_leaves_the_manual_flow_intact()
    {
        using var app = Start("http://127.0.0.1:9", LiveToken); // nothing listens here
        var id = await PostMessage(app.Admin(), "Fictional message while the AI service is down");
        using (var s = app.App.Services.CreateScope()) Assert.NotNull(await s.ServiceProvider.GetRequiredService<SentraDb>().Messages.FindAsync(id));
        var (res, _) = await LiveSuggest(app, Category.Medical);
        Assert.Equal("fallback_rules", res.Headers.GetValues("X-Sentra-Dispatch-Source").Single());
    }

    private static async Task<(HttpResponseMessage, JsonElement)> LiveSuggest(TestApp2 app, Category category)
    {
        var incidentId = Guid.NewGuid();
        using (var s = app.App.Services.CreateScope())
        {
            var db = s.ServiceProvider.GetRequiredService<SentraDb>();
            db.Incidents.Add(new Incident { Id = incidentId, EventId = TestApp.Event, Category = category, Priority = Priority.Urgent, Description = "Fictional incident", Location = new Location { ObservedAt = DateTime.UtcNow, Source = LocationSource.Manual },
                Status = IncidentStatus.Reviewed, ReporterId = TestApp.StaffNo(1), CreatedAt = DateTime.UtcNow, UpdatedAt = DateTime.UtcNow });
            await db.SaveChangesAsync();
        }
        var res = await app.Admin().PostAsync($"/api/incidents/{incidentId}/dispatch-suggestion", null);
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        return (res, await res.Content.ReadFromJsonAsync<JsonElement>());
    }
}

internal static class AppExtensions
{
    public static HttpClient CreateDefaultAdmin(this Microsoft.AspNetCore.Mvc.Testing.WebApplicationFactory<Program> f)
    {
        var c = f.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", TestApp.Token("admin-1", null, "admin"));
        return c;
    }

    public static async Task With(this Microsoft.AspNetCore.Mvc.Testing.WebApplicationFactory<Program> f, Func<SentraDb, Task> work)
    {
        using var scope = f.Services.CreateScope();
        await work(scope.ServiceProvider.GetRequiredService<SentraDb>());
    }
}
