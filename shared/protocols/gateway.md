# Gateway ↔ hub — v0.2 (implemented in `backend/`)

The gateway phone forwards what it received over BLE to the hub on the local network:

`POST /api/gateway/envelopes` with `{ "gateway_id": "…", "envelopes": [ … ] }` (at most 200 per call).

There is no user token on this call. Each envelope is authenticated on its own with HMAC-SHA256 and a per-device key.

## Envelope

| Field | Type | Note |
|---|---|---|
| protocol_version | int | `1` |
| message_id | uuid | stable across every hop; dedupe key together with event_id |
| event_id | uuid | |
| sender_id | uuid | staff id of the phone's owner |
| recipient_id / channel_id | uuid or null | exactly one for `message`, otherwise both null |
| type | string | `message`, `incident_report`, `sos`, `status`, `location`, `ack` |
| priority | string | `critical`, `urgent`, `normal`, `low` |
| created_at, expires_at | string | UTC ending in `Z`, kept exactly as sent |
| hop_limit | int | relays decrement it, so it is **not** covered by the MAC |
| payload | string | JSON text, kept exactly as sent (see below) |
| key_id | string | which device key signed it |
| authentication_tag | string | base64url, no padding, of `HMAC-SHA256(key, canonical)` |

`canonical` is these fields joined with `\n`: protocol_version, message_id, event_id, sender_id, recipient_id or empty, channel_id or empty, type, priority, created_at, expires_at, payload. UUIDs are lowercase with hyphens.

## Payloads (JSON text inside `payload`)

- `message`: `{"body": "…"}` (1–2000 characters)
- `incident_report`: `{"incident_id"?: uuid, "category": "medical", "description": "…", "location"?: location}`. Without `incident_id` the hub derives a stable id from message_id, so a report that arrives twice by two paths is still one incident.
- `sos`: `{"description"?: "…", "location"?: location}`. Priority becomes critical. Without a location, the sender's last known one is used.
- `status`: `{"status": "available"}` (staff status)
- `location`: `{"location": location}`. Ignored if it is older than the position the hub already has.
- `ack`: `{"message_id": uuid}`. Marks a direct message `delivered` only when the ACK comes from its recipient. A relay's ACK is ignored.
- `incident_ack`: `{"incident_id": uuid, "accepted": bool, "reason"?: "…", "expected_version": int}`. The assigned responder accepts or declines from the phone. Same rules as `POST /api/incidents/{id}/acknowledge`: only the assignee, a reason to decline, version check. Rejections carry the error code as reason (`forbidden`, `invalid_transition`, `version_conflict`…).

## Hub order of checks

1. Key known, then tag valid (constant-time comparison).
2. Protocol version.
3. Already seen (event_id, message_id)? Answer `duplicate` and do nothing.
4. Timestamps valid, not expired, not more than 5 minutes in the future.
5. Event and sender exist.
6. Process the envelope.

The answer is per envelope: `{"message_id", "result": "accepted" | "duplicate" | "rejected", "reason"}`.

## Downlink: hub → gateway → phones

The gateway long-polls the hub for envelopes to broadcast over BLE:

`GET /api/gateway/outbox?event_id=…&after=<seq>&wait=<0–30 s, default 25>`

Headers, with the gateway's own key (the same one it uses for uplink):

| Header | Value |
|---|---|
| `X-Gateway-Key-Id` | key id |
| `X-Gateway-Timestamp` | Unix seconds, within 5 minutes of the hub clock |
| `X-Gateway-Signature` | base64url, no padding, of `HMAC-SHA256(key, "GET\n/api/gateway/outbox\n<event_id>\n<after>\n<timestamp>")` |

Answer: `{"entries": [{"seq": 17, "envelope": {…}}], "next_after": 17, "latest_seq": 17}`, at most 100 per call, oldest first, expired entries skipped. With nothing new the hub holds the request open for `wait` seconds and answers as soon as something is queued. The gateway stores `next_after` and sends it as `after` next time, so a restart resumes where it stopped. If `latest_seq` is below the gateway's cursor, the hub database was reset: the gateway starts again from 0. Every gateway reads every entry; phones drop duplicates by `message_id`. A gateway skips envelopes it carried up itself.

Downlink envelopes have the uplink shape and canonical form, with `key_id: "hub"` and `authentication_tag` = base64url DER **ECDSA P-256 / SHA-256** signature by the hub. Phones verify with the public key from `GET /api/gateway/hub-key` (fetch it before the event, keep it on the phone). Phones cannot sign as the hub.

| type | when | recipient | payload |
|---|---|---|---|
| `message` | any message, from the console or from a phone behind any gateway | its recipient or channel | `{"body"}` |
| `assignment` | an incident is assigned | the assignee | `{"incident_id", "version", "status", "category", "description", "zone_id", "latitude", "longitude"}` |
| `incident_update` | every later change of an incident someone was assigned to, including the one that releases them | the (last) assignee | `{"incident_id", "version", "status", "still_assigned"}` |

`sender_id` is `00000000-0000-0000-0000-000000000000` for hub-generated envelopes. Messages written in the console are `relayed` once the hub has them (in the console, `queued` means not yet at the hub) and become `delivered` on the recipient's `ack`.

The hub key is kept in `data/hub-signing-key.pem` next to the binary (or `Gateway:HubSigningKeyFile`); back it up with the database, because phones trust that key.

## Keys

Keys are configured on the hub as `Gateway:Keys:<key_id>`: base64 of at least 32 random bytes, kept in an environment variable or `appsettings.Local.json`, never in git. Generate one with `openssl rand -base64 32`.

On Android, store the key in the Keystore.

## Open for R + M

- The hub does not yet bind a key to a sender: any valid device key may relay for any sender.
- Replay protection relies on message_id plus expiry. A per-device counter would be stronger.
- Binary BLE framing is separate from this JSON format: the gateway rebuilds the JSON form before sending.
- Uplink `message` does not yet apply channel rules (announcements admin-only, department channels): a phone can post where the console would refuse.
- Downlink goes to every gateway. Routing by the gateway that last heard the recipient would cut BLE traffic.
