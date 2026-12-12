# AI integration: consumer acceptance findings and work orders (I3-A)

Status: results of running the published fixture package against the **actual** edge backend (M2) client, route and fallback, and against the real
AI service (M3) on loopback. Contract: AI API 0.2.0 ([ai-integration.md](ai-integration.md)). This document adds findings and work orders. It changes no contract.

Evidence classes used below: **Runtime** (executed and observed), **Source** (read from the repository, not executed). Nothing here is a claim about code that was not read or run.

## 1. Baseline

| Item | Value |
|---|---|
| Integration branch tested | `integration/i2` at `9e21ba724fe0f95dc8bb4c304c37f8924db9b4eb` |
| `main` reviewed | `0f19cfb9eea3e067236e8dfdb801a54bc739c3e2` (unchanged since the last report; no edge-backend change since) |
| AI service | published `ai-engine` source, strict pilot, rules mode (`rules-0.3`), `127.0.0.1:8010`, temporary token, fictional demo event |
| Edge backend | unmodified source of the branch under test, SQLite file per run, fictional demo data |

`Ai.cs` (client, fallback, analysis queue) is byte-identical on `integration/i2` and `main`.

## 2. Results

| Check (Runtime) | As found | With the two proposed backend changes |
|---|---|---|
| Edge backend's own suites | `integration/i2`: 16 of 16 pass; `main`: 26 of 26 pass | `integration/i2` with the bearer patch: all 16 still pass; `main` with the isolation patch: 34 of 34 pass (8 new) |
| Consumer acceptance, scripted upstream (130 tests, run on `integration/i2`) | **86 pass, 44 fail** | 88 pass, 42 fail (bearer and base URL fixed) |
| Live smoke against the real AI service (4 tests) | **1 pass, 3 fail** | 4 of 4 pass |

Breakdown of the 130 scripted tests as found:

| Group | Tests | Pass | Fail |
|---|---|---|---|
| Client uses or rejects each answer (76 fixture cases) | 76 | 54 | 22 |
| Real route label and fallback (43 dispatch cases) | 43 | 29 | 14 |
| Same-policy fallback eligibility (P-01 to P-09) | 9 | 3 | 6 |
| Bearer sent; published loopback base URL | 2 | 0 | 2 |

Live smoke as found: the real service answers every call with `401` because the client sends no bearer, so analysis is never stored and medical advice is always
labelled `fallback_rules`. Only "AI service down leaves the manual flow intact" passes. With the bearer and the loopback URL, the same four live tests pass:
a stored message is analysed (request and response shapes are compatible), medical advice is labelled `ai` and names available first-aiders with human review required,
a security incident gets valid empty advice labelled `ai` without fallback, and with the service unreachable the message is stored and dispatch is labelled `fallback_rules`.

The 42 failures that remain are in sections 3.3 to 3.5. They need backend implementation. The AI service needs no change.

## 3. Work orders

### 3.1 W1 (M2, blocks any M2 to M3 operation): bearer and loopback address

* Requirement: send the AI service's own bearer (server-side configuration, never a Supabase or gateway credential) on every request; default the base URL to `http://127.0.0.1:8010`, not `http://localhost:8000`.
* Evidence: Runtime (live 3 of 4 fail as found) and Source (`Program.cs` registers the client without an `Authorization` header; `appsettings.json` sets `localhost:8000`).
* Proposed change: [m2-ai-client-bearer.patch](m2-consumer/reproduction/m2-ai-client-bearer.patch) (five changed lines; configuration key `Ai:Token`). Verified: applies to `integration/i2` and `main`; backend suites unchanged; live tests 4 of 4.
* Deployment: set `Ai__Token` and `Ai__BaseUrl` through the deployment environment; the AI service's `SENTRA_AI_EVENT_IDS` must list the real event ids.

### 3.2 W2 (M2, gate for synchronizing `main` into `integration/i2`): simulation isolation

* Requirement: simulation credentials, demo seeding and the demo supervisor are possible only when the environment is explicitly Development or Demo. Any other environment refuses `Sentra:Demo` and `Sentra:SimulationTokenSecret` at startup (without printing the secret). Live deployments never accept a simulation token or create a demo supervisor.
* Evidence: Source (`main` reads only `Sentra:Demo` and the secret; no environment check; `Program.cs` seeds on the flag alone; `CurrentUser.StaffIn` creates a demo supervisor on the flag alone). Runtime control: with the proposed guard removed, the four new refusal tests fail, which shows the unsafe configuration starts in a Production environment.
* Proposed change: [m2-simulation-isolation.patch](m2-consumer/reproduction/m2-simulation-isolation.patch) (a 17-line startup guard in `Auth.cs` and 8 test cases). Verified on `main`: 34 of 34 backend tests pass. The documented installs set `ASPNETCORE_ENVIRONMENT=Demo`, so they keep working; a live deployment uses Production and must not set either option.
* Merge rule: do not merge `main` into `integration/i2` until this or an equivalent correction, with its tests, is on `main`.

### 3.3 W3 (M2): validate every answer before using it

Fixtures the actual client uses although it must reject them (Runtime):

* Analysis: A-12 (JSON array; the client throws `InvalidOperationException` out of `Analyze`), A-13 (missing required property), A-14 (unknown property), A-17 (event mismatch), A-18 (source-message mismatch), A-19 (confidence out of range), A-20 (unknown category), A-21 (timestamp without UTC marker).
* Dispatch: D-10 (candidate outside the roster), D-11 (caller-excluded person offered), D-12 (duplicate), D-13 (ranked and excluded), D-14 (submitted person missing from both lists), D-15, D-16, D-17, D-18, D-19 (rank gap, repeat, order, zero, not an integer), D-20 (event mismatch), D-25 (missing `candidates`), D-27 (empty reason), D-28 (success status with the wrong content type).
* **D-25 is a defect, not only a gap:** an answer without `candidates` makes `POST /api/incidents/{id}/dispatch-suggestion` return `500` instead of falling back.
* Requirement: validate against the published schema and the reconciliation rules in `check_fixtures.py`; treat a failure as `ai_invalid_response` (fallback, visible `contract_violation`).

### 3.4 W4 (M2): same-policy fallback

Failing policy cases (Runtime): P-01 (a stale, missing, inaccurate or future position must change order only; the fallback excludes stale positions), P-02 (a role without `first_aid` is ranked), P-04 (availability), P-05 (another event's staff), P-06 (closed incidents) and P-07 (an unsupported category must give nobody eligible; the fallback ranks everyone holding the category's role). P-03, P-08 and P-09 pass.
Requirement: the fallback, the AI advice reconciliation and assignment use one eligibility policy (medical role and `first_aid`, available, same event, open incident, fresh availability; location quality ranks only). Do not derive a distance from a zone centre.

### 3.5 W5 (M2): classify and surface failures

The client returns `null` for every failure, so the five outcomes, retry behaviour and persistent operator-visible state (`degraded`, `misconfigured`, `contract_violation`) cannot be observed or tested. Requirement: return a classified outcome and persist the visible state ([README](m2-consumer/README.md) obligations).

### 3.6 W6 to W9 (M2): authorization and isolation (Source; not executed)

| ID | Finding | Requirement |
|---|---|---|
| W6 | `CurrentUser.CanAccess` grants an administrator every existing event; dispatch advice and assignment use the global admin role only | Approved model B: event-scoped administration for advice, assignment and every event-bound route ([m2-handoff-security.md](m2-handoff-security.md), tests S-01 to S-10) |
| W7 | `AiAnalysisSuggested` is published to the whole event group; no route returns stored analyses | Publish and return an analysis only to readers of the original message (V-01 to V-08) |
| W8 | `Assign` rejects a stale position with `409 staff_unreachable` and checks neither role nor `first_aid` | Location quality must not remove a person; enforce role and `first_aid` with no override |
| W9 | Gateway keys are verified, but a key is not bound to an event: any provisioned key can address any event it names | Bind each gateway key to its event(s) for uplink and outbox |

### 3.7 W10 (M4): consumption (Source)

* The web console does not call the dispatch-suggestion route; it ranks locally (`rankCandidates`). To show AI advice, call the route and show the source label. The backend sets no CORS exposed headers, so a cross-origin browser cannot read `X-Sentra-Dispatch-Source` until `WithExposedHeaders` is configured (M2) or the label is carried in the body.
* Analyses arrive only through the live hub event; a reload shows none. Valid empty advice and unscored positions must stay visible as such.

## 4. Verified without change (Runtime)

* M3 contract on the real service: public health; bearer; event allowlist; the request shapes the actual client builds (message, incident, staff roster) are accepted; the answers pass the client's own checks and carry human review; confidence is nullable (schema conformance of the service itself is covered by its own acceptance suite).
* Valid empty advice for an unsupported category is returned as advice (label `ai`), not as an error.
* A stored message is preserved and published when the AI service is down (the message is saved and announced before analysis is queued).
* Manual incident reports and SOS from the gateway become incidents with the AI service unreachable (backend suite, where the AI address is unreachable for every test).

## 5. How to reproduce

From a checkout of `integration/i2` (the .NET SDK required by the backend is needed):

1. Scripted consumer acceptance (no AI service needed):
   `cp docs/contracts/m2-consumer/reproduction/ConsumerAcceptanceTests.cs backend/tests/Sentra.Tests/`, then in `backend/`:
   `dotnet test tests/Sentra.Tests --filter "FullyQualifiedName~ConsumerAcceptanceTests&Category!=Live"`.
   Expected as found: 86 pass, 44 fail. A failing test is a failing consumer requirement.
2. Live smoke: start the AI service as in [ai-integration.md](ai-integration.md) section 13 with `SENTRA_AI_EVENT_IDS=00000000-0000-0000-0000-000000000001` (the fictional demo event) and a temporary token, then
   `SENTRA_AI_LIVE_URL=http://127.0.0.1:8010 SENTRA_AI_LIVE_TOKEN=<the token> dotnet test tests/Sentra.Tests --filter "Category=Live"`.
3. Apply a proposal: from the repository root, `git apply docs/contracts/m2-consumer/reproduction/m2-ai-client-bearer.patch` (use `--ignore-whitespace` if the checkout converted line endings). The isolation patch is for `main`.

The test file uses the configuration key `Ai:Token`; rename it in the one test if the backend chooses another key.

## 6. Not verified

* Authorization (W6, W7), assignment (W8) and gateway identity (W9) were read, not executed.
* The browser flow (W10) was not run.
* The scripted tests exercise the client, the route and the fallback; they do not prove end-to-end operator behaviour.
* Saturation and timeout behaviour of the real service under the actual client were covered by the service's own live acceptance, not by this run.
* No operational data was used.

## 7. Next capability (selected): situation summary

The service already contains a deterministic, tested operational summary (`summarize` over an event snapshot, plus a bilingual briefing renderer). It needs no model. It is not exposed over HTTP and not consumed by M2 or M4.
Smallest safe integration, in order:

1. **M3:** an additive `POST /summary` operation (contract 0.3.0): request `event_id`, incidents (required), staff, crowd counts, predictions and duplicate suggestions (optional, each section reported as complete, partial, conflicting or unavailable), explicit `as_of`; response the structured summary and optional rendered briefing; same bearer, allowlist, limits and error model; no message text in the request.
2. **M2:** a read route `GET /api/events/{id}/situation-summary` for event-scoped administrators (W6), building the snapshot only from data the caller may read, and returning the AI result with the source and `as_of`; a failure returns a local counts-only summary, never an error that blocks the console.
3. **M4:** a panel that shows each section's state, labels crowd and prediction content as experimental, and never presents a summary as a safety assurance.

The internal what-if simulation duplicates the web console's own twin; integrating it requires one agreed scenario schema first. Crowd forecasts have a read route in the backend and no writer; they stay experimental and are not part of the next step.
