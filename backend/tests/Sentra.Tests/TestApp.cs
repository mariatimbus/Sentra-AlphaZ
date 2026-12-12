using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Claims;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Services;

namespace Sentra.Tests;

public sealed class ManualClock : TimeProvider
{
    public DateTimeOffset Now { get; set; } = DateTimeOffset.UtcNow;
    public override DateTimeOffset GetUtcNow() => Now;
    public void Advance(TimeSpan t) => Now += t;
}

/// The real API on a fresh SQLite file per test class, with locally signed Supabase-style tokens.
public sealed class TestApp : WebApplicationFactory<Program>
{
    public const string Secret = "test-secret-for-hs256-at-least-32-bytes-long!!";
    public static readonly byte[] GatewayKey = Encoding.UTF8.GetBytes("phone-1-demo-key-32-bytes-------");
    public static readonly Guid Event = DemoSeed.EventId;
    public static Guid StaffNo(int n) => Guid.Parse($"00000000-0000-0000-0000-0000000003{n:00}");
    public readonly ManualClock Clock = new();
    private readonly string _db = Path.Combine(Path.GetTempPath(), $"sentra-test-{Guid.NewGuid():N}.db");

    protected override void ConfigureWebHost(IWebHostBuilder b)
    {
        b.UseSetting("ConnectionStrings:Sentra", $"Data Source={_db}");
        b.UseSetting("Supabase:JwtSecret", Secret);
        b.UseSetting("Supabase:Url", "");
        b.UseSetting("Escalation:Enabled", "false");
        b.UseSetting("Sentra:Demo", "true");
        b.UseSetting("Ai:BaseUrl", "http://127.0.0.1:9"); // nothing listens: AI is "down"
        b.UseSetting("Ai:TimeoutSeconds", "1");
        b.UseSetting("Gateway:Keys:phone1", Convert.ToBase64String(GatewayKey));
        b.UseSetting("Gateway:KeyEvents:phone1", Event.ToString());
        b.UseSetting("Gateway:HubSigningKeyFile", _db + ".hub.pem");
        b.ConfigureServices(s => { s.RemoveAll<TimeProvider>(); s.AddSingleton<TimeProvider>(Clock); });
    }

    public static string Token(string sub, string? email = null, string role = "volunteer") =>
        new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Subject = new ClaimsIdentity([new Claim("sub", sub), new Claim("email", email ?? $"{sub}@example.com"), new Claim("app_role", role)]),
            Audience = "authenticated",
            Expires = DateTime.UtcNow.AddDays(2), // some tests move the clock by hours
            SigningCredentials = new SigningCredentials(new SymmetricSecurityKey(Encoding.UTF8.GetBytes(Secret)), SecurityAlgorithms.HmacSha256),
        });

    public HttpClient As(string sub, string role = "volunteer", string? email = null)
    {
        var c = CreateClient();
        c.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", Token(sub, email, role));
        return c;
    }
    public HttpClient Admin() => As("admin-1", "admin");

    /// Links a Supabase account to a demo staff member by email (what a CSV import does).
    public async Task<HttpClient> Volunteer(int staffNo)
    {
        using var scope = Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
        var s = (await db.Staff.FindAsync(StaffNo(staffNo)))!;
        s.Email = $"staff{staffNo}@example.com";
        await db.SaveChangesAsync();
        return As($"user-{staffNo}", "volunteer", s.Email);
    }

    public async Task With(Func<SentraDb, Task> f)
    {
        using var scope = Services.CreateScope();
        await f(scope.ServiceProvider.GetRequiredService<SentraDb>());
    }
    public async Task<T> With<T>(Func<IServiceProvider, Task<T>> f)
    {
        using var scope = Services.CreateScope();
        return await f(scope.ServiceProvider);
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        foreach (var f in new[] { _db, _db + "-wal", _db + "-shm", _db + ".hub.pem" }) try { File.Delete(f); } catch (IOException) { }
    }
}

public static class J
{
    public static StringContent Body(object o) => new(JsonSerializer.Serialize(o, Json.Options), Encoding.UTF8, "application/json");
    public static async Task<JsonElement> Read(this HttpResponseMessage r) => await r.Content.ReadFromJsonAsync<JsonElement>();
    public static string Iso(DateTimeOffset t) => t.UtcDateTime.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'");
}
