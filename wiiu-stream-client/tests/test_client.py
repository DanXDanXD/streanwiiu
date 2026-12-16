import os, random, sys, time, unittest, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from wiiu_stream_client import FrameAssembler, StreamClient
from mock_wiiu import MockWiiU, make_frames, datagrams_for
from PIL import Image
import io, struct


class LegacyAssembler:
    """Porte fiel da maquina de estados do ImageStreamer.java original."""
    def __init__(self, on_frame):
        self.on_frame, self.state, self.crashes, self.dropped = on_frame, "unknown", 0, 0
    def feed(self, d):
        if self.state == "unknown":
            if len(d) == 4: self.crc = struct.unpack(">I", d)[0]; self.state = "crc"
        elif self.state == "crc":
            if len(d) == 8:
                size = struct.unpack(">q", d)[0]
                if size <= 0 or size > 100 * 2**20: self.crashes += 1; self.state = "unknown"; return
                self.buf, self.rem, self.pos, self.state = bytearray(size), size, 0, "recv"
            else: self.state = "unknown"
        elif self.state == "recv":
            n = min(len(d), self.rem)
            self.buf[self.pos:self.pos + n] = d[:n]
            self.rem -= len(d); self.pos += len(d)
            if self.rem <= 0:
                if zlib.crc32(bytes(self.buf)) & 0xFFFFFFFF == self.crc: self.on_frame(bytes(self.buf))
                else: self.dropped += 1
                self.state = "unknown"


def run_trace(asm_cls, loss, frames, seed):
    rnd, got = random.Random(seed), []
    a = asm_cls(got.append)
    for jpeg in frames:
        for d in datagrams_for(jpeg):
            if rnd.random() >= loss: a.feed(d)
    return len(got), a


class AssemblerTests(unittest.TestCase):
    def test_loss_recovery_beats_original(self):
        frames = make_frames(200)
        print("\n  chunks/frame (media): %.1f" % (sum(len(list(datagrams_for(f))) for f in frames) / len(frames)))
        for loss in (0.0, 0.01, 0.05, 0.10):
            new, _ = run_trace(FrameAssembler, loss, frames, 3)
            old, a = run_trace(LegacyAssembler, loss, frames, 3)
            print("  perda %4.0f%%: novo=%3d/200  original=%3d/200" % (loss * 100, new, old))
            if loss == 0: self.assertEqual((new, old), (200, 200))
            else: self.assertGreaterEqual(new, old)
        new5, _ = run_trace(FrameAssembler, 0.05, frames, 3)
        old5, _ = run_trace(LegacyAssembler, 0.05, frames, 3)
        self.assertGreater(new5, old5 * 1.2)

    def test_never_emits_corrupt_frame(self):
        frames = make_frames(60); good = {zlib.crc32(f) & 0xFFFFFFFF for f in frames}
        rnd = random.Random(9); got = []; a = FrameAssembler(got.append)
        for jpeg in frames * 5:
            for d in datagrams_for(jpeg):
                r = rnd.random()
                if r < 0.05: continue                        # perda
                if r < 0.07: d = bytes(rnd.getrandbits(8) for _ in range(len(d)))  # corrompe
                a.feed(d)
        for g in got: self.assertIn(zlib.crc32(g) & 0xFFFFFFFF, good)

    def test_garbage_size_does_not_allocate(self):
        a = FrameAssembler(lambda j: None)
        a.feed(struct.pack(">I", 1)); a.feed(struct.pack(">Q", 2**62))
        self.assertEqual(a.state, "idle")

    def test_stalled_frame_times_out(self):
        a = FrameAssembler(lambda j: None); t = 100.0
        a.feed(struct.pack(">I", 1), now=t); a.feed(struct.pack(">Q", 5000), now=t)
        a.tick(now=t + 1.0); self.assertEqual(a.state, "idle")


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.mock = MockWiiU(loss=0.02).start()
        self.frames, self.events = [], []
        self.c = StreamClient("127.0.0.1", self.frames.append, lambda s, t: self.events.append(s))
        self.assertTrue(self.c.start())
    def tearDown(self):
        self.c.stop(); self.mock.stop()
    def wait(self, cond, t=10):
        end = time.time() + t
        while time.time() < end and not cond(): time.sleep(0.05)
        return cond()

    def test_stream_integrity_and_fps(self):
        self.assertTrue(self.wait(lambda: len(self.frames) >= 40))
        for j in self.frames:
            self.assertIn(zlib.crc32(j) & 0xFFFFFFFF, self.mock.sent_crcs)
            Image.open(io.BytesIO(j)).load()
        self.assertIn("connected", self.events)

    def test_reconnects_after_connection_drop(self):
        self.assertTrue(self.wait(lambda: len(self.frames) >= 10))
        n = len(self.frames); self.mock.drop_connection()
        self.assertTrue(self.wait(lambda: self.mock.connections >= 2, 12))
        self.assertTrue(self.wait(lambda: len(self.frames) >= n + 20, 12))
        self.assertIn("disconnected", self.events)

    def test_recovers_when_wiiu_stops_answering(self):
        """O cliente Java original trava para sempre aqui (sem timeout no recv)."""
        self.assertTrue(self.wait(lambda: len(self.frames) >= 10))
        self.mock.mute_pings = True
        self.assertTrue(self.wait(lambda: "disconnected" in self.events, 6))   # detecta em ~2s
        self.mock.mute_pings = False
        n = len(self.frames)
        self.assertTrue(self.wait(lambda: self.mock.connections >= 2, 12))
        self.assertTrue(self.wait(lambda: len(self.frames) >= n + 20, 12))

    def test_port_in_use_reports_error(self):
        ev = []
        c2 = StreamClient("127.0.0.1", lambda j: None, lambda s, t: ev.append(s))
        self.assertFalse(c2.start()); self.assertEqual(ev, ["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
