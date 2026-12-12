"""Frame reassembly and hub forwarding for the SENTRA BLE gateway (shared/protocols/ble-gateway.md).

No Bluetooth here, so it can be tested anywhere: python3 -m unittest test_frames.py
"""
import json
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
