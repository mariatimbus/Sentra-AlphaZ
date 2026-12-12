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

## Limits and open points

- Android needs the app in the foreground and a physical phone; the emulator has no Bluetooth.
- No pairing or BLE-level encryption yet: authenticity comes from the envelope's HMAC.
- One gateway at a time; phone-to-phone relaying (M1-05) is a separate step.
