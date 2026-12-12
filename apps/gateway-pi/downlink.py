"""Downlink for the SENTRA BLE gateway: hub --LAN--> this gateway --BLE--> phones.

Hub side: shared/protocols/gateway.md, "Downlink" (long-poll GET /api/gateway/outbox, HMAC-signed request).
Phone side: shared/protocols/ble-gateway.md, characteristics `downlink`, `sync` and `hub_key`.
No Bluetooth here, so it can be tested anywhere: python3 -m unittest test_downlink.py
"""
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request

HEADER = 4


def split(data: bytes, transfer_id: int, size: int):
    """Frames [transfer_id:u16][index:u8][count:u8][slice], the same framing the phone uses for uplink."""
    body = size - HEADER
    chunks = [data[i:i + body] for i in range(0, len(data), body)] or [b""]
    if len(chunks) > 255:
        raise ValueError("too_large")
    tid = transfer_id & 0xFFFF
    return [tid.to_bytes(2, "big") + bytes([i, len(chunks)]) + c for i, c in enumerate(chunks)]


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


class DownlinkBuffer:
    """Recent downlink entries, kept so a phone that was out of range can ask for everything after its last seq.

    Persisted as JSON lines next to the script, so a gateway restart neither loses entries nor its hub cursor.
    """

    def __init__(self, path: str, limit: int = 500):
        self.path = path
        self.limit = limit
        self.entries = []  # [(seq, envelope_dict)], ascending seq
        self.cursor = 0    # last seq read from the hub
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        row = json.loads(line)
                        self.entries.append((row["seq"], row["envelope"]))
            if self.entries:
                self.cursor = self.entries[-1][0]

    def add(self, seq: int, envelope: dict):
        if self.entries and seq <= self.entries[-1][0]:
            return False  # already have it
        self.entries.append((seq, envelope))
        self.cursor = max(self.cursor, seq)
        if len(self.entries) > self.limit:
            self.entries = self.entries[-self.limit:]
            self._rewrite()
        else:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"seq": seq, "envelope": envelope}) + "\n")
        return True

    def after(self, seq: int):
        return [(s, e) for s, e in self.entries if s > seq]

    def reset(self):
        """The hub database was reset (its latest_seq is below our cursor): start again from 0."""
        self.entries, self.cursor = [], 0
        self._rewrite()

    def _rewrite(self):
        with open(self.path, "w", encoding="utf-8") as f:
            for s, e in self.entries:
                f.write(json.dumps({"seq": s, "envelope": e}) + "\n")


class HubDownlink:
    """Long-polls the hub outbox with the gateway's own key (HMAC over method, path, event, cursor, timestamp)."""

    def __init__(self, hub_url: str, event_id: str, key_id: str, key: bytes, fetch=None, clock=time.time):
        self.hub_url = hub_url.rstrip("/")
        self.event_id = event_id
        self.key_id = key_id
        self.key = key
        self._fetch = fetch or self._http_get
        self._clock = clock

    def headers(self, after: int):
        t = int(self._clock())
        canonical = f"GET\n/api/gateway/outbox\n{self.event_id}\n{after}\n{t}"
        sig = b64url(hmac.new(self.key, canonical.encode(), hashlib.sha256).digest())
        return {"X-Gateway-Key-Id": self.key_id, "X-Gateway-Timestamp": str(t), "X-Gateway-Signature": sig}

    def poll(self, after: int, wait: int = 25):
        """Returns (entries, next_after, latest_seq). Raises on network or auth errors."""
        url = f"{self.hub_url}/api/gateway/outbox?event_id={self.event_id}&after={after}&wait={wait}"
        body = self._fetch(url, self.headers(after), wait + 10)
        return body.get("entries", []), body.get("next_after", after), body.get("latest_seq", after)

    def hub_key_pem(self) -> str:
        return self._fetch(f"{self.hub_url}/api/gateway/hub-key", {}, 10)["public_key_pem"]

    @staticmethod
    def _http_get(url, headers, timeout):
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())


def pull_once(downlink: HubDownlink, buffer: DownlinkBuffer, carried_up=frozenset(), wait: int = 25):
    """One long-poll round. Returns the new (seq, envelope) entries to broadcast, oldest first.

    Skips envelopes this gateway carried up itself: the phone that sent them already has them.
    """
    entries, next_after, latest = downlink.poll(buffer.cursor, wait)
    if latest < buffer.cursor:
        buffer.reset()
        return []
    fresh = []
    for e in entries:
        env = e["envelope"]
        if buffer.add(e["seq"], env) and str(env.get("message_id", "")).lower() not in carried_up:
            fresh.append((e["seq"], env))
    buffer.cursor = max(buffer.cursor, next_after)
    return fresh


def downlink_record(seq: int, envelope: dict) -> bytes:
    """What goes over BLE on `downlink`: {"seq", "envelope"} as UTF-8 JSON, then framed."""
    return json.dumps({"seq": seq, "envelope": envelope}, separators=(",", ":")).encode()
