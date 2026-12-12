# SENTRA final integration status (edge backend, AI service, web console)

Audience: the SENTRA team preparing the demo. This document states what is implemented and verified, what is not, and what to configure. It does not claim
operational readiness: it describes a demonstrable integrated product with explicit limits.

## 1. What changed in the edge backend (M2) and the web console (M4)

| Area | Behaviour now |
|---|---|
| AI address and credential | Default `http://127.0.0.1:8010`; a non-loopback `Ai:BaseUrl` is refused at startup. `Ai:Token` (environment `Ai__Token`) is sent as the bearer and stays on the server. |
| Response validation | Every AI answer is validated before use (analysis, dispatch, summary): content type, no unknown or missing fields, identities, vocabularies, `requires_human_review`, roster membership, no duplicates, ranks 1..n, everybody accounted for. A candidate the approved policy would not rank rejects the whole answer. |
| Failure classification | `GET /api/ai/status` reports `ok`, `degraded` (transient), `misconfigured` (4xx, probed at most every 30 s) or `contract_violation`. The state is in memory and is reset by a restart. |
| Dispatch advice | One eligibility policy for AI advice, fallback and assignment. Medical incidents: role `medical_responder` and qualification `first_aid`, status `available`, same event, open incident; no override. Other categories have no approved policy: nobody is ranked and every person is listed with `POLICY_UNDEFINED`. Position age and quality only order candidates; a distance appears only between usable coordinates. A valid empty AI answer stays AI advice. `X-Sentra-Dispatch-Source` (`ai` or `fallback_rules`) and `X-Sentra-Ai-State` are exposed to browsers. |
| Assignment | A human assigns through `/assign`; advice never assigns. Medical assignment needs the role and `first_aid`; a stale position no longer blocks it. |
| Authorization (model B) | A platform administrator gets no event data from the role alone. Event administration requires a staff record in that event with the role supervisor, commander or administrator. Applies to incident, staff, channel, audit, analytics, event configuration, advice, assignment and the hub. Platform operations (create event, import staff) remain platform-level. |
| Simulation isolation | `Sentra:Demo` and `Sentra:SimulationTokenSecret` are refused at startup unless the environment is Development or Demo. A live deployment uses Production and sets neither. |
| Analyses | Delivered only to the readers of the original message (channel members, or the sender and recipient of a direct message). `GET /api/analyses?event_id=` returns stored analyses the caller may read now. |
| Gateway keys | `Gateway:KeyEvents:<keyId>` lists the event(s) a key may address (uplink and outbox). A key without a binding addresses nothing. |
| Situation summary | `POST /api/ai/summary?event_id=` (event administrators): the backend builds a snapshot of ids and enumerations from its own records and calls M3 `POST /summary`. The Insights panel shows it labelled advisory; a failure is shown as unavailable. |
| Web console | In live mode the dispatch panel shows the hub's advice with its source label, keeps valid empty advice empty, shows "unavailable" when advice cannot be loaded, and loads stored analyses after a reload. The simulation mode keeps its local ranking. |

Manual incident reporting, SOS and messages do not call the AI service and work while it is down; the original message is stored before any analysis.

## 2. Status of the six AI operations

`GET /health`, `POST /analyze`, `POST /dispatch` and `POST /summary` are consumed by the edge backend. `POST /simulate` and `POST /crowd` are working and tested on the
AI side (contract 0.3.0) and are **not** connected: the web twin still computes scenarios locally and crowd forecasts have no writer. See
[advanced-integration-handoff.md](advanced-integration-handoff.md) for the mapping and the labels to use.

## 3. Work orders W1 to W10

| Id | Status |
|---|---|
| W1 bearer and loopback address | Done |
| W2 simulation isolation | Done (startup guard and tests) |
| W3 response validation | Done for analysis, dispatch and summary |
| W4 same-policy fallback | Done |
| W5 failure classification and visible state | Done; state is in memory, transient failures are not retried within a request |
| W6 event-scoped administration | Done; event grants are staff records (CSV import by email links an account; in Demo the first administrator is linked to the demo supervisor) |
| W7 restricted-channel analysis visibility | Done for delivery and backfill; only channel messages are analysed |
| W8 assignment alignment | Done for medical incidents; no policy exists for other categories, none is invented; declines of the same incident and status freshness are not checked (no status timestamp exists) |
| W9 gateway key to event binding | Done |
| W10 console consumption | Done for dispatch advice, analyses and the summary; twin and crowd panels not connected |

## 4. Configuration for a live hub

| Setting | Value |
|---|---|
| `ASPNETCORE_ENVIRONMENT` | `Production` for a real event; `Demo` only for the simulation |
| `Sentra__Demo`, `Sentra__SimulationTokenSecret` | unset in Production |
| `Ai__BaseUrl`, `Ai__Token` | `http://127.0.0.1:8010` and the token also set as `SENTRA_AI_TOKEN` on the AI service |
| AI service | `SENTRA_AI_PILOT=1`, `SENTRA_AI_MODE=rules`, `SENTRA_AI_HOST=127.0.0.1`, `SENTRA_AI_PORT=8010`, `SENTRA_AI_EVENT_IDS=<event id>`, `SENTRA_AI_TOKEN` |
| `Gateway__Keys__<id>`, `Gateway__KeyEvents__<id>` | the key and the event it may address |
| `Cors__Origins__0` | the origin that serves the console (for example the Vercel URL) |

The AI service is never exposed to the internet. A console hosted on Vercel can only use live mode if `VITE_API_URL` points to a hub URL that browsers can reach over HTTPS
(for example a tunnel to the hub). Without `VITE_API_URL` the console runs its built-in simulation and labels it as such. Set `VITE_SUPABASE_URL` and
`VITE_SUPABASE_ANON_KEY` for real logins.

## 5. Verification performed

| Check | Result |
|---|---|
| Edge backend build and tests | 55 passed (26 existing, 8 simulation isolation, 21 new integration tests) |
| Web build, type check and tests | build succeeded, 20 passed |
| Shared contract validation | passed |
| AI contract and consumer suites | 295 passed |
| Real run: AI service in strict pilot on loopback and the edge backend with an isolated database | 23 of 23 checks: authenticated calls, message analysis (positive and negative), medical advice from the AI service, valid empty advice without fallback, human-confirmed assignment, policy refusal, summary, AI stopped (labelled fallback, manual report and SOS unaffected), cross-event refusal, no credential in logs |
| Gateway unit tests | 12 passed |

Not verified here: the Android application tests (no JDK or Android SDK on the verification machine), the physical BLE relay with three devices, and the Vercel
deployment itself.

## 6. Manual demo checklist for the physical and deployed parts

1. Start the AI service in strict pilot mode (section 4), then the hub in `Demo`. Open the console and confirm incidents load (live mode).
2. Report a medical incident from the console, open it and read the advice banner: source "AI service". Stop the AI service and reopen it: the banner must say fallback rules, not AI output.
3. Send an SOS from a phone while the AI service is stopped: it must appear in the console.
4. BLE: put phone A (originator), phone B (relay) and the gateway phone or Pi out of direct range of A; send a message from A; confirm it arrives through B at the hub. Record the result. This test has not been run by the verification agent.
5. Deployed console: confirm `VITE_API_URL` points to a reachable HTTPS hub and the hub allows the console origin; confirm the deployed commit equals the final `develop` revision.
