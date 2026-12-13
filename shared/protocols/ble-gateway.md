# Phone → gateway over BLE — v0.1 (implemented in `apps/mobile` and `apps/gateway-pi`)

The phone hands envelopes to the gateway (Raspberry Pi) over Bluetooth Low Energy. The gateway forwards them to the hub as described in [gateway.md](gateway.md). The envelope JSON is exactly the one in `gateway.md`, already signed by the phone: the gateway never changes or re-signs it.

## Roles

- Gateway: GATT **server** (peripheral). It advertises the service UUID below.
- Phone: GATT **client** (central). It scans for the service UUID, connects, asks for MTU 517 and subscribes to `result`.

## UUIDs

| | UUID | Properties |
|---|---|---|
| Service | `39530001-996d-4089-838b-bbf647d690c1` | |
| `inbox` | `39530002-996d-4089-838b-bbf647d690c1` | write (with response) |
| `result` | `39530003-996d-4089-838b-bbf647d690c1` | notify |
| `downlink` | `39530004-996d-4089-838b-bbf647d690c1` | write, notify |

## Frames written to `inbox`

An envelope is UTF-8 JSON, usually 700–1000 bytes, so it is sent in frames:

| Bytes | Field |
|---|---|
| 0–1 | `transfer_id`, uint16 big-endian, new for every envelope sent by this phone |
| 2 | `index`, 0-based |
| 3 | `count`, total frames (1–255) |
| 4… | the next slice of the envelope bytes |

Frame size is the negotiated MTU minus 3. The gateway joins the slices of one `transfer_id` in index order once it has all `count` of them, and drops incomplete transfers after 30 s. The GATT server library does not say which phone wrote a frame, so each phone starts its `transfer_id` at a random value to avoid collisions.

## Notification on `result`

One UTF-8 JSON object per envelope:

```json
{"message_id": "…", "result": "accepted" | "duplicate" | "rejected" | "queued", "reason": null | "…"}
```

- `accepted`, `duplicate`, `rejected`: the hub's answer, passed through.
- `queued`: the hub is unreachable, so the gateway stored the envelope and will retry (store-and-forward).
- `rejected` with reason `bad_frame` or `bad_json`: the gateway could not read what it received.

The phone marks its message `relayed` on `accepted`, `duplicate` or `queued`, and `failed` on `rejected`. It sends again later if no notification arrives within 10 s. Duplicates are harmless: the hub deduplicates on `(event_id, message_id)`.

## Downlink: hub → gateway → phone

The gateway long-polls `GET /api/gateway/outbox` ([gateway.md](gateway.md)) and keeps the recent envelopes in memory (needs `--key`, the gateway's HMAC key file).

The phone keeps one connection open, subscribes to `result` and `downlink`, then writes `[after:u32][chunk:u16]` to `downlink` (`after` = last seq it has, `chunk` = MTU − 3). The gateway notifies, on `downlink`, frames `[seq:u32][index:u8][count:u8][slice]` for every live (not expired) envelope after `after` (at most 20), then a done frame `[seq:u32][0][0][from:u32][more:u8]`: every live envelope in (`from`, `seq`] was sent, and `more` = 1 when the gateway has more after `seq`. From then on, new envelopes are pushed as soon as the hub has them, followed by a done frame. Uplink sends go over the same connection.

The done frame is the phone's acknowledgement point. The phone moves its cursor to `seq` only when `from` ≤ its cursor (no gap: a push can start after messages this phone never got) and every envelope in the batch was stored or dropped for good (bad hub signature, expired, not for it). Otherwise, and whenever `more` is 1, it writes a new request from its cursor. An envelope that arrived incomplete, or before the phone had the hub key, is asked for again; one that keeps arriving broken is skipped after 3 tries. Old gateways send a 6-byte done frame; phones then treat the batch as starting at their cursor.

The phone keeps `message` envelopes for a channel or for itself and drops duplicates by `message_id`. Not yet: the phone does not verify the hub's ECDSA signature.

## Limits and open points

- Android needs the app in the foreground and a physical phone; the emulator has no Bluetooth.
- No pairing or BLE-level encryption yet: authenticity comes from the envelope's HMAC.
- One gateway at a time; phone-to-phone relaying (M1-05) is a separate step.
