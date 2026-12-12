# SENTRA AI service: advanced operations handoff (contract 0.3.0)

Audience: the edge backend (M2) and web/mobile (M4) integrators. Machine-readable contract: `shared/api/ai.openapi.yaml` (version 0.3.0).
Base contract and boundary rules: [ai-integration.md](ai-integration.md). Consumer findings and work orders: [i3a-integration-findings.md](i3a-integration-findings.md).

Version 0.3.0 is **additive**. `GET /health`, `POST /analyze` and `POST /dispatch` are unchanged, as are strict-pilot mode, bearer authentication, the event
allowlist, admission control, body limits and the error vocabulary. Three operations are added. They run on the same loopback service, are deterministic,
need no model or network, store nothing, and take no action: they return advisory information that a person must review.

> **Status.** The three operations are implemented, tested and documented on the AI service side. No M2 or M4 code calls them yet. Until the integration
> work below is done they are working AI endpoints, not an integrated feature.

## 1. Rules common to all three operations

| Rule | Behaviour |
|---|---|
| Authentication | `Authorization: Bearer <token>` required; otherwise `401 unauthorized` with `WWW-Authenticate: Bearer` |
| Event scope | The request `event_id` must be on the service allowlist, otherwise `403 forbidden_event`. The check follows body validation, so an invalid body is `400` first |
| Body | `application/json`, UTF-8, at most `SENTRA_AI_MAX_BODY_BYTES` (default 131072) bytes: larger is `413 body_too_large`. A stalled body is `408 body_timeout` |
| Admission | Same in-flight limit as `/analyze`: `503 service_busy` (retryable) when full |
| Validation | Unknown fields, wrong types, non-UTC timestamps, over-bound lists and inconsistent snapshots are `400 invalid_request`. Error bodies never echo submitted values |
| Failure | Unexpected faults are `500 internal_error`. Never treat any failure as "no risk" or "no incident" |
| Clock | `as_of` / `at` must not be later than the service clock plus 60 s |
| Determinism | The same request gives the same response. Input is never modified or stored |
| Review | Every response carries `requires_human_review: true`. Nothing is dispatched, escalated, assigned or notified automatically |

The effective bound for any list is the smaller of its documented count and what fits in the body limit; raise `SENTRA_AI_MAX_BODY_BYTES` (up to
1048576) only if a deployment needs the full counts.

M2 must send only records the caller is authorised to read for that event, and must apply its own authorization **before** building a snapshot. The AI
service enforces the event allowlist only; it does not know roles, users or restricted channels (see W7 below).

## 2. `POST /summary` — situation summary

Condenses a snapshot M2 supplies into counts, review items and a short briefing. Nothing is fetched or inferred.

**Request** (`SummaryRequest`): `snapshot_id`, `event_id`, `as_of`, `language` (`en`|`ro`), `incidents` (id, event_id, category, priority, status,
assignee_id, created_at, updated_at; up to 1000), optional `staff` (id, event_id, status; 1000), `crowd` (observations; 1000), `predictions` (1000),
`suggestions` (500). Optional sections that are omitted are reported as unavailable, never as zero.

There is deliberately **no message text, incident description, name, role or position** in the request. Unknown fields are refused.

```json
{
  "snapshot_id": "snapshot-0001",
  "event_id": "00000000-0000-0000-0000-000000000001",
  "as_of": "2026-12-09T12:00:00Z",
  "language": "en",
  "incidents": [{
    "id": "00000000-0000-0000-0000-000000000064",
    "event_id": "00000000-0000-0000-0000-000000000001",
    "category": "medical", "priority": "critical", "status": "in_progress",
    "assignee_id": "00000000-0000-0000-0000-00000000000a",
    "created_at": "2026-12-09T11:40:00Z", "updated_at": "2026-12-09T11:50:00Z"
  }],
  "staff": [{"id": "00000000-0000-0000-0000-00000000000a",
             "event_id": "00000000-0000-0000-0000-000000000001", "status": "busy"}]
}
```

**Response** (`SituationSummary`, abridged), always separated into four kinds of content:

| Field | Meaning | How to present |
|---|---|---|
| `observed` | Counts and facts taken directly from the supplied records (`incidents`, `staff_by_status` or `null`, `crowd` or `null`) | "Reported" |
| `derived` | Deterministic results computed from them: `review_items`, `crowd_counts`, `unconfirmed_suggestions`, `briefing` | "Computed from the snapshot" |
| `experimental` | Supplied predictions, labelled `experimental`, with counts | "Experimental" badge, visually subordinate |
| `unavailable_sections` / `sections` | Sections that were absent, partial or conflicting, with diagnostics | Show "unavailable"; never show zero |

`provenance` states `supplied_snapshot`, `deterministic`, `advisory`. `summary_version` is `summary-1`. `review_items` are ordered and bounded
(`omitted_review_items` counts what was cut). `briefing` is a plain-text paragraph rendered in the requested language. The `messages` section is always
`unavailable` because no message text is accepted. The response must never be described as a safety assurance: an absent item is not evidence of safety.

## 3. `POST /simulate` — digital twin scenario

Applies a small, bounded scenario to a **copy** of a snapshot and returns the hypothetical outcome next to the baseline. The authoritative state is
never touched.

**Request** (`SimulateRequest`): `simulation_id`, `snapshot_id`, `event_id`, `baseline_kind` (`fictional` for demo data, `imported` for a snapshot
exported from M2), `at`, `zones` (`zone_id`, `capacity_people`, `occupancy_people` or null, `occupancy_at`; up to 200), `incidents` (`incident_id`, `introduced_at`, `zone_id`, `category`, `priority`, `status`; up to 1000), `staff` (`staff_id`, `status`; up to 1000),
`scenario` with `scenario_id` and 1 to 50 `actions`. Action types:

| `type` | Fields | Effect |
|---|---|---|
| `occupancy_surge` | `zone_id`, `percent` (1..500) | Occupancy grows by that percentage (integer, round-half-up; consecutive surges compound) |
| `set_staff_availability` | `staff_id`, `status` | Sets one named staff member's availability |
| `introduce_incident` | `incident_id`, `category`, `priority`, `zone_id` | Adds a hypothetical incident |

**Staff selection is M2's job.** The service accepts staff **ids** only. "Lose two medics" must be resolved by M2 into explicit `staff_id` actions
before the call; M3 does not select staff and does not authorise anyone.

**Response** (`SimulationResult`): `provenance: "simulation"`, `hypothetical: true`, `baseline_kind`, `status` (`applied` | `rejected`),
`baseline` and `final` states (zones with `utilisation`, staff by status plus `unspecified`, `open_incidents`; every element has `origin`
`baseline` or `scenario`), `applied` (per action: index, type, subject, before/after), `baseline_revision` and `final_revision` (SHA-256 of the states).
If any action is invalid the **whole scenario is rejected**: `status: "rejected"` with the action index, type and a sanitised reason, HTTP 200, no `final`.
A rejection is an answer about the scenario, not a service failure.

## 4. `POST /crowd` — crowd intelligence (experimental)

Assesses zone occupancy from observations M2 supplies. Observations, estimates and forecasts are kept apart.

**Request** (`CrowdRequest`): `snapshot_id`, `event_id`, `as_of`, `zones` (1..100) each with `zone_id` and `observations` (at most 64 per zone, 2000 in total;
`observed_at`, `people_count`, `capacity` >= 1, optional `area_m2`, `source`). History must be consistent: no future observations, no duplicate zones,
constant capacity within a zone, and synthetic and real sources are not mixed.

**Response** (`CrowdAssessment`): `real_time: false`, `provenance: "supplied_observations"`, and per zone:

| Field | Meaning |
|---|---|
| `observation` | `state` `observed` \| `stale` \| `none`, latest count and its age. A stale or missing zone is reported as such and is never extrapolated |
| `derived` | Occupancy ratio, level, trend and `over_capacity_by` using demonstration thresholds, not approved safety limits |
| `forecast` | Label `experimental`, method `linear_trend` (`forecast-baseline-1`, a trend baseline, not a trained model); items match `shared/contracts/crowd.schema.json` |
| `risk` | Label `experimental`, policy `trend`; states include `OBSERVED_OVER_CAPACITY`. `reasons` is explanatory English text and must not be parsed |
| `simulation` | `true` when the observations are synthetic |

Capacity limits are not safety limits: local hazards can occur below declared capacity, and the signals are advisory only. No dispatch or escalation follows
from them.

## 5. Failure behaviour (all three)

| Status | Code | Caller action |
|---|---|---|
| 400 | `invalid_request` | Fix the request; not retryable unchanged |
| 401 | `unauthorized` | Configuration fault; do not retry |
| 403 | `forbidden_event` | Event not on the allowlist; do not retry |
| 408 / 503 | `body_timeout` / `service_busy` | Retry later with back-off |
| 413 | `body_too_large` | Reduce the snapshot |
| 500 | `internal_error` | Treat the analysis as unavailable; show "AI analysis unavailable" |

Network errors, timeouts and unparsable responses are likewise "unavailable". The UI must never convert them into a calm state.

## 6. M2 integration instructions (minimal)

1. Adopt the bearer and base-URL fixes (work order W1) so that any call to the AI service is authenticated.
2. Add a typed client method per operation using the OpenAPI schemas; validate every response against the schema before use (W3) and treat failures as
   "unavailable" (W5). Do **not** fall back to a locally invented value.
3. Build snapshots server-side from data the requester may read for that event only. Strip message bodies and descriptions. Send ids and enumerations only.
4. Expose event-scoped, role-checked routes to M4 (for example summary for managers/admins, simulation for managers/admins, crowd for staff of the event).
   Do not expose the AI service itself to browsers.
5. For `/simulate`: resolve role-based selections into explicit `staff_id` actions; send `baseline_kind: "fictional"` for demo data and `"imported"` for a
   real snapshot export. Keep results out of authoritative stores; if a result is stored, mark it hypothetical.
6. For `/crowd`: M2 owns the writer for crowd forecast rows (`CrowdForecasts`). When it stores `forecast.items`, keep `source`, `model_version` and
   `simulation` and the `experimental` label.
7. Never trigger dispatch, escalation, assignment or notification from any response of these operations.

## 7. M4 rendering and provenance labels

| Content | Required presentation |
|---|---|
| Summary `observed` | Plain facts with the snapshot id and `as_of` time |
| Summary `derived` | Labelled "computed from the snapshot"; show `review_items` as items to review, not as alerts |
| Anything `experimental` (predictions, crowd forecast, crowd risk) | Persistent "Experimental" label; never the same prominence as observed data; show model_version |
| Simulation | Persistent "Hypothetical scenario, not a prediction" banner; baseline and scenario side by side; elements with `origin: "scenario"` visibly marked; never mixed into live views |
| Unavailable / stale / none | Explicit "unavailable", "stale" or "no data"; never a zero or a green state |
| Every panel | "Advisory, requires human review"; not a safety assurance; crowd data is not real-time |

Mapping from the web twin (`apps/web/src/twin.ts`): `surge{zoneId,percent}` becomes `occupancy_surge` (percent is an integer here);
`lose{role,count}` is resolved by M2 into `set_staff_availability` actions; `incident{zoneId,category,priority}` becomes `introduce_incident`.
The twin's "crowded" share is a client-side threshold over `utilisation` (the service reports utilisation, not a "crowded" verdict). "Available staff" maps to
`staff_by_status.available`; the service does not know location freshness. Coverage and travel-time estimates are not produced by `/simulate`: they remain
M2/M4 concerns, using `/dispatch` eligibility where needed.

## 8. Status of work orders W1-W10 (from the consumer findings)

No M2/M4 source with these changes had been committed on a reviewed branch when this contract was published. The status is therefore **open** for all items.

| Id | Subject | Status | Relation to 0.3.0 |
|---|---|---|---|
| W1 | Bearer token and AI base URL in M2 | Open (patch proposal published) | Required for all three operations |
| W2 | Simulation isolation | Open (patch proposal published) | Gate before `main` is merged into `integration/i2` |
| W3 | Response validation | Open | Required before M2 uses any response |
| W4 | Same-policy fallback | Open | Not affected |
| W5 | Failure classification and state | Open | Required for "unavailable" handling |
| W6 | Event-scoped admin model | Open | Needed for summary/simulation access control |
| W7 | Restricted-channel analysis visibility | Open | Summary must not include restricted data |
| W8 | Assignment alignment | Open | Not affected |
| W9 | Gateway key-to-event binding | Open | Needed before any browser-facing exposure |
| W10 | M4 consumption and exposed headers | Open | Needed for M4 rendering |

## 9. Limits of what this contract claims

These operations summarise, compute and label supplied data. They do not measure the venue, do not know about conditions that were not supplied, do not
use a trained model, and are not safety systems. Crowd thresholds and forecasts are for demonstration and review until a safety owner approves limits.
