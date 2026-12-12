using Microsoft.EntityFrameworkCore;
using Sentra.Api.Contracts;
using Sentra.Api.Data;
using Sentra.Api.Domain;
using Sentra.Api.Realtime;

namespace Sentra.Api.Services;

/// Incident operations shared by REST, the BLE gateway and the escalation engine. Every change: version+1, audit, realtime.
public class Incidents(SentraDb db, Notifier notify, TimeProvider clock)
{
    private DateTime Now => clock.GetUtcNow().UtcDateTime;
    private readonly List<Staff> _staffChanged = []; // announced only after the save succeeds

    public async Task<(int, object)> Create(IncidentCreate r, Actor by)
    {
        if (string.IsNullOrWhiteSpace(r.Description)) return Http.Fail(400, "invalid", "description is required.");
        if (r.Location.ObservedAt == default) return Http.Fail(400, "invalid", "location.observed_at is required.");
        if (!await db.Events.AnyAsync(e => e.Id == r.EventId)) return Http.Fail(404, "not_found", "Unknown event.");
        if (!await db.Staff.AnyAsync(s => s.Id == r.ReporterId && s.EventId == r.EventId)) return Http.Fail(400, "invalid", "reporter_id is not staff of this event.");
        if (r.Location.ZoneId is { } z && !await db.Zones.AnyAsync(x => x.Id == z && x.EventId == r.EventId)) return Http.Fail(400, "invalid", "Unknown zone_id.");

        // the incident id is the deduplication key (M2-08): a resend returns the stored incident, a different payload conflicts
        var existing = await db.Incidents.FindAsync(r.Id);
        if (existing is not null)
            return existing.EventId == r.EventId && existing.Description == r.Description.Trim() && existing.Category == r.Category && existing.ReporterId == r.ReporterId
                ? (200, existing.Dto())
                : Http.Fail(409, "duplicate_id", "An incident with this id and different content exists.");

        var i = new Incident
        {
            Id = r.Id, EventId = r.EventId, Category = r.Category, Priority = r.Priority, Description = r.Description.Trim(),
            Location = r.Location.Entity(), Status = IncidentStatus.Reported, ReporterId = r.ReporterId, SourceMessageId = r.SourceMessageId,
            CreatedAt = r.CreatedAt.ToUniversalTime(), UpdatedAt = Now, Version = 1,
        };
        db.Incidents.Add(i);
        AuditLog.Add(db, Now, i, "created", by, null);
        await db.SaveChangesAsync();
        await notify.IncidentCreated(i);
        return (200, i.Dto());
    }

    public async Task<(int, object)> Assign(Guid id, AssignmentRequest r, Actor by)
    {
        var i = await db.Incidents.FindAsync(id);
        if (i is null) return Http.Fail(404, "not_found", "Unknown incident.");
        if (i.Version != r.ExpectedVersion) return Conflict(i);
        if (i.Status != IncidentStatus.Assigned && !Lifecycle.CanMove(i.Status, IncidentStatus.Assigned))
            return Http.Fail(409, "invalid_transition", $"Cannot assign an incident that is {AuditLog.Name(i.Status)}.");
        var s = await db.Staff.FindAsync(r.StaffId);
        if (s is null || s.EventId != i.EventId) return Http.Fail(400, "invalid", "staff_id is not staff of this event.");
        if (s.Status != StaffStatus.Available) return Http.Fail(409, "staff_unavailable", $"{s.DisplayName} is {AuditLog.Name(s.Status)}.");
        // medical incidents: role medical_responder and qualification first_aid are mandatory, with no override. Position age never blocks an assignment (it only orders advice).
        // Other categories have no approved assignment policy yet; none is invented here.
        if (i.Category == Category.Medical && DispatchPolicy.Blockers(i, s).Where(b => b.StartsWith("ROLE_MISSING") || b.StartsWith("QUALIFICATION_MISSING")).ToList() is { Count: > 0 } missing)
            return Http.Fail(409, "staff_ineligible", $"{s.DisplayName} cannot be assigned to a medical incident: {string.Join(" ", missing)}");
        // M2-10: never two open incidents on one responder
        if (await db.Incidents.AnyAsync(x => x.AssigneeId == s.Id && x.Id != i.Id && x.Status != IncidentStatus.Resolved && x.Status != IncidentStatus.Cancelled))
            return Http.Fail(409, "staff_busy", $"{s.DisplayName} already holds another open incident.");

        var from = i.Status;
        if (i.AssigneeId is { } prev && prev != s.Id) await Release(prev, by, "reassigned");
        i.AssigneeId = s.Id; i.Status = IncidentStatus.Assigned; Touch(i);
        s.Status = StaffStatus.Busy; s.Version++;
        var overrides = i.SuggestedStaffId is { } sug && sug != s.Id;
        AuditLog.Add(db, Now, i, overrides ? "assigned_override" : "assigned", by, overrides ? $"Supervisor chose {s.DisplayName} over the proposed responder {i.SuggestedStaffId}" : $"Assigned {s.DisplayName}", from);
        AuditLog.Add(db, Now, s, "assigned", by, $"Incident {i.Id}");
        if (!await Save()) return Conflict(i);
        _staffChanged.Add(s);
        await notify.IncidentUpdated(i); await Flush();
        return (200, i.Dto());
    }

    /// Human acceptance by the assigned responder, distinct from the technical delivery ACK.
    public async Task<(int, object)> Acknowledge(Guid id, AcknowledgmentRequest r, Actor by, Guid? callerStaff, bool admin)
    {
        var i = await db.Incidents.FindAsync(id);
        if (i is null) return Http.Fail(404, "not_found", "Unknown incident.");
        if (i.Version != r.ExpectedVersion) return Conflict(i);
        if (i.Status != IncidentStatus.Assigned || i.AssigneeId is null) return Http.Fail(409, "invalid_transition", "Only an assigned incident can be acknowledged.");
        if (!admin && callerStaff != i.AssigneeId) return Http.Fail(403, "forbidden", "Only the assigned responder can accept or decline.");
        if (!r.Accepted && string.IsNullOrWhiteSpace(r.Reason)) return Http.Fail(400, "invalid", "A reason is required to decline.");

        var from = i.Status;
        var onBehalf = admin && callerStaff != i.AssigneeId ? " (recorded by a supervisor on behalf of the responder)" : "";
        if (r.Accepted) { i.Status = IncidentStatus.Acknowledged; Touch(i); AuditLog.Add(db, Now, i, "acknowledged", by, (r.Reason ?? "Accepted") + onBehalf, from); }
        else
        {
            var who = i.AssigneeId.Value;
            i.Status = IncidentStatus.Reviewed; i.AssigneeId = null; Touch(i);
            AuditLog.Add(db, Now, i, "declined", by, r.Reason + onBehalf, from);
            await Release(who, by, "declined");
        }
        if (!await Save()) return Conflict(i);
        await notify.IncidentUpdated(i); await Flush();
        return (200, i.Dto());
    }

    public async Task<(int, object)> SetStatus(Guid id, StatusRequest r, Actor by, Guid? callerStaff, bool admin)
    {
        var i = await db.Incidents.FindAsync(id);
        if (i is null) return Http.Fail(404, "not_found", "Unknown incident.");
        if (i.Version != r.ExpectedVersion) return Conflict(i);
        if (string.IsNullOrWhiteSpace(r.Reason)) return Http.Fail(400, "invalid", "reason is required.");
        if (Lifecycle.ViaDedicatedEndpoint(r.Status)) return Http.Fail(400, "invalid", $"Use /{(r.Status == IncidentStatus.Assigned ? "assign" : "acknowledge")} for this status.");
        if (!Lifecycle.CanMove(i.Status, r.Status)) return Http.Fail(409, "invalid_transition", $"{AuditLog.Name(i.Status)} → {AuditLog.Name(r.Status)} is not allowed.");
        // the responder may start work or ask for help on their own incident; everything else (resolve, cancel, review) is a supervisor decision
        var own = callerStaff is not null && callerStaff == i.AssigneeId;
        if (!admin && !(own && r.Status is IncidentStatus.InProgress or IncidentStatus.Escalated))
            return Http.Fail(403, "forbidden", r.Status == IncidentStatus.Resolved ? "Resolution must be confirmed by an authorised supervisor." : "Not allowed for your role.");

        var from = i.Status;
        if (Lifecycle.ReleasesAssignee(r.Status) && i.AssigneeId is { } who) { i.AssigneeId = null; await Release(who, by, AuditLog.Name(r.Status)); }
        i.Status = r.Status; Touch(i);
        AuditLog.Add(db, Now, i, from == IncidentStatus.Resolved ? "reopened" : "status", by, r.Reason.Trim(), from);
        if (!await Save()) return Conflict(i);
        await notify.IncidentUpdated(i); await Flush();
        return (200, i.Dto());
    }

    /// Escalation engine step (M2-11): unanswered alerts become escalated. Never resolves anything.
    public async Task<int> Escalate()
    {
        var events = await db.Events.ToDictionaryAsync(e => e.Id);
        var open = await db.Incidents.Where(x => x.Status == IncidentStatus.Reported || x.Status == IncidentStatus.Reviewed || x.Status == IncidentStatus.Assigned).ToListAsync();
        var changed = new List<Incident>();
        foreach (var i in open)
        {
            var ev = events[i.EventId];
            var waited = (Now - i.UpdatedAt).TotalSeconds;
            string? why = i.Status == IncidentStatus.Assigned
                ? waited > ev.AckTimeoutSeconds ? $"Responder did not acknowledge within {ev.AckTimeoutSeconds} s" : null
                : i.Priority == Priority.Critical && waited > ev.CriticalEscalationSeconds ? $"Critical incident not handled within {ev.CriticalEscalationSeconds} s"
                : i.Priority == Priority.Urgent && waited > ev.UrgentEscalationSeconds ? $"Urgent incident not handled within {ev.UrgentEscalationSeconds} s"
                : null;
            if (why is null) continue;
            var from = i.Status;
            i.Status = IncidentStatus.Escalated; Touch(i);
            AuditLog.Add(db, Now, i, "escalated", Actor.System, why, from);
            changed.Add(i);
        }
        if (changed.Count == 0) return 0;
        if (!await Save()) return 0; // a human changed one of them meanwhile; next tick re-evaluates
        foreach (var i in changed) await notify.IncidentUpdated(i);
        return changed.Count;
    }

    private async Task Release(Guid staffId, Actor by, string why)
    {
        var s = await db.Staff.FindAsync(staffId);
        if (s is null || s.Status != StaffStatus.Busy) return;
        s.Status = StaffStatus.Available; s.Version++;
        AuditLog.Add(db, Now, s, "released", by, why);
        _staffChanged.Add(s);
    }

    private async Task Flush() { foreach (var s in _staffChanged) await notify.StaffUpdated(s); _staffChanged.Clear(); }

    private void Touch(Incident i) { i.UpdatedAt = Now; i.Version++; }

    private async Task<bool> Save()
    {
        try { await db.SaveChangesAsync(); return true; }
        catch (DbUpdateConcurrencyException) { db.ChangeTracker.Clear(); _staffChanged.Clear(); return false; }
    }

    private static (int, object) Conflict(Incident i) =>
        Http.Fail(409, "version_conflict", $"The incident changed meanwhile (now version {i.Version}). Reload and decide again.");
}
