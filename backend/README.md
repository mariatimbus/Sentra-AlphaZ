# Backend · M / M2: SENTRA Edge Hub

ASP.NET Core (.NET 10) + EF Core + SQLite + SignalR. It runs on the hub laptop on the local network and needs no internet once it has started once (see Authentication).

[Original tasks](../docs/tasks/SENTRA_M2_Backend_Systems_Tasks.md) · [Contracts](../shared/contracts/) · [Gateway protocol](../shared/protocols/gateway.md) · [SignalR](../shared/protocols/signalr-events.md)

## Run

```bash
cd backend
export Supabase__Url=https://YOUR-PROJECT.supabase.co   # same project as apps/web/.env
dotnet run --project src/Sentra.Api                     # http://0.0.0.0:5080, health at /health (5000 is taken by macOS AirPlay)
# demo data (Beach, Please! zones + 16 SIMULATION staff):
ASPNETCORE_ENVIRONMENT=Demo dotnet run --project src/Sentra.Api
dotnet test                                             # 16 integration tests
```

The SQLite file is `src/Sentra.Api/bin/…/data/sentra.db`. Migrations apply at start. Change the location with `ConnectionStrings__Sentra="Data Source=/path/sentra.db"`.

If `dotnet` is missing: `curl -sSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel LTS`, then use `~/.dotnet/dotnet`.

## Configuration (environment variables or `appsettings.Local.json`, which git ignores)

| Key | Meaning |
|---|---|
| `Supabase__Url` | Supabase project URL. Tokens are checked against its public keys. The keys are cached in `data/supabase-jwks.json`, so validation keeps working offline. |
| `Supabase__JwtSecret` | Only for old projects that still sign with HS256, and for tests. |
| `Gateway__Keys__<id>` | base64 key per gateway phone (`openssl rand -base64 32`). |
| `Gateway__KeyEvents__<id>` | Event id(s), comma-separated, that this key may address. A key without a binding addresses no event. |
| `Ai__BaseUrl`, `Ai__Token`, `Ai__TimeoutSeconds` | M3's service (default `http://127.0.0.1:8010`, loopback only; 3 s) and its bearer token, server-side only. When it is down or its answer is invalid, the same-policy fallback takes over and `/api/ai/status` shows why. |
| `Escalation__TickSeconds` | How often the escalation engine runs (5 s). The timers themselves are set per event. |
| `Cors__Origins__0` | Web console origin. |

## Authentication and roles (M2-05)

The web console logs in with Supabase (email + NFC wristband) and sends the access token as `Authorization: Bearer …`.

The role comes from the `app_role` claim. To get it into the token, enable the hook from `apps/web/supabase/schema.sql`: Supabase → Authentication → Hooks → Custom Access Token → `public.custom_access_token_hook`. Without the hook, everyone counts as a volunteer.

- **admin**: everything, including assign, resolve, cancel, dispatch proposal, CSV import, audit, analytics, event timers.
- **volunteer**: only events where they are staff. They can report as themselves, accept or decline their own assignment, set their own incident to `in_progress` or `escalated`, and write in the channels of their department.

An account becomes staff through its email: a CSV import sets the email, and the first request links the account automatically. In Demo mode only, the first admin without a staff record is linked to the demo supervisor (Ana Z.), so the web console can post and report right away.

## API (snake_case, UTC `Z`, UUIDs; errors `{code, message}`)

| | |
|---|---|
| `GET /health` | public |
| `GET /api/events`, `GET /api/events/{id}`, `POST /api/events` (admin), `PATCH /api/events/{id}/config` (admin) | event, zones, visible channels, timers |
| `GET/POST /api/incidents`, `GET /api/incidents/{id}` | the incident id is the dedupe key |
| `POST /api/incidents/{id}/assign` (admin) · `/acknowledge` · `/status` | `request_id` = idempotency, `expected_version` → 409 on conflict |
| `POST /api/incidents/{id}/dispatch-suggestion` (admin) | AI or rules proposal. Header `X-Sentra-Dispatch-Source`. Never applied automatically. |
| `GET /api/incidents/{id}/timeline` · `/replay?at=…Z` | black box: the audit trail, and the state at any moment |
| `GET /api/staff`, `GET /api/me`, `POST /api/staff/{id}/status`, `/location`, `POST /api/staff/import` (admin, CSV) | |
| `GET /api/channels`, `GET /api/channels/{id}/messages`, `GET /api/messages/direct`, `POST /api/messages` | |
| `GET /api/crowd/forecasts` | |
| `POST /api/gateway/envelopes` | BLE gateway, HMAC per envelope ([protocol](../shared/protocols/gateway.md)) |
| `GET /api/audit`, `GET /api/analytics` (admin) | |
| SignalR `/hubs/operations?event_id=…&access_token=…` | `IncidentCreated`, `IncidentUpdated`, `StaffUpdated`, `MessageReceived`, `AiAnalysisSuggested` |

## Incident state machine (M2-09)

```
reported   → reviewed | assigned | escalated | resolved | cancelled
reviewed   → assigned | escalated | resolved | cancelled
assigned   → acknowledged | reviewed | escalated | resolved | cancelled      (acknowledged only via /acknowledge)
acknowledged → in_progress | reviewed | escalated | resolved | cancelled
in_progress → resolved | escalated | reviewed
escalated  → reviewed | assigned | in_progress | resolved | cancelled
resolved   → reviewed (reopen)          cancelled → —
```

- **resolved** is always a human decision by an admin, with a reason, from any open status (handled on the spot, false alarm, or after the responder's work). Nothing automatic resolves an incident. The assignee is released.
- **Assignment** refuses a responder who is busy, offline or off duty, whose position is older than `stale_location_seconds`, or who already holds another open incident.
- **Escalation engine** (M2-11): unacknowledged critical incidents escalate after 180 s, urgent ones after 600 s, and an assignment without acceptance after 120 s. All three timers are configurable per event.
- **Audit**: every change records who did it, when, why, and a snapshot of the entity.

## Status of the M2 tasks

- **Done:** M2-01 … M2-16 (P0), M2-17 black box, M2-18 analytics, M2-19 idempotency + versions + late positions, M2-20 CSV import, M2-22 per-event isolation.
- **Not done:** M2-21 PostgreSQL cloud sync. It is optional (P2), and the critical flow is local by design.

## Limits

- The demo data is synthetic. Nothing is measured.
- Analytics shows only what can be computed from the audit trail, and marks the rest as missing.
- The hub does not check the wristband step itself (the web gate does). For a server-side check, a `wristband_verified` claim can be added to the hook.
- A gateway key is not bound to a sender yet.
- A Supabase account is needed for the first login while online. After that the token lasts until it expires (1 h by default, renewed while there is internet).
