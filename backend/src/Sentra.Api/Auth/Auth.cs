using System.Security.Claims;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.Tokens;
using Sentra.Api.Data;
using Sentra.Api.Domain;

namespace Sentra.Api.Auth;

/// Supabase access tokens (M2-05). Role comes from the `app_role` claim that the Supabase access-token hook adds
/// (apps/web/supabase/schema.sql); without it the caller is a volunteer.
public static class SupabaseAuth
{
    public const string AdminPolicy = "admin";
    public const string SimulationIssuer = "sentra-simulation";

    public static void AddSupabaseAuth(this WebApplicationBuilder b)
    {
        SimulationGuard.Check(b.Environment, b.Configuration);
        var url = b.Configuration["Supabase:Url"]?.TrimEnd('/');
        var secret = b.Configuration["Supabase:JwtSecret"]; // legacy HS256 projects and tests
        if (string.IsNullOrEmpty(url) && string.IsNullOrEmpty(secret))
            throw new InvalidOperationException("Set Supabase:Url (or Supabase:JwtSecret for legacy projects). See backend/README.md.");
        // Demo only: next to real Supabase logins, accept tokens of the local simulation tools (backend/sim), issuer "sentra-simulation"
        var simSecret = b.Configuration["Sentra:SimulationTokenSecret"];
        SecurityKey? simKey = b.Configuration.GetValue("Sentra:Demo", false) && !string.IsNullOrEmpty(url) && simSecret is { Length: >= 32 }
            ? new SymmetricSecurityKey(Encoding.UTF8.GetBytes(simSecret)) : null;

        b.Services.AddSingleton<GuestView>();
        b.Services.AddSingleton<JwksCache>();
        b.Services.AddHostedService(sp => sp.GetRequiredService<JwksCache>());
        b.Services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme).AddJwtBearer();
        b.Services.AddOptions<JwtBearerOptions>(JwtBearerDefaults.AuthenticationScheme).Configure<JwksCache, GuestView>((o, jwks, guests) =>
        {
            var guestKey = guests.Enabled ? guests.Key : null;
            o.MapInboundClaims = false;
            o.TokenValidationParameters = new TokenValidationParameters
            {
                ValidateIssuer = !string.IsNullOrEmpty(url),
                ValidIssuers = new[] { $"{url}/auth/v1", simKey is null ? null : SimulationIssuer, guestKey is null ? null : GuestView.Issuer }.OfType<string>(),
                ValidAudience = "authenticated",
                ClockSkew = TimeSpan.FromSeconds(60),
                NameClaimType = "sub",
                IssuerSigningKeyResolver = (_, token, kid, _) =>
                    // a guest token is checked only against the guest key, and never accepted when guest view is off
                    token is Microsoft.IdentityModel.JsonWebTokens.JsonWebToken { Issuer: GuestView.Issuer } ? guestKey is null ? [] : [guestKey]
                    : !string.IsNullOrEmpty(secret) ? new SecurityKey[] { new SymmetricSecurityKey(Encoding.UTF8.GetBytes(secret)) }
                    // a simulation token is checked only against the simulation key, a Supabase token only against Supabase's keys
                    : simKey is not null && token is Microsoft.IdentityModel.JsonWebTokens.JsonWebToken { Issuer: SimulationIssuer } ? [simKey]
                    : jwks.Keys(kid),
            };
            // SignalR sends the token in the query string on WebSocket connections
            o.Events = new JwtBearerEvents
            {
                OnMessageReceived = ctx =>
                {
                    var token = ctx.Request.Query["access_token"];
                    if (!string.IsNullOrEmpty(token) && ctx.HttpContext.Request.Path.StartsWithSegments("/hubs")) ctx.Token = token;
                    return Task.CompletedTask;
                },
            };
        });
        b.Services.AddAuthorizationBuilder()
            .SetFallbackPolicy(new Microsoft.AspNetCore.Authorization.AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build())
            .AddPolicy(AdminPolicy, p => p.RequireClaim("app_role", "admin"));
        b.Services.AddScoped<CurrentUser>();
    }
}

/// The local simulation tools (backend/sim), the demo event and the demo supervisor exist only in the Development and Demo environments.
/// Anywhere else the flag and the secret are refused at startup, so a live deployment cannot accept a simulation token,
/// seed demo data or create a demo supervisor by configuration alone.
public static class SimulationGuard
{
    public static bool Allowed(IHostEnvironment env) => env.IsDevelopment() || env.IsEnvironment("Demo");

    public static void Check(IHostEnvironment env, IConfiguration cfg)
    {
        if (Allowed(env)) return;
        if (cfg.GetValue("Sentra:Demo", false) || !string.IsNullOrEmpty(cfg["Sentra:SimulationTokenSecret"]))
            throw new InvalidOperationException(
                $"Sentra:Demo and Sentra:SimulationTokenSecret are accepted only when ASPNETCORE_ENVIRONMENT is Development or Demo (it is {env.EnvironmentName}). Remove both for a live deployment.");
    }
}

/// Supabase signing keys, kept on disk so the hub keeps validating tokens with no internet (offline-first).
public sealed class JwksCache(IConfiguration cfg, IHttpClientFactory http, ILogger<JwksCache> log) : BackgroundService
{
    private readonly string? _url = cfg["Supabase:Url"]?.TrimEnd('/');
    private readonly string _file = cfg["Supabase:JwksCacheFile"] ?? Path.Combine(AppContext.BaseDirectory, "data", "supabase-jwks.json");
    private volatile JsonWebKeySet? _set;

    public IEnumerable<SecurityKey> Keys(string? kid)
    {
        _set ??= Load();
        var keys = _set?.GetSigningKeys() ?? [];
        return kid is null ? keys : keys.Where(k => k.KeyId == kid);
    }

    private JsonWebKeySet? Load() => File.Exists(_file) ? new JsonWebKeySet(File.ReadAllText(_file)) : null;

    protected override async Task ExecuteAsync(CancellationToken stop)
    {
        if (string.IsNullOrEmpty(_url) || !string.IsNullOrEmpty(cfg["Supabase:JwtSecret"])) return;
        while (!stop.IsCancellationRequested)
        {
            try
            {
                var json = await http.CreateClient().GetStringAsync($"{_url}/auth/v1/.well-known/jwks.json", stop);
                _set = new JsonWebKeySet(json);
                Directory.CreateDirectory(Path.GetDirectoryName(_file)!);
                await File.WriteAllTextAsync(_file, json, stop);
            }
            catch (Exception e) when (e is not OperationCanceledException)
            {
                _set ??= Load();
                log.LogWarning("Supabase keys not refreshed ({Reason}); using the cached copy: {Have}", e.Message, _set is not null);
            }
            await Task.Delay(TimeSpan.FromHours(6), stop);
        }
    }
}

/// The caller, their role and their staff record in an event.
public sealed class CurrentUser(IHttpContextAccessor http, SentraDb db, IConfiguration cfg)
{
    /// set by the SignalR hub, where the HTTP context is not reliable
    public ClaimsPrincipal? Principal { get; set; }
    private ClaimsPrincipal P => Principal ?? http.HttpContext!.User;
    public string Id => P.FindFirstValue("sub") ?? throw new InvalidOperationException("No subject.");
    public string? Email => P.FindFirstValue("email");
    public AppRole Role => P.FindFirstValue("app_role") == "admin" ? AppRole.Admin : AppRole.Volunteer;
    /// Platform administration only (create events, import staff). It grants no event data: see IsEventAdmin and CanAccess (model B).
    public bool IsAdmin => Role == AppRole.Admin;
    public bool IsGuest => GuestView.IsGuest(P);

    private static readonly string[] EventAdminRoles = ["supervisor", "commander", "administrator"];

    /// Event administration is a grant for one event: a platform administrator whose staff record in that event is a supervisor, commander or administrator.
    public async Task<bool> IsEventAdmin(Guid eventId) =>
        IsAdmin && await StaffIn(eventId) is { } s && s.Roles.Intersect(EventAdminRoles).Any();

    private const string DemoSupervisor = "Ana Z. · Sup"; // Services/Setup.cs DemoSeed

    /// The name typed when the account was made (Supabase user_metadata), else the start of the email.
    private string AccountName(string email)
    {
        try
        {
            using var meta = JsonDocument.Parse(P.FindFirstValue("user_metadata") ?? "{}");
            if (meta.RootElement.ValueKind == JsonValueKind.Object && meta.RootElement.TryGetProperty("name", out var n)
                && n.ValueKind == JsonValueKind.String && n.GetString()!.Trim() is { Length: > 0 and <= 80 } name) return name;
        }
        catch (JsonException) { }
        return email.Split('@')[0];
    }

    /// Staff record of this account in the event. First use links it by email (accounts are matched case-insensitively).
    public async Task<Staff?> StaffIn(Guid eventId)
    {
        if (IsGuest) return null; // a guest is never staff and never takes a staff record's link
        var id = Id;
        var demo = cfg.GetValue("Sentra:Demo", false);
        // simulation tools (backend/sim) act as the demo supervisor but never take the link a real login needs
        if (P.FindFirstValue("iss") == SupabaseAuth.SimulationIssuer)
            return demo ? (await db.Staff.Where(x => x.EventId == eventId).ToListAsync()).FirstOrDefault(x => x.Roles.Contains("supervisor")) : null;
        var s = await db.Staff.FirstOrDefaultAsync(x => x.EventId == eventId && x.UserId == id);
        if (Email is not { } email) return s;
        if (s is not null)
        {
            // an account linked before its name replaced the placeholder
            if (demo && IsAdmin && s.DisplayName == DemoSupervisor) { s.DisplayName = $"{AccountName(email)} · Sup"; await db.SaveChangesAsync(); }
            return s;
        }
        var lower = email.ToLowerInvariant();
        s = await db.Staff.FirstOrDefaultAsync(x => x.EventId == eventId && x.UserId == null && x.Email == lower);
        // demo only: the demo staff have no emails, so the first admin to sign in becomes the demo supervisor,
        // and every further admin gets a supervisor record of their own (one console each)
        if (s is null && IsAdmin && demo)
        {
            var all = await db.Staff.Where(x => x.EventId == eventId).ToListAsync();
            s = all.FirstOrDefault(x => x.UserId == null && x.Roles.Contains("supervisor"));
            if (s is null && all.FirstOrDefault(x => x.Roles.Contains("supervisor")) is { } template)
            {
                s = new Staff
                {
                    Id = Guid.NewGuid(), EventId = eventId, DisplayName = $"{AccountName(email)} · Sup", Roles = ["supervisor"], Qualifications = ["incident_command"],
                    Status = StaffStatus.Available, Department = template.Department, Email = lower,
                    Location = new Location { ZoneId = template.Location.ZoneId, Latitude = template.Location.Latitude, Longitude = template.Location.Longitude,
                        ObservedAt = DateTime.UtcNow, Source = LocationSource.Manual },
                };
                db.Staff.Add(s);
            }
        }
        if (s is null) return null;
        if (demo && IsAdmin && s.DisplayName == DemoSupervisor) s.DisplayName = $"{AccountName(email)} · Sup";
        s.UserId = id;
        await db.SaveChangesAsync();
        return s;
    }

    /// Only events where the caller is staff (M2-22 isolation), a platform administrator included; a read-only guest watches any event.
    public async Task<bool> CanAccess(Guid eventId) => await db.Events.AnyAsync(e => e.Id == eventId) && (IsGuest || await StaffIn(eventId) is not null);
}
