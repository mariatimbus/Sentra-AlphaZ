"""Frame reassembly and hub forwarding for the SENTRA BLE gateway (shared/protocols/ble-gateway.md).

No Bluetooth here, so it can be tested anywhere: python3 -m unittest test_frames.py
"""
import json
from datetime import datetime
import os
import time
import urllib.error
import urllib.request

HEADER = 4
TRANSFER_TIMEOUT_S = 30


class Reassembler:
    """Joins frames [transfer_id:u16][index:u8][count:u8][slice] into whole envelopes."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._parts = {}  # transfer_id -> (started, count, {index: bytes})

    def add(self, frame: bytes):
        """Returns the complete envelope bytes, or None while frames are missing. Raises ValueError on a bad frame."""
        self._drop_stale()
        if len(frame) < HEADER:
            raise ValueError("bad_frame")
        tid = int.from_bytes(frame[0:2], "big")
        index, count = frame[2], frame[3]
        if count == 0 or index >= count:
            raise ValueError("bad_frame")
        started, known_count, parts = self._parts.get(tid, (self._clock(), count, {}))
        if known_count != count:  # transfer id reused with another size: start over
            started, parts = self._clock(), {}
        parts[index] = frame[HEADER:]
        if len(parts) < count:
            self._parts[tid] = (started, count, parts)
            return None
        self._parts.pop(tid, None)
        return b"".join(parts[i] for i in range(count))

    def _drop_stale(self):
        now = self._clock()
        for tid in [t for t, (s, _, _) in self._parts.items() if now - s > TRANSFER_TIMEOUT_S]:
            del self._parts[tid]


def result(message_id, outcome, reason=None) -> bytes:
    return json.dumps({"message_id": message_id, "result": outcome, "reason": reason}).encode()


class HubForwarder:
    """Sends envelopes to the hub; keeps them in a file queue while the hub is unreachable."""

    def __init__(self, hub_url: str, gateway_id: str, queue_file: str, post=None):
        self.hub_url = hub_url.rstrip("/")
        self.gateway_id = gateway_id
        self.queue_file = queue_file
        self._post = post or self._http_post
        # message_ids this gateway carried up: the downlink skips them, the phone that sent them already has them
        self.carried_up = set()

    def forward(self, envelope: dict):
        """Returns (result, reason). Queues the envelope when the hub cannot be reached."""
        if len(self.carried_up) > 5000:
            self.carried_up.clear()
        self.carried_up.add(str(envelope.get("message_id", "")).lower())
        try:
            r = self._post([envelope])[0]
            return r["result"], r.get("reason")
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError):
            self._enqueue(envelope)
            return "queued", "hub_unreachable"

    def retry_queue(self):
        """Sends queued envelopes again; keeps the ones the hub still cannot take. Returns how many were delivered."""
        pending = self._load()
        if not pending:
            return 0
        try:
            self._post(pending)
        except (urllib.error.URLError, OSError, ValueError):
            return 0
        os.remove(self.queue_file)
        return len(pending)

    def _http_post(self, envelopes):
        body = json.dumps({"gateway_id": self.gateway_id, "envelopes": envelopes}).encode()
        req = urllib.request.Request(self.hub_url + "/api/gateway/envelopes", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())["results"]

    def _enqueue(self, envelope):
        with open(self.queue_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(envelope) + "\n")

    def _load(self):
        if not os.path.exists(self.queue_file):
            return []
        with open(self.queue_file, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]


# ---------------------------------------------------------------- downlink: hub -> gateway -> phones
DOWN_HEADER = 6  # [seq:u32][index:u8][count:u8]; count 0 = "done"
DOWN_LIMIT = 20  # envelopes per transfer; the done frame says when there is more, and the phone pulls again
MAX_VALUE = 512  # GATT caps an attribute value at 512 bytes; Android cuts longer notifications, whatever the MTU


def done_frame(cursor: int, after: int, more: bool) -> bytes:
    """[cursor:u32][0][0][after:u32][more:u8]: every live envelope in (after, cursor] was sent. A phone whose own cursor
    is below `after` missed some and must pull again; `more` = the gateway has envelopes past `cursor`."""
    return cursor.to_bytes(4, "big") + bytes([0, 0]) + after.to_bytes(4, "big") + bytes([1 if more else 0])


def downlink_frames(entries, after: int, chunk: int, now: float = None):
    """entries: [(seq, envelope_bytes[, expires_epoch])] oldest first. Frames for the live envelopes after `after`
    (at most DOWN_LIMIT), then a done frame. Expired envelopes are skipped: phones drop them anyway."""
    now = time.time() if now is None else now
    chunk = max(1, min(chunk, MAX_VALUE - DOWN_HEADER))  # MTU 517 would allow 514-byte frames: Android keeps 512
    live = [e for e in entries if e[0] > after and (len(e) < 3 or e[2] > now)]
    cursor = after
    frames = []
    for e in live[:DOWN_LIMIT]:
        seq, data = e[0], e[1]
        parts = [data[i:i + chunk] for i in range(0, len(data), chunk)] or [b""]
        cursor = seq
        if len(parts) > 255:
            continue  # too big for one transfer: skip it rather than block the queue
        frames += [seq.to_bytes(4, "big") + bytes([i, len(parts)]) + p for i, p in enumerate(parts)]
    if len(live) <= DOWN_LIMIT and entries and entries[-1][0] > cursor:
        cursor = entries[-1][0]  # only expired ones after the last live one: nothing left to send
    return frames + [done_frame(cursor, after, more=len(live) > DOWN_LIMIT)]


def _expires(envelope: dict) -> float:
    try:
        return datetime.fromisoformat(envelope["expires_at"].replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError, AttributeError):
        return float("inf")


class Outbox:
    """Long-polls GET /api/gateway/outbox (gateway.md, Downlink) and keeps the recent envelopes in memory."""

    def __init__(self, hub_url, key: bytes, key_id: str, event_id: str, keep=500):
        self.hub, self.key, self.key_id, self.event_id, self.keep = hub_url.rstrip("/"), key, key_id, event_id, keep
        self.entries = []  # [(seq, envelope_bytes)]
        self.cursor = 0

    def poll_once(self, wait=25):
        import base64, hashlib, hmac
        t = int(time.time())
        msg = f"GET\n/api/gateway/outbox\n{self.event_id}\n{self.cursor}\n{t}".encode()
        sig = base64.urlsafe_b64encode(hmac.new(self.key, msg, hashlib.sha256).digest()).decode().rstrip("=")
        req = urllib.request.Request(
            f"{self.hub}/api/gateway/outbox?event_id={self.event_id}&after={self.cursor}&wait={wait}",
            headers={"X-Gateway-Key-Id": self.key_id, "X-Gateway-Timestamp": str(t), "X-Gateway-Signature": sig})
        with urllib.request.urlopen(req, timeout=wait + 10) as r:
            body = json.loads(r.read())
        new = [(e["seq"], json.dumps(e["envelope"], separators=(",", ":")).encode(), _expires(e["envelope"]))
               for e in body["entries"]]
        if body.get("latest_seq", self.cursor) < self.cursor:  # hub database was reset
            self.entries, body["next_after"] = [], 0
        self.entries = (self.entries + new)[-self.keep:]
        self.cursor = body["next_after"]
        return new

    def hub_key_pem(self) -> str:
        """The hub's ECDSA public key (PEM); phones read it from the hub_key characteristic to verify downlink."""
        with urllib.request.urlopen(f"{self.hub}/api/gateway/hub-key", timeout=10) as r:
            return json.loads(r.read())["public_key_pem"]
