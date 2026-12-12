# SENTRA AI service: integration contract

Status: **version 0.3.0 is approved for continued development and acceptance testing. It is not approved for publication, and the AI contract
reconciliation is not closed** until the acceptance tests in [ai-contract-acceptance.md](ai-contract-acceptance.md) pass, the consumer package in
[m2-consumer/](m2-consumer/README.md) is accepted by the edge backend owner, and the contract is published through an approved pull request
into `integration/i2`.

Note: statements below about the edge backend client (sections 6.2, 7 and 10) describe the state before the final integration; the current state is in
[final-integration-status.md](final-integration-status.md).

This document accompanies `shared/api/ai.openapi.yaml` (version 0.3.0). The OpenAPI file is the machine-readable contract; this document explains
what the released implementation does, what the edge backend (M2) must do as the caller, and which work remains. Behaviour the implementation does not
have today is never described here as current behaviour: it appears only as an obligation, and is marked as such.

## 1. Boundary and roles

| Item | Contract |
|---|---|
| Base URL | `http://127.0.0.1:8010` (loopback, same host as the edge backend) |
| Callers | The edge backend only. Not a browser, mobile or gateway API; never reachable from a LAN or public interface |
| Operations | `GET /health`, `POST /analyze`, `POST /dispatch`; since 0.3.0 also `POST /summary`, `POST /simulate` and `POST /crowd`, specified in [advanced-integration-handoff.md](advanced-integration-handoff.md). No other operation, no internal engine, no model administration |
| Content | `application/json` requests and responses; UTF-8; one JSON document per request |
| Effects | None. The service stores nothing, assigns nobody, creates no incident and sends no notification |
| Output status | Advisory. `requires_human_review` is always `true` |

Roles, as decided for the integration:

* The AI service (M3) is an **advisory ranking service**. It evaluates only what a request contains.
* The edge backend (M2) is the **authority** for availability-status freshness, active assignments, the current assignee, earlier declines and the final
  operational eligibility of every person. It submits a roster it has already filtered, and keeps its own exclusion record.
* A human decides. Nothing in this contract assigns anyone automatically.

A strict pilot deployment (`SENTRA_AI_PILOT=1`) refuses to start unless host and port are set explicitly to `127.0.0.1` and `8010`, the engine mode is
`rules`, a token and an event allowlist are configured, and every limit is within its range. It was verified live: thirteen invalid configurations were refused
without printing any secret, and none of them bound the port.

## 2. Authentication and event scope

* Every operation except `GET /health` requires `Authorization: Bearer <token>`. The scheme name is case-insensitive.
* The token is a static service-to-service credential held by the AI service (`SENTRA_AI_TOKEN`). It is **separate** from Supabase user
  tokens and from gateway credentials. Neither of those may be forwarded to this service, and this credential must not be used elsewhere.
* The token and the event identifiers of a deployment are secrets of that deployment. They never appear in this repository, in logs, in
  error messages or in responses. (Verified: neither appears in the service log of a live run.)
* Authentication is evaluated first, before any body is read, including for unknown paths and unsupported methods. Failure is
  `401 unauthorized` with `WWW-Authenticate: Bearer`. The exemption for `/health` is by path: only `GET /health` is served, and other methods on
  that path answer `405` without a token. The service exposes no interactive documentation or schema route; `/docs` and `/openapi.json` are
  `401` without a token and `404` with one. The OpenAPI file in this repository is the only contract document.
* Event allowlist (`SENTRA_AI_EVENT_IDS`, comma-separated UUIDs): when configured, a request is accepted only if its event is listed; otherwise
  `403 forbidden_event`. The check is performed **after** the body has been validated, so an invalid body for a foreign event is `400`, not
  `403`. For `/analyze` the event is `message.event_id`. For `/dispatch` only `incident.event_id` is authorized; staff members of another
  event are returned as `EVENT_MISMATCH` exclusions. When no allowlist is configured the service applies no event restriction; the strict pilot requires one.
  An explicitly empty list is a configuration error and prevents startup.
* A `403 forbidden_event` is a deployment configuration mismatch. It is not transient and retrying cannot resolve it.

## 3. Errors

### 3.1 Application errors

Produced by the service itself, always as `{"code": string, "message": string}` with `Content-Type: application/json`. Messages never contain submitted values.

| Status | Code | Condition | Operations |
|---|---|---|---|
| 400 | `invalid_request` | Malformed JSON; missing or non-JSON `Content-Type`; unknown or missing field; value outside the schema; duplicate staff identifiers; repeated or mismatching `Content-Length` | analyze, dispatch |
| 401 | `unauthorized` | Missing or wrong bearer token (header `WWW-Authenticate: Bearer`) | analyze, dispatch, and any unknown path |
| 403 | `forbidden_event` | Event not in the configured allowlist | analyze, dispatch |
| 408 | `body_timeout` | The whole request body was not received before the body deadline | analyze, dispatch |
| 413 | `body_too_large` | Declared or received body above the byte limit | analyze, dispatch |
| 413 | `too_many_responders` | `staff` has more entries than the responder limit | dispatch |
| 500 | `internal_error` | Unexpected failure in admitted work, when no response had started | analyze, dispatch |
| 503 | `service_busy` | No free concurrency slot; rejected immediately, nothing queued or processed | analyze, dispatch |
| 404 / 405 | `not_found` / `method_not_allowed` | Unknown path or unsupported method, for authenticated callers | any |

The application renders framework-level routing failures (404, 405) through the same envelope, so they are application errors for this purpose.

### 3.2 Errors produced below the application

The HTTP server answers some malformed requests before the application sees them. Observed live: a `Content-Length` that is non-numeric, signed or negative
is answered `400` with `Content-Type: text/plain; charset=utf-8` and an **empty body**; a connection closed by the caller before its declared body arrived receives
**no response**. These have no `{code, message}` envelope. Callers classify by HTTP status first, treat the envelope as optional, treat an unknown code as an unknown
error of its status class, and treat an absent response as a transport failure.

### 3.3 Precedence and the unused status

Precedence (first failing step wins): bearer check, concurrency slot, `Content-Length` checks, body deadline and byte limit, body validation, event allowlist,
responder limit, processing.

**`409` is not used** by this service. The previous `409 Version or idempotency conflict` response has been removed. It must not be confused with the edge backend's
own `409 version_conflict`, and a `409` from the AI base URL would be an unexpected status.

## 4. Limits

Limits are deployment configuration enforced by the service. They are intentionally not encoded as `maxItems` or `maxLength` in the schemas. The documented
defaults and ranges are asserted against the implementation by the acceptance tests.

| Limit | Setting | Default | Range | Effect |
|---|---|---|---|---|
| Request body bytes | `SENTRA_AI_MAX_BODY_BYTES` | 131072 | 1024 to 1048576 | 413 `body_too_large` |
| Responders per dispatch | `SENTRA_AI_MAX_RESPONDERS` | 128 | 1 to 512 | 413 `too_many_responders`; the list is never truncated |
| Concurrent POST requests | `SENTRA_AI_MAX_IN_FLIGHT` | 4 | 1 to 16 | 503 `service_busy`; no queue |
| Body reception time | `SENTRA_AI_BODY_TIMEOUT_S` | 5 s | 1 to 30 | 408 `body_timeout` |

Structural constraints that are part of the schemas: `message.body` at most 2000 characters; non-empty strings; versions at least 1;
timestamps are UTC strings ending in `Z`; unknown fields are rejected.

Notes on interpretation:

* The body deadline limits how long the service waits for the request body, measured over the whole body, so a slow steady trickle is cut off at the deadline
  just as a stalled body is. It is **not** an inference or processing deadline.
* The service makes **no latency guarantee** and this contract states no service level. Measurements taken during acceptance describe one development machine only.
* The service does not guarantee that already admitted work is cancelled when the caller disconnects or times out; its concurrency slot is released
  when the work finishes. Both operations are free of side effects, so an abandoned or repeated request cannot corrupt state.
* A caller sizes requests below the limits configured for the deployment before sending. A roster larger than the responder limit cannot be sent in parts.

## 5. `POST /analyze`

### 5.1 Current behaviour (engine `rules-0.3`)

* Deterministic and offline. The same message gives the same `id`, derived from event, message, model version, priority and body;
  `created_at` is the service clock and differs between calls.
* `is_incident` is true when the text matches active incident wording, when the reporter priority is `critical` or `urgent`, or for an explicit or
  ambiguous distress word ("sos"). Clearly culinary use of that word does not count.
* The engine applies cues for cancellation, negation and drills. These cues were checked against a fixed set of synthetic phrasings in Romanian and English
  (listed in the acceptance tests); behaviour on other wording is **unspecified**.
* **The engine is not a detector and gives no detection guarantee.** In the acceptance tests it missed indirect requests, unlisted or slang wording, and a real incident
  reported in the same message as a cancellation phrase; it flagged an event that had already been resolved; and it treated "no longer any smoke" as no incident.
  These are recorded as known limitations, not as promises.
* `is_incident=false` means only that this engine found no active incident wording. Its explanation says so explicitly. It is **never evidence that the situation is
  safe**, and it must never be used to withhold human attention from the message.
* `category` is set only when exactly one category matched. No match, several matches, or an unspecific request give `null`
  (explanation codes `CATEGORY_UNDETERMINED` or `CATEGORY_CONFLICT`).
* `priority_suggestion` is always present in `rules-0.3` although the schema permits `null`. It can raise but never lowers the reporter priority.
* `confidence` is always `null` in `rules-0.3` although the schema permits a number.
* `recommended_department` follows the category and is `null` when the category is `null`.
* `missing_fields` can contain `category` and `location`, and only for incidents.
* `explanation` is a sequence of coded notes. It is for people; its text is not a stable interface.
* Health reports `mode: "rules"` in the approved configuration. Trained classifiers are not activated.

### 5.2 Caller obligations (M2)

1. Deliver, store and display every message exactly as before, whatever the result. `is_incident=false`, an error or no answer must never delay,
   drop or down-rank a message.
2. Never create or update an incident from an analysis automatically. The analysis is a suggestion shown to a human who decides.
3. Validate the response (section 8) and reject anything else as a contract failure.
4. Tolerate `null` for `category`, `priority_suggestion`, `confidence`, `recommended_department` and `reported_location`.
5. **Scope visibility to the original message.** An analysis contains the category, location text and a rationale derived from the message, so it is
   exactly as sensitive as the message. It may be delivered, stored for later retrieval and shown **only** to the people who are authorized to read the original message
   (members of its channel; or the sender and recipient of a direct message; plus any administrator the existing access rules allow to read it), never to the whole event. The same filter applies
   to any later retrieval or backfill of stored analyses.
6. Count and log analyses that were dropped (queue overflow, timeout, failure) without logging message bodies or tokens.

## 6. `POST /dispatch`

### 6.1 Current behaviour of the service

* Eligibility is decided from the request only: incident state, event, availability status, role and qualification. Location never makes anyone eligible or ineligible.
* The policy shipped with the service is **provisional** (`config/dispatch_policy.json`). Only the category `medical` has requirements:
  role `medical_responder` **and** qualification `first_aid`. Neither can be waived by priority, location or rank.
* For every other category the service answers `200` with empty `candidates` and a `POLICY_UNDEFINED` exclusion for each submitted staff member. This is the
  existing valid advisory response for unsupported categories. No policy is invented for them.
* Exclusion reason codes: `INCIDENT_CLOSED` (resolved or cancelled), `EVENT_MISMATCH`, `NOT_AVAILABLE` (status not `available`), `POLICY_UNDEFINED`,
  `ROLE_MISSING`, `QUALIFICATION_MISSING`. One person can carry several reasons.
* Every submitted staff member appears in exactly one of `candidates` and `excluded` (checked over a fixed-seed randomised set). People the caller removed before
  submitting are not represented: the response has no field for them.
* The service does **not** judge the current assignee, active assignments elsewhere or earlier declines (the request carries no such facts), and does not check how old
  a staff `status` is (the contract has no status timestamp).
* Ranking uses location only, and only as an order. When the incident position and every eligible candidate position are usable, candidates are ordered by great-circle
  distance and the reason `GEOMETRIC_DISTANCE_ORDER` states the figure. Otherwise **all** eligible candidates are returned in identifier order with `UNSCORED_ORDER`.
  A position is unusable when coordinates are missing, the source is unknown, the timestamp is in the future, it is older than 300 s (staff) or 900 s (incident), accuracy is
  missing, or accuracy is worse than 50 m. An unusable position never yields a number: a distance is shown only when a `GEOMETRIC_DISTANCE_ORDER` reason carries one.
* Two freshness notions are **separate**. Availability-status freshness is an eligibility fact owned by the caller. Position freshness and quality only decide whether
  distance can order people.
* An empty candidate list is a valid, complete answer. Workload, shifts and anything not in the request are not read.

### 6.2 Approved policy and where each rule is enforced

| Rule | Enforced by | State today |
|---|---|---|
| Availability status is current | Edge backend, before submission | Not implemented in the edge backend client; the service cannot check it |
| No active assignment that conflicts; current assignee; earlier declines of this incident | Edge backend, before submission | Not implemented in the edge backend client |
| People of another event are excluded | Edge backend, and the service as a second line (`EVENT_MISMATCH`) | Service: yes. Edge backend client: sends the whole event's staff only |
| Medical incidents require role `medical_responder` and qualification `first_aid`; no override | Edge backend before submission and at assignment, and the service as a second line | Service: yes. Edge backend fallback and assignment operation: qualification not checked (the assignment operation checks no role either) |
| Stale, inaccurate, missing or future-dated position affects ranking only | Service (`UNSCORED_ORDER`); edge backend fallback and assignment must match | Service: yes. Edge backend fallback excludes a stale position and derives a distance from the zone centre when coordinates are missing; the assignment operation refuses a stale position with `409 staff_unreachable` |
| Non-medical categories are not supported by the advisory service | Service returns the valid empty answer | Service: yes. Edge backend fallback ranks by role |
| Manual assignment policy for non-medical categories | Edge backend, **only after explicit approval** | Not defined; none is invented here |
| Supervisor may override the ranking, audited; may not override a mandatory medical qualification | Edge backend assignment path | Not verified in this work |

### 6.3 Caller obligations (M2)

1. **A valid `200` response is never a transport failure**, even with empty `candidates`. It is shown as returned and must **not** trigger a fallback or be replaced by
   a more permissive ranking.
2. Submit only people the caller has already verified as eligible for assignment: same event, current availability, no conflicting active assignment, not the current
   assignee where that is inappropriate, not previously declined for this incident according to the approved per-incident policy, and holding the mandatory role and
   qualification. Keep every person removed this way in the caller's own exclusion record, with the reason, and show it next to the service's exclusions.
3. Reconcile the two records so every person appears exactly once (the fixtures define the expected merge). The service's reasons are shown unchanged.
4. Validate the response (section 8). A response that fails validation is a contract failure: it is discarded, counted and surfaced, not used.
5. Never assign automatically. Label the source of the ranking to the supervisor (`ai` or `fallback_rules`, header `X-Sentra-Dispatch-Source`).
6. Show a distance only when a `GEOMETRIC_DISTANCE_ORDER` reason carries one. Never derive, estimate or invent a distance for an unscored candidate.

## 7. Current and target behaviour

| Topic | Service (released) | Edge backend client (source at `main`) | Contract |
|---|---|---|---|
| Base URL | listens on 127.0.0.1:8010 | default `http://localhost:8000` | `http://127.0.0.1:8010`, configurable, loopback only |
| Authorization header | required except health | not sent | send the bearer from deployment secrets |
| Event allowlist | enforced when configured | not accounted for | deployment configures it; 403 is a configuration failure |
| Timeout | none promised | 3 s default | caller-chosen; no service level; a timeout means unknown outcome |
| Non-success handling | defined statuses and codes | every non-success becomes "unavailable" | classified per section 9 |
| Response validation | n/a | human-review flag and incident id only | full set in section 8 |
| Empty dispatch result | valid 200 | accepted | stays valid; never a fallback |
| Fallback | n/a | role ranking, no qualification, stale position excludes | same policy as the service, labelled |
| Analysis delivery | n/a | broadcast to the event group | only to readers of the original message |
| `409` | not emitted | own `version_conflict` on other routes | not part of this API |

## 8. Response validation by the caller

Before using any AI answer the caller checks, in this order, and rejects the whole answer on the first failure:

1. HTTP status is 200, `Content-Type` is JSON, and the body is a single JSON object.
2. The object validates against `ai-analysis` or `Dispatch` (no unknown fields, correct types and ranges).
3. `requires_human_review` is `true`.
4. Identity: `event_id` equals the request event. `/analyze`: `source_message_id` equals the submitted message id. `/dispatch`: `incident_id` equals the submitted incident id.
5. `/dispatch` only: every `staff_id` belongs to the submitted roster; none appears twice or in both lists; every submitted id is accounted for; ranks are
   exactly 1, 2, ... n in ascending order.

A person the caller removed before submission cannot appear in a valid answer, so a returned candidate who was not submitted is rejected by rule 5.

## 9. Failure mapping for the caller

The caller distinguishes five outcomes plus an explicit fallback. The fixtures in [m2-consumer/](m2-consumer/README.md) state the exact expected outcome for 76 cases.

| Outcome | Examples | Dispatch | Analyze | Visible to operators |
|---|---|---|---|---|
| **AI success** | valid, non-empty ranking or incident analysis | use it, label `ai` | use it | no |
| **Valid negative or empty advice** | `is_incident=false`; empty candidates (unsupported category, closed incident, empty roster, nobody eligible) | use as returned, label `ai`, **no fallback** | use it; message flow unchanged; no safety claim | no |
| **AI unavailable** (transient) | connect error, reset, client timeout, 408, 500, 502, 503, other 5xx | **same-policy fallback**, label `fallback_rules`; retry on a later request with backoff | no analysis; continue manually; count the drop | yes: degraded |
| **AI misconfigured** (permanent) | 401, 403 `forbidden_event`, 404, 405, 400, 413, other 4xx | **same-policy fallback**, label `fallback_rules`; **no retry until configuration or request changes** (a low-rate probe is allowed) | no analysis; alert | yes: misconfigured, persistent until a probe succeeds |
| **Invalid contract response** | 200 that fails any rule of section 8; wrong content type; unexpected 2xx or 3xx | **same-policy fallback**, label `fallback_rules`; count and alert | discard; count; alert | yes: contract violation |

Rules for every outcome:

* A permanent or contract failure must **never look like a successful AI integration**: the source label says `fallback_rules`, and a persistent operator-visible state is raised and
  stays raised until a successful health probe and a valid answer clear it. A silent fallback is a defect.
* The label has only the two documented values. The reason for a fallback is carried by the operator-visible state and the audit record, not by inventing label values.
  How that state is presented is the edge backend's design decision and is subject to its owner's approval.
* No retry of a 4xx without changing the request or configuration. Retries of transient failures are bounded and never delay a user-facing request.
* A late answer after the client timeout is ignored.
* Log status, code, operation, duration and a correlation identifier only: never tokens, message bodies, positions or event identifiers of a deployment.
* The fallback applies **the same eligibility policy** as the service (section 6.2). Where it cannot, for example a non-medical category, it returns the same valid empty
  result and explains it. It never ranks people the approved policy would not rank.

## 10. Work outside this contract revision

These are **not** implemented by this document. None is claimed as done.

| ID | Owner | Obligation |
|---|---|---|
| R1 | M2 | Replace the default base URL, send the bearer token, read both from deployment configuration, refuse a non-loopback host |
| R2 | M2 | Pre-filter the roster: availability freshness, conflicting active assignments, current assignee where appropriate, declines, other events, mandatory medical role and qualification; keep and merge the exclusion record |
| R3 | M2 | Validate AI responses (section 8) for both operations |
| R4 | M2 | Classify failures as in section 9 with persistent, visible state; never map a valid empty answer to a fallback |
| R5 | M2 | Align the fallback **and the assignment operation** with the approved policy: mandatory role and qualification for medical incidents with no override; position quality as ranking only (no `staff_unreachable` refusal for a stale position, no distance derived from a zone centre or shown for an unusable position); the same empty result for non-medical categories. The same-policy fixtures in `m2-consumer/policy` define the eligible sets |
| R6 | M2 | Implement and test approved model B: event-specific administrative authorization for event data, advice and assignment, with separately scoped platform administration. See [m2-handoff-security.md](m2-handoff-security.md). |
| R7 | M2 | Deliver, store and retrieve analyses only for authorized readers of the original message (section 5.2) and account for dropped analyses |
| R8 | M2 owner and project owner | A manual assignment policy for non-medical categories needs explicit approval. Until then none exists |
| R9 | M3 | None required by this contract revision. Dispatch alignment needed no change to the released runtime (see the acceptance report) |
| R10 | M2 | Keep the published dispatch-suggestion route and source header aligned when event-scoped authorization and the new eligibility policy ship (section 12). The current route is documented by this release. |

## 11. Schema compatibility

* The OpenAPI component schemas `location`, `staff`, `incident`, `message`, `ai-analysis` and `crowd` equal the shared JSON schemas after normalisation; the only difference is
  the spelling of the reference to `location`. This is asserted by the acceptance tests.
* No request or response schema keyword was changed in this revision; only descriptions and the new `Health` schema were added. All previous component names and operation
  identifiers are preserved.
* The runtime is stricter than the schema for impossible calendar dates, hour 24, and duplicate staff identifiers (including differing letter case), and enforces the byte and responder
  limits. A request the schema accepts can still be rejected with 400. A differential test of about two hundred mutations found no input the runtime accepts and the schema rejects.
* The engine never emits some values the schema allows (`priority_suggestion` null, a numeric `confidence`). Consumers accept the schema's full range.

## 12. Backend OpenAPI operation

The backend OpenAPI documents existing `POST /api/incidents/{id}/dispatch-suggestion`, including the
admin-role check and the `X-Sentra-Dispatch-Source` response header (`ai` or `fallback_rules`).
This describes the currently implemented route. Event-scoped authorization, a pre-filtered authoritative roster,
and the aligned fallback/assignment policy are M2 implementation requirements in R2, R5 and R6. Group B
must verify the client before Group C exercises the live integration.


## 13. I3 execution handoff

Use the merged contract revision on `integration/i2`. Start M3 on the same host as M2.
Use the reviewed Windows receiver setup in [HANDOFF](../../ai-engine/HANDOFF.md).
Set the bearer secret and real approved event UUIDs through deployment configuration. For Group C use
a fictional event and a temporary token. From `ai-engine`:

```powershell
$env:SENTRA_AI_PILOT = '1'
$env:SENTRA_AI_MODE = 'rules'
$env:SENTRA_AI_HOST = '127.0.0.1'
$env:SENTRA_AI_PORT = '8010'
$env:SENTRA_AI_EVENT_IDS = '<comma-separated approved event UUIDs>'
$env:SENTRA_AI_TOKEN = Read-Host 'Temporary pilot token' -MaskInput
$env:SENTRA_AI_MAX_BODY_BYTES = '131072'
$env:SENTRA_AI_MAX_RESPONDERS = '128'
$env:SENTRA_AI_MAX_IN_FLIGHT = '4'
$env:SENTRA_AI_BODY_TIMEOUT_S = '5'
python -B -m sentra_ai
```

`GET /health` is public and should identify `rules-0.3`. M2 sends the bearer only to the loopback
`/analyze` and `/dispatch` endpoints, keeps the token server-side and configures its own bounded
HTTP timeout. The body reception deadline is independent of the M2 timeout. Treat `408`, `503`
and transport errors as transient, response validation failures as contract failures, and request
or authentication errors as configuration/request failures. See the five outcomes in section 9.

1. **M2 client and dispatch, in parallel with M2 security:** consume the three response fixture files
   and the same-policy fallback cases using the production client against a scripted upstream. Implement
   R1?R5. Enforce fresh availability, active-assignment and decline exclusions, same-event policy,
   mandatory medical role and first aid, and human-confirmed assignment. Keep location freshness
   independent. Preserve M2 exclusions and provenance. Accept valid empty advice without fallback.
2. **M2 authorization and analysis:** implement R6?R8, including event authorization for advice and
   assignment and the same original-message read rules for stored and live analyses. Keep originals
   and manual reporting/SOS available through M3 failure. Count drops without logging source text.
   Run the S and V cases in [the security handoff](m2-handoff-security.md).
3. **M4, in parallel:** consume M2 state over REST and SignalR. Keep source and degraded/misconfigured
   state visible, preserve a valid empty result, keep unscored distance unknown, and require explicit
   human assignment. Verify restricted-channel results never appear through live events or reload.
   For a cross-origin browser, test that the agreed provenance is readable. Keep AI credentials,
   direct AI requests, and simulation state outside the live browser flow.
4. **Group B:** run the backend consumer and authorization suites against the fixture package. From
   the repository root, `python -B docs/contracts/m2-consumer/check_fixtures.py` checks reference
   expectations only. The target evidence is the actual M2 outcomes, including zero unexpected AI
   calls for unauthorized requests and absence of state changes for valid advisory requests.
5. **Group C after Group B:** run M2 and the same-host M3 pilot with fictional data, alongside M4.
   Exercise success, valid empty, refusal, saturation, timeout, malformed answer and M3 unavailable.
   Verify original-message availability, manual report/SOS, visibility on reconnect/backfill,
   provenance, medical assignment controls and absence of automatic state changes.

Keep live integration on the verified branch baseline until the inbound simulator isolation gate passes.
