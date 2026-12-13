using Microsoft.AspNetCore.Diagnostics;
using Microsoft.AspNetCore.Http.Json;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Auth;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Endpoints;
using Sentra.Api.Realtime;
using Sentra.Api.Services;

var builder = WebApplication.CreateBuilder(args);
// secrets stay out of git: appsettings.Local.json (ignored) or environment variables such as Supabase__Url
builder.Configuration.AddJsonFile("appsettings.Local.json", optional: true, reloadOnChange: false).AddEnvironmentVariables();

var dbPath = builder.Configuration.GetConnectionString("Sentra") ?? $"Data Source={Path.Combine(AppContext.BaseDirectory, "data", "sentra.db")}";
Directory.CreateDirectory(Path.Combine(AppContext.BaseDirectory, "data"));
builder.Services.AddDbContext<SentraDb>(o => o.UseSqlite(dbPath));
builder.Services.Configure<JsonOptions>(o => Json.Configure(o.SerializerOptions));
builder.Services.AddSignalR().AddJsonProtocol(o => Json.Configure(o.PayloadSerializerOptions));
builder.Services.AddHttpContextAccessor();
builder.Services.Configure<Microsoft.AspNetCore.Routing.RouteHandlerOptions>(o => o.ThrowOnBadRequest = true); // so bad bodies get the Error shape below
builder.Services.AddHttpClient();
builder.Services.AddHttpClient<AiClient>(c =>
{
    var aiUrl = new Uri((builder.Configuration["Ai:BaseUrl"] ?? "http://127.0.0.1:8010").TrimEnd('/') + "/");
    // the AI service is a same-host dependency and is never reached over a network
    if (!aiUrl.IsLoopback) throw new InvalidOperationException("Ai:BaseUrl must be a loopback address (for example http://127.0.0.1:8010).");
    c.BaseAddress = aiUrl;
    c.Timeout = TimeSpan.FromSeconds(builder.Configuration.GetValue("Ai:TimeoutSeconds", 3.0));
    // the AI service's own bearer (SENTRA_AI_TOKEN on its side): server-side only, never a Supabase or gateway credential
    if (builder.Configuration["Ai:Token"] is { Length: > 0 } aiToken) c.DefaultRequestHeaders.Authorization = new System.Net.Http.Headers.AuthenticationHeaderValue("Bearer", aiToken);
});
builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddSingleton<AiHealth>();
builder.Services.AddScoped<Notifier>();
builder.Services.AddScoped<Incidents>();
builder.Services.AddScoped<Idempotency>();
builder.Services.AddScoped<Gateway>();
builder.Services.AddSingleton<HubSigner>();
builder.Services.AddSingleton<OutboxSignal>();
builder.Services.AddScoped<Outbox>();
builder.Services.AddSingleton<AiQueue>();
builder.Services.AddHostedService(sp => sp.GetRequiredService<AiQueue>());
builder.Services.AddHostedService<EscalationEngine>();
builder.AddSupabaseAuth();
var corsOrigins = builder.Configuration.GetSection("Cors:Origins").Get<string[]>() ?? ["http://localhost:5173", "http://localhost:5199"];
var corsPrivate = builder.Configuration.GetValue("Cors:AllowPrivateNetwork", false); // consoles opened from phones/laptops on the event LAN
builder.Services.AddCors(o => o.AddDefaultPolicy(p => p
    .SetIsOriginAllowed(origin => corsOrigins.Contains(origin) || (corsPrivate && Cors.IsPrivateNetwork(origin)))
    .AllowAnyHeader().AllowAnyMethod().AllowCredentials().WithExposedHeaders("X-Sentra-Dispatch-Source", "X-Sentra-Ai-State")));

var app = builder.Build();

// malformed JSON, unknown or missing fields → 400 in the contract's Error shape
app.UseExceptionHandler(e => e.Run(async ctx =>
{
    var ex = ctx.Features.Get<IExceptionHandlerFeature>()?.Error;
    var bad = ex is BadHttpRequestException or System.Text.Json.JsonException;
    ctx.Response.StatusCode = bad ? 400 : 500;
    await ctx.Response.WriteAsJsonAsync(new ErrorDto(bad ? "bad_request" : "server_error", bad ? (ex!.InnerException ?? ex).Message : "Unexpected error. See the hub log."), Json.Options);
}));
app.UseCors();
app.UseAuthentication();
app.Use((ctx, next) => GuestView.ReadOnly(ctx, () => next(ctx)));
app.UseAuthorization();

using (var scope = app.Services.CreateScope())
{
    var db = scope.ServiceProvider.GetRequiredService<SentraDb>();
    await db.Database.MigrateAsync();
    if (app.Configuration.GetValue("Sentra:Demo", false)) await DemoSeed.Run(db, DateTime.UtcNow);
}

Api.Map(app);
app.MapHub<OperationsHub>("/hubs/operations");
app.Run();

public partial class Program { }

static class Cors
{
    /// localhost, *.local (mDNS) and private or CGNAT IPv4 (10/8, 172.16/12, 192.168/16, 100.64/10 as used by Tailscale)
    public static bool IsPrivateNetwork(string origin)
    {
        if (!Uri.TryCreate(origin, UriKind.Absolute, out var u)) return false;
        if (u.IsLoopback || u.Host.EndsWith(".local", StringComparison.OrdinalIgnoreCase)) return true;
        if (!System.Net.IPAddress.TryParse(u.Host, out var ip) || ip.AddressFamily != System.Net.Sockets.AddressFamily.InterNetwork) return false;
        var b = ip.GetAddressBytes();
        return b[0] == 10 || (b[0] == 172 && b[1] is >= 16 and <= 31) || (b[0] == 192 && b[1] == 168) || (b[0] == 100 && b[1] is >= 64 and <= 127);
    }
}
