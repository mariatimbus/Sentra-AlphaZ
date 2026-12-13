using System.Security.Claims;
using System.Security.Cryptography;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace Sentra.Api.Auth;

/// Guest view (Sentra:GuestView): anyone may watch the live event without an account, and change nothing.
/// The hub hands out short tokens signed with a key that lives only in memory (a restart ends every guest session);
/// a guest token reads every event, the channels that are not admin-only and no direct messages, and the
/// middleware below refuses it any request that is not a read.
public sealed class GuestView(IConfiguration cfg, TimeProvider clock)
{
    public const string Issuer = "sentra-guest";
    public static readonly TimeSpan Lifetime = TimeSpan.FromHours(4);

    public bool Enabled { get; } = cfg.GetValue("Sentra:GuestView", false);
    public SymmetricSecurityKey Key { get; } = new(RandomNumberGenerator.GetBytes(32));

    public (string Token, DateTime ExpiresAt) Issue()
    {
        var now = clock.GetUtcNow().UtcDateTime;
        var expires = now + Lifetime;
        var token = new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Issuer = Issuer, Audience = "authenticated", IssuedAt = now, NotBefore = now, Expires = expires,
            Subject = new ClaimsIdentity([new Claim("sub", $"guest:{Guid.NewGuid()}"), new Claim("app_role", "viewer")]),
            SigningCredentials = new SigningCredentials(Key, SecurityAlgorithms.HmacSha256),
        });
        return (token, expires);
    }

    public static bool IsGuest(ClaimsPrincipal p) => p.FindFirstValue("iss") == Issuer;

    /// A guest only reads: GET/HEAD, and the realtime hub, which has no methods a client can call.
    public static async Task ReadOnly(HttpContext ctx, Func<Task> next)
    {
        var r = ctx.Request;
        if (IsGuest(ctx.User) && !HttpMethods.IsGet(r.Method) && !HttpMethods.IsHead(r.Method) && !HttpMethods.IsOptions(r.Method)
            && !r.Path.StartsWithSegments("/hubs/operations"))
        {
            ctx.Response.StatusCode = 403;
            await ctx.Response.WriteAsJsonAsync(new Contracts.ErrorDto("read_only", "Guest view is read-only. Sign in to make changes."), Contracts.Json.Options);
            return;
        }
        await next();
    }
}
