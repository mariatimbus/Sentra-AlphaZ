using System.Net;
using System.Net.Http.Headers;
using System.Security.Claims;
using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Sentra.Api.Auth;
using Sentra.Api.Data;
using Sentra.Api.Domain;

namespace Sentra.Tests;

/// Simulation credentials, demo seeding and the demo supervisor exist only in the Development and Demo environments;
/// a live (Production) deployment refuses the configuration at startup and never accepts a simulation token.
public class SimulationIsolationTests
{
    private const string SimSecret = "simulation-secret-for-tests-0123456789abcdef";
    private const string Url = "https://unit-test.invalid";
    private static readonly ECDsa Supabase = ECDsa.Create(ECCurve.NamedCurves.nistP256);

    private sealed class App(string environment, bool demo, bool simSecret) : WebApplicationFactory<Program>
    {
        private readonly string _dir = Path.Combine(Path.GetTempPath(), $"sentra-iso-{Guid.NewGuid():N}");

        protected override void ConfigureWebHost(IWebHostBuilder b)
        {
            Directory.CreateDirectory(_dir);
            b.UseEnvironment(environment);
            b.UseSetting("ConnectionStrings:Sentra", $"Data Source={Path.Combine(_dir, "t.db")}");
            var p = Supabase.ExportParameters(false);
            File.WriteAllText(Path.Combine(_dir, "jwks.json"),
                $$"""{"keys":[{"kty":"EC","crv":"P-256","alg":"ES256","use":"sig","kid":"k1","x":"{{Base64UrlEncoder.Encode(p.Q.X!)}}","y":"{{Base64UrlEncoder.Encode(p.Q.Y!)}}"}]}""");
            b.UseSetting("Supabase:Url", Url);
            b.UseSetting("Supabase:JwtSecret", "");
            b.UseSetting("Supabase:JwksCacheFile", Path.Combine(_dir, "jwks.json"));
            b.UseSetting("Sentra:Demo", demo ? "true" : "false");
            if (simSecret) b.UseSetting("Sentra:SimulationTokenSecret", SimSecret);
            b.UseSetting("Escalation:Enabled", "false");
            b.UseSetting("Gateway:HubSigningKeyFile", Path.Combine(_dir, "hub.pem"));
            b.UseSetting("Ai:BaseUrl", "http://127.0.0.1:9");
        }

        protected override void Dispose(bool disposing)
        {
            base.Dispose(disposing);
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            try { Directory.Delete(_dir, true); } catch (IOException) { }
        }
    }

    private static SigningCredentials SupabaseKey => new(new ECDsaSecurityKey(Supabase) { KeyId = "k1" }, SecurityAlgorithms.EcdsaSha256);
    private static SigningCredentials HmacKey(string secret) => new(new SymmetricSecurityKey(Encoding.UTF8.GetBytes(secret)), SecurityAlgorithms.HmacSha256);

    private static string Token(string issuer, SigningCredentials creds, string role = "admin", string? email = null) => new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
    {
        Issuer = issuer, Audience = "authenticated", Expires = DateTime.UtcNow.AddHours(1), SigningCredentials = creds,
        Subject = new ClaimsIdentity([new Claim("sub", "u1"), new Claim("app_role", role), .. email is null ? Array.Empty<Claim>() : [new Claim("email", email)]]),
    });

    private static HttpClient Client(App app, string token)
    {
        var c = app.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return c;
    }

    private static string AllMessages(Exception e) => string.Join(" | ", Chain(e).Select(x => x.Message));
    private static IEnumerable<Exception> Chain(Exception? e) { for (; e is not null; e = e.InnerException) yield return e; }

    [Theory]
    [InlineData("Production", true, false)]   // demo flag alone
    [InlineData("Production", false, true)]   // simulation secret alone
    [InlineData("Production", true, true)]    // the full demo configuration
    [InlineData("Staging", true, true)]       // anything that is not Development or Demo is a live environment
    public void A_live_environment_refuses_the_simulation_configuration_at_startup(string environment, bool demo, bool secret)
    {
        using var app = new App(environment, demo, secret);
        var ex = Assert.ThrowsAny<Exception>(() => app.CreateClient());
        var text = AllMessages(ex);
        Assert.Contains("Sentra:Demo", text);
        Assert.DoesNotContain(SimSecret, text);   // the refusal never repeats the secret
    }

    [Theory]
    [InlineData("Development")]
    [InlineData("Demo")]
    public async Task Development_and_Demo_keep_accepting_simulation_tokens_and_demo_data(string environment)
    {
        using var app = new App(environment, demo: true, simSecret: true);
        Assert.Equal(HttpStatusCode.OK, (await Client(app, Token(SupabaseAuth.SimulationIssuer, HmacKey(SimSecret))).GetAsync("/api/events")).StatusCode);
        using var scope = app.Services.CreateScope();
        Assert.True(await scope.ServiceProvider.GetRequiredService<SentraDb>().Events.AnyAsync(), "demo data is seeded");
    }

    [Fact]
    public async Task A_clean_live_configuration_starts_and_rejects_simulation_tokens()
    {
        using var app = new App("Production", demo: false, simSecret: false);
        // the simulation issuer is not trusted, whatever key signed the token
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(app, Token(SupabaseAuth.SimulationIssuer, HmacKey(SimSecret))).GetAsync("/api/events")).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(app, Token(SupabaseAuth.SimulationIssuer, SupabaseKey)).GetAsync("/api/events")).StatusCode);
        using var scope = app.Services.CreateScope();
        Assert.False(await scope.ServiceProvider.GetRequiredService<SentraDb>().Events.AnyAsync(), "no demo event is seeded in a live deployment");
    }

    [Fact]
    public async Task A_live_admin_never_becomes_a_demo_supervisor()
    {
        using var app = new App("Production", demo: false, simSecret: false);
        var ev = Guid.NewGuid();
        var channel = Guid.NewGuid();
        using (var scope = app.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
            db.Events.Add(new Event { Id = ev, Name = "Fictional live event", CreatedAt = DateTime.UtcNow });
            db.Channels.Add(new Channel { Id = channel, EventId = ev, Name = "general" });
            db.Staff.Add(new Staff { Id = Guid.NewGuid(), EventId = ev, DisplayName = "Fictional supervisor", Roles = ["supervisor"], Status = StaffStatus.Available, Location = new Location { ObservedAt = DateTime.UtcNow } });
            await db.SaveChangesAsync();
        }
        // an admin with no staff record is not linked to anyone and cannot post as someone else
        var res = await Client(app, Token($"{Url}/auth/v1", SupabaseKey, "admin", "someone@example.com"))
            .PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = ev, channel_id = channel, recipient_id = (Guid?)null, body = "Fictional", priority = "normal" }));
        Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        using var after = app.Services.CreateScope();
        var staff = await after.ServiceProvider.GetRequiredService<SentraDb>().Staff.Where(s => s.EventId == ev).ToListAsync();
        Assert.Single(staff);
        Assert.Null(staff[0].UserId);
    }
}
