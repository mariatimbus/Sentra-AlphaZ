# Gateway → hub — v0.1 (implemented in `backend/`)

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

## Hub order of checks

1. Key known, then tag valid (constant-time comparison).
2. Protocol version.
3. Already seen (event_id, message_id)? Answer `duplicate` and do nothing.
4. Timestamps valid, not expired, not more than 5 minutes in the future.
5. Event and sender exist.
6. Process the envelope.

The answer is per envelope: `{"message_id", "result": "accepted" | "duplicate" | "rejected", "reason"}`.

## Keys

Keys are configured on the hub as `Gateway:Keys:<key_id>`: base64 of at least 32 random bytes, kept in an environment variable or `appsettings.Local.json`, never in git. Generate one with `openssl rand -base64 32`.

On Android, store the key in the Keystore.

## Open for R + M

- The hub does not yet bind a key to a sender: any valid device key may relay for any sender.
- Replay protection relies on message_id plus expiry. A per-device counter would be stronger.
- Binary BLE framing is separate from this JSON format: the gateway rebuilds the JSON form before sending.
