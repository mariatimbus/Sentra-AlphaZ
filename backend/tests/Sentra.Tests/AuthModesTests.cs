using System.Net;
using System.Net.Http.Headers;
using System.Security.Claims;
using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Sentra.Api.Auth;

namespace Sentra.Tests;

/// Supabase (ES256 via JWKS) next to the local simulation tokens, which are accepted only in Demo mode.
public class AuthModesTests
{
    private const string Url = "https://unit-test.invalid";
    private const string SimSecret = "simulation-secret-for-tests-0123456789abcdef";
    private static readonly ECDsa Supabase = ECDsa.Create(ECCurve.NamedCurves.nistP256);

    private sealed class App(bool demo) : WebApplicationFactory<Program>
    {
        private readonly string _dir = Path.Combine(Path.GetTempPath(), $"sentra-auth-{Guid.NewGuid():N}");

        protected override void ConfigureWebHost(IWebHostBuilder b)
        {
            Directory.CreateDirectory(_dir);
            var p = Supabase.ExportParameters(false);
            static string B(byte[] x) => Base64UrlEncoder.Encode(x);
            File.WriteAllText(Path.Combine(_dir, "jwks.json"),
                $$"""{"keys":[{"kty":"EC","crv":"P-256","alg":"ES256","use":"sig","kid":"k1","x":"{{B(p.Q.X!)}}","y":"{{B(p.Q.Y!)}}"}]}""");
            b.UseSetting("ConnectionStrings:Sentra", $"Data Source={Path.Combine(_dir, "t.db")}");
            b.UseSetting("Supabase:Url", Url);
            b.UseSetting("Supabase:JwtSecret", "");
            b.UseSetting("Supabase:JwksCacheFile", Path.Combine(_dir, "jwks.json"));
            b.UseSetting("Sentra:Demo", demo ? "true" : "false");
            b.UseSetting("Sentra:SimulationTokenSecret", SimSecret);
            b.UseSetting("Escalation:Enabled", "false");
            b.UseSetting("Gateway:HubSigningKeyFile", Path.Combine(_dir, "hub.pem"));
        }

        protected override void Dispose(bool disposing)
        {
            base.Dispose(disposing);
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            try { Directory.Delete(_dir, true); } catch (IOException) { }
        }
    }

    private static string Token(string issuer, SigningCredentials creds) => new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
    {
        Issuer = issuer, Audience = "authenticated", Expires = DateTime.UtcNow.AddHours(1), SigningCredentials = creds,
        Subject = new ClaimsIdentity([new Claim("sub", "u1"), new Claim("app_role", "admin")]),
    });
    private static SigningCredentials SupabaseKey => new(new ECDsaSecurityKey(Supabase) { KeyId = "k1" }, SecurityAlgorithms.EcdsaSha256);
    private static SigningCredentials SimKey => new(new SymmetricSecurityKey(Encoding.UTF8.GetBytes(SimSecret)), SecurityAlgorithms.HmacSha256);

    private static async Task<HttpStatusCode> Call(App app, string token)
    {
        var c = app.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return (await c.GetAsync("/api/events")).StatusCode;
    }

    [Fact]
    public async Task Demo_accepts_supabase_and_simulation_tokens_each_only_with_its_own_key()
    {
        using var app = new App(demo: true);
        Assert.Equal(HttpStatusCode.OK, await Call(app, Token($"{Url}/auth/v1", SupabaseKey)));
        Assert.Equal(HttpStatusCode.OK, await Call(app, Token(SupabaseAuth.SimulationIssuer, SimKey)));
        Assert.Equal(HttpStatusCode.Unauthorized, await Call(app, Token($"{Url}/auth/v1", SimKey)));      // simulation key cannot pose as Supabase
        Assert.Equal(HttpStatusCode.Unauthorized, await Call(app, Token("https://someone-else/auth/v1", SupabaseKey)));
    }

    private static Task<HttpResponseMessage> Post(App app, string token, string body)
    {
        var c = app.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return c.PostAsync("/api/messages", J.Body(new { id = Guid.NewGuid(), event_id = Sentra.Api.Services.DemoSeed.EventId,
            channel_id = Guid.Parse("00000000-0000-0000-0000-000000000401"), recipient_id = (Guid?)null, body, priority = "normal" }));
    }

    private static string Admin(string sub, string email, SigningCredentials creds, string iss) => new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
    {
        Issuer = iss, Audience = "authenticated", Expires = DateTime.UtcNow.AddHours(1), SigningCredentials = creds,
        Subject = new ClaimsIdentity([new Claim("sub", sub), new Claim("email", email), new Claim("app_role", "admin")]),
    });

    private static Task<HttpResponseMessage> Get(App app, string token, string path)
    {
        var c = app.CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return c.GetAsync(path);
    }

    [Fact]
    public async Task In_demo_every_admin_can_write_and_the_simulation_tools_never_take_the_supervisor()
    {
        using var app = new App(demo: true);
        var sim = Admin("sim-admin", "sim@sentra.local", SimKey, SupabaseAuth.SimulationIssuer);
        Assert.Equal(HttpStatusCode.OK, (await Post(app, sim, "from the monitor")).StatusCode);   // acts as the demo supervisor
        var first = Admin("user-a", "a@example.com", SupabaseKey, $"{Url}/auth/v1");
        var second = Admin("user-b", "b@example.com", SupabaseKey, $"{Url}/auth/v1");
        var r1 = await (await Post(app, first, "hello from A")).Read();
        var r2 = await (await Post(app, second, "hello from B")).Read();
        Assert.Equal(Guid.Parse("00000000-0000-0000-0000-000000000315"), r1.GetProperty("sender_id").GetGuid()); // Ana Z. was still free
        Assert.NotEqual(r1.GetProperty("sender_id").GetGuid(), r2.GetProperty("sender_id").GetGuid());         // B got a supervisor of their own
        // messages carry the account's name, not the demo placeholder
        var staff = await (await Get(app, first, $"/api/staff?event_id={TestApp.Event}")).Read();
        var names = staff.EnumerateArray().Select(x => x.GetProperty("display_name").GetString()).ToList();
        Assert.Contains("a · Sup", names);
        Assert.Contains("b · Sup", names);
        Assert.DoesNotContain("Ana Z. · Sup", names);
    }

    [Fact]
    public async Task Outside_demo_simulation_tokens_are_refused()
    {
        using var app = new App(demo: false);
        Assert.Equal(HttpStatusCode.OK, await Call(app, Token($"{Url}/auth/v1", SupabaseKey)));
        Assert.Equal(HttpStatusCode.Unauthorized, await Call(app, Token(SupabaseAuth.SimulationIssuer, SimKey)));
    }
}
