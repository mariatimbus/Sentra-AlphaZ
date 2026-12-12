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

    [Fact]
    public async Task Outside_demo_simulation_tokens_are_refused()
    {
        using var app = new App(demo: false);
        Assert.Equal(HttpStatusCode.OK, await Call(app, Token($"{Url}/auth/v1", SupabaseKey)));
        Assert.Equal(HttpStatusCode.Unauthorized, await Call(app, Token(SupabaseAuth.SimulationIssuer, SimKey)));
    }
}
