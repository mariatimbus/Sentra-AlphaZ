using System.Text.Json;
using Microsoft.AspNetCore.SignalR;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Auth;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;

namespace Sentra.Api.Services;

public record RedCardRaise(Guid Id, Guid EventId, Guid ZoneId, string? Reason);
public record RedCardStandDown(string Reason);
public record RedCardReceiptDto(Guid StaffId, DateTime At);
public record RedCardVoteDto(Guid StaffId, string Role, DateTime At);
public record RedCardDto(Guid Id, Guid EventId, Guid ZoneId, string? Reason, Guid RaisedBy, DateTime RaisedAt, RedCardStatus Status, DateTime? DecidedAt,
    string? StandDownReason, List<string> RecipientIds, List<RedCardReceiptDto> Receipts, List<RedCardVoteDto> Votes);

/// Digital red card. Every write takes the actor from their own account and the time from the hub.
public static class RedCards
{
    public const int Quorum = 3;
    public static readonly string[] VotingRoles = ["commander", "safety_officer", "stage_manager", "security_chief"];
    private static readonly string[] AlertedRoles = [.. VotingRoles, "sound_engineer", "lighting_operator", "screen_operator"];

    public static async Task<RedCardDto> Dto(SentraDb db, RedCard c)
    {
        var actions = await db.RedCardActions.Where(a => a.CardId == c.Id).OrderBy(a => a.At).ThenBy(a => a.Id).ToListAsync();
        return new(c.Id, c.EventId, c.ZoneId, c.Reason, c.RaisedBy, c.RaisedAt, c.Status, c.DecidedAt, c.StandDownReason, c.RecipientIds,
            actions.Where(a => a.Kind == "receipt").Select(a => new RedCardReceiptDto(a.StaffId, a.At)).ToList(),
            actions.Where(a => a.Kind == "vote").Select(a => new RedCardVoteDto(a.StaffId, a.Role!, a.At)).ToList());
    }

    public static void Map(RouteGroupBuilder api)
    {
        api.MapGet("/red-cards", async (Guid event_id, SentraDb db, CurrentUser me) =>
        {
            if (!await me.CanAccess(event_id)) return Http.Error(403, "forbidden", "No access to this event.");
            var cards = await db.RedCards.Where(c => c.EventId == event_id).OrderByDescending(c => c.RaisedAt).Take(20).ToListAsync();
            var list = new List<RedCardDto>();
            foreach (var c in cards) list.Add(await Dto(db, c));
            return Results.Json(list, Json.Options);
        });

        api.MapPost("/red-cards", async (RedCardRaise r, SentraDb db, CurrentUser me, TimeProvider clock, IHubContext<OperationsHub> hub) =>
        {
            if (await me.StaffIn(r.EventId) is not { } by || VotingRoles.FirstOrDefault(by.Roles.Contains) is not { } role)
                return Http.Error(403, "forbidden", "Only the commander, safety officer, stage manager or security chief can raise a red card.");
            if (!await db.Zones.AnyAsync(z => z.Id == r.ZoneId && z.EventId == r.EventId)) return Http.Error(400, "invalid", "Unknown zone_id.");
            if (r.Reason?.Length > 300) return Http.Error(400, "invalid", "reason is at most 300 characters.");
            // a resend, or somebody else already raised one for this stage: there is one open card per stage
            if (await db.RedCards.FirstOrDefaultAsync(c => c.Id == r.Id || (c.EventId == r.EventId && c.ZoneId == r.ZoneId && c.Status == RedCardStatus.Raised)) is { } open)
                return open.EventId == r.EventId ? Results.Json(await Dto(db, open), Json.Options) : Http.Error(409, "duplicate_id", "A card with this id exists.");
            var staff = await db.Staff.Where(s => s.EventId == r.EventId && s.Status != StaffStatus.OffDuty).ToListAsync();
            var now = clock.GetUtcNow().UtcDateTime;
            var card = new RedCard
            {
                Id = r.Id, EventId = r.EventId, ZoneId = r.ZoneId, Reason = r.Reason?.Trim(), RaisedBy = by.Id, RaisedAt = now, Status = RedCardStatus.Raised,
                RecipientIds = staff.Where(s => s.Id != by.Id && (s.Roles.Any(AlertedRoles.Contains) || (s.Roles.Contains("security_responder") && s.Location.ZoneId == r.ZoneId)))
                    .Select(s => s.Id.ToString()).ToList(),
            };
            db.RedCards.Add(card);
            db.RedCardActions.Add(new RedCardAction { CardId = card.Id, StaffId = by.Id, Kind = "vote", Role = role, At = now });
            return await Save(db, hub, card, "raised", me.Id, card.Reason, now);
        });

        api.MapPost("/red-cards/{id:guid}/receipt", async (Guid id, SentraDb db, CurrentUser me, TimeProvider clock, IHubContext<OperationsHub> hub) =>
        {
            if (await db.RedCards.FindAsync(id) is not { } card) return Http.Error(404, "not_found", "Unknown red card.");
            if (await me.StaffIn(card.EventId) is not { } s || !card.RecipientIds.Contains(s.Id.ToString())) return Http.Error(403, "forbidden", "This red card was not sent to you.");
            if (await db.RedCardActions.AnyAsync(a => a.CardId == id && a.StaffId == s.Id && a.Kind == "receipt")) return Results.Json(await Dto(db, card), Json.Options);
            var now = clock.GetUtcNow().UtcDateTime;
            db.RedCardActions.Add(new RedCardAction { CardId = id, StaffId = s.Id, Kind = "receipt", At = now });
            return await Save(db, hub, card, "received", me.Id, s.DisplayName, now);
        });

        api.MapPost("/red-cards/{id:guid}/vote", async (Guid id, SentraDb db, CurrentUser me, TimeProvider clock, IHubContext<OperationsHub> hub) =>
        {
            for (var attempt = 0; ; attempt++)
            {
                if (await db.RedCards.FindAsync(id) is not { } card) return Http.Error(404, "not_found", "Unknown red card.");
                if (await me.StaffIn(card.EventId) is not { } s || !s.Roles.Any(VotingRoles.Contains))
                    return Http.Error(403, "forbidden", "Your role does not vote on a stop.");
                var votes = await db.RedCardActions.Where(a => a.CardId == id && a.Kind == "vote").ToListAsync();
                if (votes.Any(v => v.StaffId == s.Id)) return Results.Json(await Dto(db, card), Json.Options);
                if (card.Status != RedCardStatus.Raised) return Http.Error(409, "closed", "This red card is already decided.");
                if (s.Roles.FirstOrDefault(x => VotingRoles.Contains(x) && votes.All(v => v.Role != x)) is not { } role)
                    return Http.Error(409, "role_already_counted", "Somebody in your role has already voted.");
                var now = clock.GetUtcNow().UtcDateTime;
                db.RedCardActions.Add(new RedCardAction { CardId = id, StaffId = s.Id, Kind = "vote", Role = role, At = now });
                card.Version++;
                var stopped = votes.Count + 1 >= Quorum;
                if (stopped) { card.Status = RedCardStatus.Stopped; card.DecidedAt = now; }
                try { return await Save(db, hub, card, stopped ? "stopped" : "vote", me.Id, $"{s.DisplayName} as {role}", now); }
                catch (DbUpdateException) when (attempt < 3) { db.ChangeTracker.Clear(); } // somebody else voted in between: count again
            }
        });

        api.MapPost("/red-cards/{id:guid}/stand-down", async (Guid id, RedCardStandDown r, SentraDb db, CurrentUser me, TimeProvider clock, IHubContext<OperationsHub> hub) =>
        {
            if (await db.RedCards.FindAsync(id) is not { } card) return Http.Error(404, "not_found", "Unknown red card.");
            if (await me.StaffIn(card.EventId) is not { } s || (s.Id != card.RaisedBy && !s.Roles.Contains("commander")))
                return Http.Error(403, "forbidden", "Only the person who raised it or the commander can stand it down.");
            if (string.IsNullOrWhiteSpace(r.Reason) || r.Reason.Length > 300) return Http.Error(400, "invalid", "A reason of at most 300 characters is required.");
            if (card.Status != RedCardStatus.Raised) return Http.Error(409, "closed", "This red card is already decided.");
            var now = clock.GetUtcNow().UtcDateTime;
            card.Status = RedCardStatus.StoodDown; card.DecidedAt = now; card.StandDownReason = r.Reason.Trim(); card.Version++;
            return await Save(db, hub, card, "stood_down", me.Id, card.StandDownReason, now);
        });
    }

    private static async Task<IResult> Save(SentraDb db, IHubContext<OperationsHub> hub, RedCard card, string action, string userId, string? detail, DateTime at)
    {
        var entry = new AuditEntry
        {
            EventId = card.EventId, EntityType = "red_card", EntityId = card.Id, Action = action, ToStatus = AuditLog.Name(card.Status),
            ActorKind = "human", ActorId = userId, Reason = detail, At = at,
        };
        db.Audit.Add(entry);
        await db.SaveChangesAsync();
        var dto = await Dto(db, card);
        entry.Snapshot = JsonSerializer.Serialize(dto, Json.Options);
        await db.SaveChangesAsync();
        await hub.Clients.Group(Notifier.EventGroup(card.EventId)).SendAsync("RedCardUpdated", dto);
        return Results.Json(dto, Json.Options);
    }
}
