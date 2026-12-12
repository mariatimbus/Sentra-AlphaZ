import base64
import hashlib
import hmac
import os
import tempfile
import unittest

from downlink import DownlinkBuffer, HubDownlink, downlink_record, pull_once, split
from frames import Reassembler


def env(mid, typ="assignment"):
    return {"message_id": mid, "type": typ, "payload": "{}"}


class SplitTest(unittest.TestCase):
    def test_frames_reassemble_with_the_uplink_reassembler(self):
        data = downlink_record(17, {"message_id": "m", "payload": "x" * 900})
        frames = split(data, 0x1234, 180)
        self.assertTrue(all(len(f) <= 180 for f in frames))
        r = Reassembler()
        out = None
        for f in frames:
            out = r.add(f)
        self.assertEqual(data, out)


class BufferTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "downlink.jsonl")

    def test_keeps_order_skips_old_and_survives_restart(self):
        b = DownlinkBuffer(self.path)
        self.assertTrue(b.add(1, env("a")))
        self.assertTrue(b.add(2, env("b")))
        self.assertFalse(b.add(2, env("b")))
        self.assertEqual(["b"], [e["message_id"] for _, e in b.after(1)])
        again = DownlinkBuffer(self.path)
        self.assertEqual(2, again.cursor)
        self.assertEqual([1, 2], [s for s, _ in again.after(0)])

    def test_is_bounded(self):
        b = DownlinkBuffer(self.path, limit=3)
        for i in range(1, 6):
            b.add(i, env(str(i)))
        self.assertEqual([3, 4, 5], [s for s, _ in b.after(0)])
        self.assertEqual([3, 4, 5], [s for s, _ in DownlinkBuffer(self.path, limit=3).after(0)])


class PullTest(unittest.TestCase):
    def setUp(self):
        self.buffer = DownlinkBuffer(os.path.join(tempfile.mkdtemp(), "downlink.jsonl"))
        self.answers = []
        self.seen_urls = []

        def fetch(url, headers, timeout):
            self.seen_urls.append(url)
            return self.answers.pop(0)

        self.hub = HubDownlink("http://hub", "ev", "pi1", b"k" * 32, fetch=fetch, clock=lambda: 1_700_000_000)

    def test_request_signature_matches_hub_canonical_form(self):
        h = self.hub.headers(5)
        canonical = "GET\n/api/gateway/outbox\nev\n5\n1700000000"
        expected = base64.urlsafe_b64encode(hmac.new(b"k" * 32, canonical.encode(), hashlib.sha256).digest()).decode().rstrip("=")
        self.assertEqual({"X-Gateway-Key-Id": "pi1", "X-Gateway-Timestamp": "1700000000", "X-Gateway-Signature": expected}, h)

    def test_new_entries_advance_the_cursor_and_skip_what_this_gateway_carried_up(self):
        self.answers.append({"entries": [{"seq": 1, "envelope": env("A")}, {"seq": 2, "envelope": env("mine", "message")}],
                             "next_after": 2, "latest_seq": 2})
        fresh = pull_once(self.hub, self.buffer, carried_up=frozenset({"mine"}))
        self.assertEqual([1], [s for s, _ in fresh])
        self.assertEqual(2, self.buffer.cursor)
        self.assertIn("after=0", self.seen_urls[0])

    def test_hub_reset_restarts_from_zero(self):
        self.buffer.add(9, env("old"))
        self.answers.append({"entries": [], "next_after": 9, "latest_seq": 3})
        self.assertEqual([], pull_once(self.hub, self.buffer))
        self.assertEqual(0, self.buffer.cursor)


if __name__ == "__main__":
    unittest.main()
