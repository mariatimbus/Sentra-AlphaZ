import json
import os
import tempfile
import unittest
import urllib.error

from frames import DOWN_LIMIT, done_frame, downlink_frames, HubForwarder, Reassembler


def frames(data: bytes, tid: int, size: int):
    chunks = [data[i:i + size] for i in range(0, len(data), size)]
    return [tid.to_bytes(2, "big") + bytes([i, len(chunks)]) + c for i, c in enumerate(chunks)]


class ReassemblerTest(unittest.TestCase):
    def test_joins_frames_in_any_order(self):
        data = ("{\"body\":\"" + "x" * 1200 + "\"}").encode()
        r = Reassembler()
        fs = frames(data, 7, 510)
        self.assertEqual(3, len(fs))
        self.assertIsNone(r.add(fs[2]))
        self.assertIsNone(r.add(fs[0]))
        self.assertEqual(data, r.add(fs[1]))

    def test_keeps_transfers_apart(self):
        r = Reassembler()
        a, b = frames(b"A" * 20, 1, 10), frames(b"B" * 20, 2, 10)
        self.assertIsNone(r.add(a[0]))
        self.assertIsNone(r.add(b[0]))
        self.assertEqual(b"B" * 20, r.add(b[1]))
        self.assertEqual(b"A" * 20, r.add(a[1]))

    def test_drops_stale_transfers(self):
        t = [0.0]
        r = Reassembler(clock=lambda: t[0])
        f = frames(b"Z" * 20, 3, 10)
        r.add(f[0])
        t[0] = 31
        self.assertIsNone(r.add(f[1]))  # first half was dropped

    def test_rejects_bad_frames(self):
        r = Reassembler()
        for bad in (b"\x00\x01", b"\x00\x01\x00\x00x", b"\x00\x01\x05\x02x"):
            with self.assertRaises(ValueError):
                r.add(bad)


class ForwarderTest(unittest.TestCase):
    def setUp(self):
        self.queue = os.path.join(tempfile.mkdtemp(), "queue.jsonl")

    def test_passes_hub_answer_through(self):
        f = HubForwarder("http://hub", "gw", self.queue, post=lambda e: [{"result": "rejected", "reason": "expired"}])
        self.assertEqual(("rejected", "expired"), f.forward({"message_id": "m"}))
        self.assertFalse(os.path.exists(self.queue))

    def test_queues_when_hub_down_and_retries(self):
        hub_up = [False]
        sent = []

        def post(envs):
            if not hub_up[0]:
                raise urllib.error.URLError("down")
            sent.extend(envs)
            return [{"result": "accepted", "reason": None} for _ in envs]

        f = HubForwarder("http://hub", "gw", self.queue, post=post)
        self.assertEqual(("queued", "hub_unreachable"), f.forward({"message_id": "m1"}))
        self.assertEqual(0, f.retry_queue())
        hub_up[0] = True
        self.assertEqual(1, f.retry_queue())
        self.assertEqual(["m1"], [e["message_id"] for e in sent])
        self.assertFalse(os.path.exists(self.queue))




class DownlinkFramesTest(unittest.TestCase):
    def test_splits_envelopes_after_cursor_and_ends_with_done(self):
        entries = [(1, b"old"), (2, b"abcdefg"), (3, b"xy")]
        frames = downlink_frames(entries, after=1, chunk=3)
        self.assertEqual(frames[0], (2).to_bytes(4, "big") + bytes([0, 3]) + b"abc")
        self.assertEqual(frames[2], (2).to_bytes(4, "big") + bytes([2, 3]) + b"g")
        self.assertEqual(frames[3], (3).to_bytes(4, "big") + bytes([0, 1]) + b"xy")
        self.assertEqual(frames[-1], done_frame(3, after=1, more=False))

    def test_nothing_new_is_just_done_with_same_cursor(self):
        self.assertEqual(downlink_frames([(1, b"a")], after=5, chunk=10), [done_frame(5, after=5, more=False)])

    def test_done_frame_says_where_the_batch_started_and_whether_there_is_more(self):
        entries = [(s, b"x") for s in range(1, 31)]
        frames = downlink_frames(entries, after=4, chunk=10)
        done = frames[-1]
        self.assertEqual(len(frames), DOWN_LIMIT + 1)
        self.assertEqual(int.from_bytes(done[0:4], "big"), 4 + DOWN_LIMIT)  # cursor: last one sent
        self.assertEqual(int.from_bytes(done[6:10], "big"), 4)  # covers (4, 24]
        self.assertEqual(done[10], 1)  # more after it: the phone pulls again
        rest = downlink_frames(entries, after=24, chunk=10)
        self.assertEqual(rest[-1], done_frame(30, after=24, more=False))

    def test_frames_never_exceed_the_512_byte_gatt_value_limit(self):
        # a phone at MTU 517 asks for 514 - 6: Android would cut the frame to 512 and the hub signature would fail
        data = bytes(range(256)) * 4
        frames = downlink_frames([(1, data)], after=0, chunk=508)
        self.assertTrue(all(len(f) <= 512 for f in frames))
        self.assertEqual(b"".join(f[6:] for f in frames[:-1]), data)

    def test_expired_envelopes_are_skipped_but_the_cursor_moves_past_them(self):
        entries = [(1, b"old", 100.0), (2, b"live", 300.0), (3, b"old2", 100.0)]
        frames = downlink_frames(entries, after=0, chunk=10, now=200.0)
        self.assertEqual(frames[0], (2).to_bytes(4, "big") + bytes([0, 1]) + b"live")
        self.assertEqual(frames[-1], done_frame(3, after=0, more=False))

if __name__ == "__main__":
    unittest.main()
