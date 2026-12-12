using static Sentra.Api.Domain.IncidentStatus;

namespace Sentra.Api.Domain;

/// Incident state machine (M2-09). Proposal for integration-decisions.md; the schema enum alone enforces nothing.
public static class Lifecycle
{
    public static readonly IReadOnlyDictionary<IncidentStatus, IncidentStatus[]> Next = new Dictionary<IncidentStatus, IncidentStatus[]>
    {
        [Reported] = [Reviewed, Assigned, Escalated, Cancelled],
        [Reviewed] = [Assigned, Escalated, Cancelled],
        [Assigned] = [Acknowledged, Reviewed, Escalated, Cancelled],
        [Acknowledged] = [InProgress, Reviewed, Escalated, Cancelled],
        [InProgress] = [Resolved, Escalated, Reviewed],
        [Escalated] = [Reviewed, Assigned, InProgress, Resolved, Cancelled],
        [Resolved] = [Reviewed], // reopen, audited
        [Cancelled] = [],
    };

    public static bool CanMove(IncidentStatus from, IncidentStatus to) => Next[from].Contains(to);

    public static bool IsOpen(IncidentStatus s) => s is not (Resolved or Cancelled);

    /// assigned / acknowledged only through /assign and /acknowledge, which check the people involved
    public static bool ViaDedicatedEndpoint(IncidentStatus s) => s is Assigned or Acknowledged;

    /// Statuses where the assignee no longer holds the incident.
    public static bool ReleasesAssignee(IncidentStatus to) => to is Reviewed or Resolved or Cancelled;
}
