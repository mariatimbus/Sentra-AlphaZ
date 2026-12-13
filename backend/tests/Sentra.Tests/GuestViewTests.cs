using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Claims;
using System.Text;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Sentra.Api.Auth;

namespace Sentra.Tests;

/// Guest view: anyone may watch the live event without an account, and may change nothing.
public class GuestViewTests : IClassFixture<TestApp>
{
    private readonly TestApp app;
    private readonly WebApplicationFactory<Program> on;
    public GuestViewTests(TestApp app)
    {
        this.app = app;
        on = app.WithWebHostBuilder(b => b.UseSetting("Sentra:GuestView", "true"));
    }

    private async Task<HttpClient> Guest()
    {
        var r = await on.CreateClient().PostAsync("/api/guest/session", null);
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var c = on.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", (await r.Read()).GetProperty("access_token").GetString());
        return c;
    }

    [Fact]
    public async Task Is_off_unless_configured()
    {
        Assert.Equal(HttpStatusCode.NotFound, (await app.CreateClient().PostAsync("/api/guest/session", null)).StatusCode);
    }

    [Fact]
    public async Task Sees_the_live_event_but_not_admin_channels_or_direct_messages()
    {
        var g = await Guest();
        var ev = await (await g.GetAsync($"/api/events/{TestApp.Event}")).Read();
        var channels = ev.GetProperty("channels").EnumerateArray().ToList();
        var all = (await (await app.Admin().GetAsync($"/api/events/{TestApp.Event}")).Read()).GetProperty("channels").EnumerateArray().ToList();
        Assert.NotEmpty(channels);
        Assert.All(channels, c => Assert.False(c.GetProperty("admin_only").GetBoolean()));
        Assert.Equal(all.Count(c => !c.GetProperty("admin_only").GetBoolean()), channels.Count);
        foreach (var c in channels) Assert.Equal(HttpStatusCode.OK, (await g.GetAsync($"/api/channels/{c.GetProperty("id")}/messages")).StatusCode);
        foreach (var c in all.Where(c => c.GetProperty("admin_only").GetBoolean()))
            Assert.Equal(HttpStatusCode.Forbidden, (await g.GetAsync($"/api/channels/{c.GetProperty("id")}/messages")).StatusCode);
        foreach (var path in new[] { "incidents", "staff", "crowd/forecasts", "red-cards" })
            Assert.Equal(HttpStatusCode.OK, (await g.GetAsync($"/api/{path}?event_id={TestApp.Event}")).StatusCode);
        Assert.Equal(0, (await (await g.GetAsync($"/api/messages/direct?event_id={TestApp.Event}")).Read()).GetArrayLength());
        Assert.Equal(System.Text.Json.JsonValueKind.Null, (await (await g.GetAsync($"/api/me?event_id={TestApp.Event}")).Read()).GetProperty("staff").ValueKind);
        Assert.Equal(HttpStatusCode.Forbidden, (await g.GetAsync($"/api/audit?event_id={TestApp.Event}")).StatusCode);
    }

    [Fact]
    public async Task Changes_nothing()
    {
        var g = await Guest();
        var general = (await (await app.Admin().GetAsync($"/api/events/{TestApp.Event}")).Read()).GetProperty("channels").EnumerateArray()
            .First(c => c.GetProperty("name").GetString() == "general").GetProperty("id").GetGuid();
        var writes = new (string Path, object Body)[]
        {
            ("/api/messages", new { id = Guid.NewGuid(), event_id = TestApp.Event, channel_id = general, body = "hi", priority = "normal" }),
            ("/api/incidents", new { id = Guid.NewGuid(), event_id = TestApp.Event, category = "medical", priority = "urgent", description = "x" }),
            ("/api/red-cards", new { id = Guid.NewGuid(), event_id = TestApp.Event, zone_id = (string?)null, reason = "x" }),
            ($"/api/staff/{TestApp.StaffNo(2)}/status", new { status = "busy" }),
        };
        foreach (var (path, body) in writes)
        {
            var r = await g.PostAsJsonAsync(path, body);
            Assert.Equal(HttpStatusCode.Forbidden, r.StatusCode);
            Assert.Equal("read_only", (await r.Read()).GetProperty("code").GetString());
        }
        var messages = await (await app.Admin().GetAsync($"/api/channels/{general}/messages")).Read();
        Assert.DoesNotContain(messages.EnumerateArray(), m => m.GetProperty("body").GetString() == "hi");
    }

    [Fact]
    public async Task Only_tokens_from_this_hub_count()
    {
        // a guest token signed with any other key, e.g. by someone who knows the issuer name
        var forged = new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Issuer = GuestView.Issuer, Audience = "authenticated", Expires = DateTime.UtcNow.AddHours(1),
            Subject = new ClaimsIdentity([new Claim("sub", "guest:x"), new Claim("app_role", "admin")]),
            SigningCredentials = new SigningCredentials(new SymmetricSecurityKey(Encoding.UTF8.GetBytes(TestApp.Secret)), SecurityAlgorithms.HmacSha256),
        });
        var c = on.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", forged);
        Assert.Equal(HttpStatusCode.Unauthorized, (await c.GetAsync($"/api/incidents?event_id={TestApp.Event}")).StatusCode);
        // and a real guest token stops working where guest view is off
        var token = (await (await on.CreateClient().PostAsync("/api/guest/session", null)).Read()).GetProperty("access_token").GetString();
        var off = app.CreateClient();
        off.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        Assert.Equal(HttpStatusCode.Unauthorized, (await off.GetAsync($"/api/incidents?event_id={TestApp.Event}")).StatusCode);
    }
}
