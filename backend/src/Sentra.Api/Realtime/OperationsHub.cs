using Microsoft.AspNetCore.SignalR;
using Microsoft.EntityFrameworkCore;
using Sentra.Api.Auth;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Services;

namespace Sentra.Api.Realtime;

/// /hubs/operations?event_id=… (shared/protocols/signalr-events.md). Read-only: every write goes through REST and its checks.
public class OperationsHub(CurrentUser me, SentraDb db) : Hub
{
    public override async Task OnConnectedAsync()
    {
        me.Principal = Context.User;
        var q = Context.GetHttpContext()?.Request.Query["event_id"].ToString();
        if (!Guid.TryParse(q, out var eventId) || !await me.CanAccess(eventId)) { Context.Abort(); return; }
        await Groups.AddToGroupAsync(Context.ConnectionId, Notifier.EventGroup(eventId));
        await Groups.AddToGroupAsync(Context.ConnectionId, Notifier.UserGroup(me.Id));
        var staff = await me.StaffIn(eventId);
        var eventAdmin = await me.IsEventAdmin(eventId);
        foreach (var c in await db.Channels.Where(c => c.EventId == eventId).ToListAsync())
            if (Access.CanRead(c, staff, eventAdmin, me.IsGuest)) await Groups.AddToGroupAsync(Context.ConnectionId, Notifier.ChannelGroup(c.Id));
        await base.OnConnectedAsync();
    }
}

public class Notifier(IHubContext<OperationsHub> hub, SentraDb db, Outbox outbox)
{
    public static string EventGroup(Guid id) => $"event:{id}";
    public static string ChannelGroup(Guid id) => $"channel:{id}";
    public static string UserGroup(string id) => $"user:{id}";

    public Task IncidentCreated(Incident i) => hub.Clients.Group(EventGroup(i.EventId)).SendAsync("IncidentCreated", i.Dto());
    public async Task IncidentUpdated(Incident i)
    {
        await hub.Clients.Group(EventGroup(i.EventId)).SendAsync("IncidentUpdated", i.Dto());
        await outbox.Incident(i);
    }
    public Task StaffUpdated(Staff s) => hub.Clients.Group(EventGroup(s.EventId)).SendAsync("StaffUpdated", s.Dto());
    /// Only the people who may read the original message receive its analysis (it carries category, location text and rationale derived from the message).
    public async Task AiAnalysisSuggested(Message m, object analysis)
    {
        if (m.ChannelId is { } c) { await hub.Clients.Group(ChannelGroup(c)).SendAsync("AiAnalysisSuggested", analysis); return; }
        var users = await db.Staff.Where(s => (s.Id == m.RecipientId || s.Id == m.SenderId) && s.UserId != null).Select(s => s.UserId!).ToListAsync();
        if (users.Count > 0) await hub.Clients.Groups(users.Select(UserGroup).ToList()).SendAsync("AiAnalysisSuggested", analysis);
    }

    public async Task MessageReceived(Message m)
    {
        await outbox.Message(m); // once per message; later state changes (relayed, delivered) only go to the consoles
        if (m.ChannelId is { } c) { await hub.Clients.Group(ChannelGroup(c)).SendAsync("MessageReceived", m.Dto()); return; }
        var users = await db.Staff.Where(s => (s.Id == m.RecipientId || s.Id == m.SenderId) && s.UserId != null).Select(s => s.UserId!).ToListAsync();
        await hub.Clients.Groups(users.Select(UserGroup).ToList()).SendAsync("MessageReceived", m.Dto());
    }
}

public static class Access
{
    /// M2-07: general channels for everyone in the event, department channels for that department, admin-only channels for admins.
    /// A guest (read-only view) sees every channel that is not admin-only.
    public static bool CanRead(Channel c, Staff? me, bool admin, bool guest = false) =>
        admin || (!c.AdminOnly && (guest || (me is not null && (c.Department is null || c.Department == me.Department))));
}
