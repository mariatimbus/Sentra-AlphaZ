# Edge backend acceptance package for the AI service

This package lets the edge backend (M2) prove, in any language, that it uses the AI service as the contract requires. It contains **fixtures** (what the service or the
network can deliver, and the outcome the consumer must reach) and a **reference checker** (an executable statement of the rules). It does not contain a client and does not change
backend source.

Companion documents: [ai-integration.md](../ai-integration.md) (the contract), [ai-contract-acceptance.md](../ai-contract-acceptance.md) (the test plan), and
[m2-handoff-security.md](../m2-handoff-security.md) (authorization and visibility requirements).

## Contents

| Path | What it is |
|---|---|
| `fixtures/analyze-cases.json` | 16 analysis answers: usable, negative, nullable, and every contract violation |
| `fixtures/dispatch-cases.json` | 26 dispatch answers: ranked, valid empty, unscored order, exclusions, and every contract violation |
| `fixtures/failure-cases.json` | 34 cases: every HTTP error status and transport failure, for both operations |
| `policy/fallback-policy-cases.json` | 9 cases defining who a same-policy fallback must treat as eligible (taken from the real service) |
| `check_fixtures.py` | Reference classifier; run it to see that the fixtures and the rules agree |

Run the reference checker with `python check_fixtures.py` (it needs `jsonschema`, already pinned in `scripts/requirements.txt`). Nine fixtures marked `real_m3_output` are regenerated from the running
service by the AI service's own tests, so they cannot drift from the real answers.

## Fixture format

Every case in `fixtures/` has:

* `operation`: `analyze` or `dispatch`.
* `context`: what the consumer knew when it asked: `event_id`, and `message_id` (analyze) or `incident_id`, `submitted_staff_ids` and `caller_excluded` (dispatch).
* `upstream`: what arrived: an HTTP answer (`status`, `headers`, `body` or `body_text`) or a transport failure (`failure`).
* `expected`: the outcome the consumer must produce:

| Field | Meaning |
|---|---|
| `classification` | `ai_success`, `ai_valid_empty`, `ai_unavailable`, `ai_misconfigured` or `ai_invalid_response` |
| `reason` | A short stable reason (for example `unauthorized`, `roster`, `valid_negative`) |
| `use_ai_result` | Whether the answer is used |
| `fallback` | `none` or `same_policy` (a dispatch fallback applying the same eligibility policy) |
| `retry` | `none`, `backoff` (transient) or `none_until_changed` (permanent) |
| `visible` | The persistent operator-visible state: `none`, `degraded`, `misconfigured` or `contract_violation` |
| `source_label` | For dispatch: `ai` or `fallback_rules`, the value of `X-Sentra-Dispatch-Source`; `null` for analyze |

Some cases also carry `display_distance_m` (the distances a screen may show) and `reconciled` (who appears as ranked, and whether each exclusion came from the caller or the service).

## The six things a consumer must tell apart

| State | Classification | Dispatch | Analyze |
|---|---|---|---|
| AI success | `ai_success` | use it, label `ai` | use it |
| Valid negative or empty advice | `ai_valid_empty` | use as returned, label `ai`, **no fallback** | use it; message flow unchanged; no safety claim |
| AI unavailable | `ai_unavailable` | same-policy fallback, label `fallback_rules`; state `degraded` | no analysis |
| AI misconfigured | `ai_misconfigured` | same-policy fallback, label `fallback_rules`; state `misconfigured`, no retry until changed | no analysis; alert |
| Invalid contract response | `ai_invalid_response` | same-policy fallback, label `fallback_rules`; state `contract_violation` | discard; alert |
| Explicit same-policy fallback | `fallback` = `same_policy` | the fallback must reach the eligible sets in `policy/` and carry the label | none |

A permanent or contract failure must never look like a successful AI integration. The label has only two values; the reason for a fallback is carried by the operator-visible state and the audit record.

## Acceptance of a consumer implementation

A consumer is accepted for contract purposes when, for every case in `fixtures/`, it produces the `expected` object; for every case in `policy/`, its fallback produces exactly `expected_eligible_ids`
and `expected_excluded_ids`; and the obligations below hold. Each obligation is a test the M2 owner implements; **none of them is passed by the current client**, because none has been written or run against it.

## Status against the edge backend source (read-only review of `main` at `46b3583`; no test was run against it)

| Requirement | Evidence in source | Status |
|---|---|---|
| Base URL is `http://127.0.0.1:8010`, loopback only | `Program.cs` defaults `Ai:BaseUrl` to `http://localhost:8000` | **Outstanding** |
| Bearer token sent on every call | `AiClient` sets no `Authorization` header | **Outstanding** |
| Event allowlist configured and 403 treated as configuration failure | Any non-success is mapped to "unavailable" | **Outstanding** |
| Distinguish unavailable, misconfigured and invalid responses; persistent visible state | `Analyze` and `Dispatch` return null for every non-success and for exceptions | **Outstanding** |
| Validate event, message and incident identity, roster membership, uniqueness and ranks | Only the human-review flag and the incident identifier are checked | **Outstanding** |
| Valid empty answer never triggers a fallback | A non-null answer is used, including an empty one | Likely satisfied; **test needed** |
| Pre-filter the roster (status freshness, assignments, declines, other events, role and qualification) | The route sends all staff of the event | **Outstanding** |
| Keep and merge the caller's exclusions | The AI answer is returned as is | **Outstanding** |
| Same-policy fallback: qualification required, position quality ranks only, no invented distance, empty for unsupported categories | `DispatchRules.Rank` checks roles only, excludes a stale position, derives a distance from the zone centre when coordinates are missing, ranks every category | **Outstanding** |
| Assignment follows the same policy | `Assign` refuses a stale position and checks neither role nor qualification | **Outstanding** |
| Event access for dispatch suggestions | See `m2-handoff-security.md`: a model decision is needed | **Decision needed** |
| Analyses reach only authorized readers; backfill is filtered | `AiAnalysisSuggested` goes to the event group; no retrieval route exists | **Outstanding** |
| Label values are exactly `ai` and `fallback_rules` | The route sets those two values | Satisfied by inspection; **test needed** |
| Timeouts are the caller's choice; a late answer is ignored | `Ai:TimeoutSeconds` default 3 s | Plausible; **test needed** |
