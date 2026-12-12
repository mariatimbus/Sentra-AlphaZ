# Edge backend handoff: dispatch advice authorization and analysis visibility

Status: handoff requirements for the edge backend (M2) owner. Nothing here changes backend source. Evidence is the backend source at the integration baseline
and on `main` (both read-only); where the two differ it is stated.

## 1. Dispatch advice: who may obtain it

### Evidence

`POST /api/incidents/{id}/dispatch-suggestion` (`Endpoints/Api.cs`, same lines at the baseline and on `main`):

* It is protected by `RequireAuthorization(SupabaseAuth.AdminPolicy)`; the policy requires the claim `app_role = admin`.
* It loads the incident by identifier (`404 not_found` if absent), loads **all staff of the incident's event**, calls the AI client, and stores the first candidate as the suggestion
  used later to audit overrides.
* It does **not** call `CurrentUser.CanAccess(incident.EventId)`, whereas the neighbouring incident routes (`acknowledge`, `status`, `timeline`, `replay`) do.

`CurrentUser.CanAccess(eventId)` is `event exists && (IsAdmin || the caller is staff of that event)`. Consequence, which corrects an earlier reading of this route:

* Adding that call **would not change the outcome for any administrator**: an administrator already passes it for every existing event. The missing call therefore does not by itself
  open a path that a stricter check would close.
* The authorization boundary is the `admin` claim. Who holds it, and whether it is global or scoped to events, is a property of the existing authorization model, not of this route.
  The `assign` route has the same shape (administrator policy, no event check).
* Non-administrators are already refused by the policy. Unauthenticated callers are refused by the authentication layer.

### Approved authorization policy: model B

M2 must authorize both the operation and the specific event. A platform administrator can perform explicitly
approved platform-level administration. That role alone grants no event records, SignalR subscription, message
or analysis visibility, dispatch suggestion, assignment, or event mutation. Resolve the incident and authorize the
target event before loading the roster, calling M3, saving a suggestion, or changing the incident. Apply the same
boundary to event listing and direct lookups, backfill, and reconnect. Event administration is an M2 authorization
decision. A role claim, UUID supplied by the caller, or access to a different event is insufficient.

The pinned source still has the global admin bypass and admin-only assignment/suggestion routes described above.
The decision is made. Implementation and consumer acceptance remain open (R6). Confirm the exact event-grant
representation and audit policy in M2. Preserve platform administration in explicitly scoped endpoints.

### Acceptance tests required

| ID | Principal | Request | Expected target behaviour |
|---|---|---|---|
| S-01 | No credentials | Dispatch suggestion or assignment for an existing incident | 401 and no work or mutation |
| S-02 | Authenticated event staff without administrative permission | Same | 403 and no work or mutation |
| S-03 | Platform admin without a grant for the target event | Read incident, subscribe to event, request advice or assign | Access denied, with no advice call, data disclosure or state change |
| S-04 | Event administrator of event A | Request advice for an incident in event B, including a conflicting caller-supplied event | Denied by incident ownership, with no roster load or AI call |
| S-05 | Authorized administrator of the incident's event | Request advice for an eligible medical incident | 200 with source `ai` or `fallback_rules`; no assignment |
| S-06 | Authorized event administrator | Request advice for an unknown incident | 404; foreign-event and unknown identifiers follow M2's non-disclosure policy |
| S-07 | Authorized event administrator | Assign a qualified, freshly available, unassigned medical responder whose position is stale | Succeeds if all other rules hold; a stale position affects ranking |
| S-08 | Authorized event administrator | Assign a responder without `first_aid`, without the medical role, from another event, unavailable/stale in availability, assigned elsewhere, or previously declined for this incident | Each rejected; no qualification override or state change |
| S-09 | Authorized event administrator | Request advice for a closed incident | 200, empty candidates, no assignment |
| S-10 | Any principal | Review responses, logs and resulting incident state | No AI token, no foreign roster; an authorized suggestion alone never advances the lifecycle |

## 2. Roster submitted to the AI service

The route currently sends every staff record of the event. The approved design makes the edge backend authoritative for eligibility, so the roster must be pre-filtered (see `ai-integration.md`,
sections 6.2 and 6.3) and the caller's own exclusions kept and merged. Tests: for a roster with stale-status, conflicting-assignment, declined, other-event and unqualified people, the AI request contains
none of them, the supervisor's view lists each with the caller's reason, and a returned candidate who was not submitted is rejected.

## 3. Assignment operation

Findings (`Services/Incidents.cs`, `Assign`), to be reconciled with the approved policy:

* It refuses a person whose last position is older than the event's staleness limit (`409 staff_unreachable`). The approved policy says position quality affects ranking only.
* It checks neither a medical role nor the `first_aid` qualification. The approved policy forbids overriding the mandatory medical qualification.
* It correctly refuses unavailable people and people already holding another open incident.

Tests: assigning a person with a stale position to a medical incident succeeds if all other rules hold; assigning a person without `first_aid` to a medical incident is refused, with no override path; an audited
override of the **ranking** (choosing someone other than the suggestion) remains allowed and is recorded.

## 4. Analysis visibility and backfill

### Evidence

* `AiQueue` (`Services/Ai.cs`) analyzes each queued message, stores the analysis (`AiAnalyses`: event, source message, raw JSON) and calls `Notifier.AiAnalysisSuggested(m.EventId, a)`.
* `Notifier.AiAnalysisSuggested` sends to `EventGroup(eventId)`, that is, to **every connection of the event**, while messages themselves are delivered to a channel group or to the recipient and
  restricted by `Access.CanRead` when the hub is joined.
* No route returns stored analyses, so there is currently no retrieval or backfill path.

An analysis carries the category, the location text and a rationale derived from the message, so broadcasting it to the whole event discloses part of a restricted-channel or direct message to people who cannot read it.

### Requirements

1. Deliver an analysis only to the people who may read the original message: the channel group for a channel message; the sender and the recipient of a direct message; and an event administrator only with permission to read that original message under model B.
2. Any retrieval or backfill of stored analyses applies the same filter, evaluated at request time against current membership.
3. Stored analyses are never returned for a message the caller cannot read, and the response never reveals whether such an analysis exists.
4. Analyses of dropped or failed requests are not fabricated; a gap is a gap.

### Acceptance tests required

| ID | Principal | Setup | Expected |
|---|---|---|---|
| V-01 | Member of a restricted channel | message in that channel is analyzed | receives the analysis |
| V-02 | Event staff who are not members | same | receives nothing |
| V-03 | Event administrator with or without the channel read grant | same | only the administrator authorized to read the original receives the message or the analysis |
| V-04 | Sender and recipient of a direct message | analysis of that message | both receive it; no other staff do |
| V-05 | Member added to a channel after the analysis | backfill | receives analyses only of messages they are allowed to read |
| V-06 | Member removed from a channel | backfill | stops receiving them |
| V-07 | Principal of another event, including a platform admin lacking the target event grant | REST backfill and SignalR subscription | receives nothing and cannot tell whether analyses exist |
| V-08 | Any | queue overflow drops an analysis | the drop is counted and logged without message text; no placeholder analysis is delivered |
