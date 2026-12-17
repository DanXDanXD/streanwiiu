import os, random, sys, time, unittest, zlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from wiiu_stream_client import FrameAssembler, StreamClient, parse_diag, diag_rates, diag_hint, diag_text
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
        self.c = StreamClient("127.0.0.1", self.frames.append,
                              lambda s, t: self.events.append(s), pong_timeout=2.0)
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

    def test_tolerates_slow_plugin_without_disconnecting(self):
        """Jogo pesado: plugin demora 3 s para responder. Com timeout de 6 s nao pode cair."""
        self.c.stop()
        self.mock.pong_delay = 3.0
        self.events.clear()
        self.c = StreamClient("127.0.0.1", self.frames.append,
                              lambda s, t: self.events.append(s), pong_timeout=6.0)
        self.assertTrue(self.c.start())
        self.assertTrue(self.wait(lambda: "connected" in self.events))
        time.sleep(9)
        self.assertNotIn("disconnected", self.events)
        self.assertEqual(self.c.reconnects, 0)

    def test_timeout_reasons_are_distinct(self):
        msgs = []
        c = StreamClient("127.0.0.1", lambda j: None, lambda s, t: msgs.append((s, t)),
                         tcp_port=8092, udp_port=9446, pong_timeout=1.5)
        # sem servidor na porta -> recusado; com pings mudos -> "parou de responder"
        self.mock.mute_pings = True
        self.assertTrue(c.start())
        self.assertTrue(self.wait(lambda: any(s == "disconnected" for s, _ in msgs), 8))
        c.stop()
        text = [t for s, t in msgs if s == "disconnected"][0]
        self.assertIn("parou de responder", text)
        self.assertIn("reconexao #1", text)

    def test_port_in_use_reports_error(self):
        ev = []
        c2 = StreamClient("127.0.0.1", lambda j: None, lambda s, t: ev.append(s))
        self.assertFalse(c2.start()); self.assertEqual(ev, ["error"])


class DiagTests(unittest.TestCase):
    def _client(self, diag):
        self.mock = MockWiiU(loss=0.0)
        self.mock.diag_enabled = diag
        self.mock.start()
        self.frames, self.events = [], []
        self.c = StreamClient("127.0.0.1", self.frames.append, lambda s, t: self.events.append(s))
        self.assertTrue(self.c.start())
    def tearDown(self):
        if hasattr(self, "c"):
            self.c.stop(); self.mock.stop()
    def wait(self, cond, t=10):
        end = time.time() + t
        while time.time() < end and not cond(): time.sleep(0.05)
        return cond()

    def test_new_plugin_reports_diag_and_keeps_streaming(self):
        self._client(True)
        self.assertTrue(self.wait(lambda: self.c.diag is not None))
        self.assertTrue(self.c.diag_supported)
        d = self.c.diag
        self.assertEqual((d["width"], d["height"], d["screen"], d["resolution"], d["encoders"], d["quality"]),
                         (1280, 720, 0, 1, 2, 50))
        time.sleep(3.5)                                # diag tambem serve de heartbeat
        self.assertEqual(self.mock.connections, 1)
        self.assertGreater(len(self.frames), 40)
        self.assertNotIn("disconnected", self.events)

    def test_old_plugin_without_diag_still_works(self):
        self._client(False)
        self.assertTrue(self.wait(lambda: self.c.diag_supported is False, 6))
        self.assertIsNone(self.c.diag)
        time.sleep(3.5)
        self.assertEqual(self.mock.connections, 1)     # sem reconexao
        self.assertGreater(len(self.frames), 40)

    def test_hints(self):
        def mk(**kw):
            w = [4, 0b111, 0, 0, 0, 0, 0, (854 << 16) | 480, 26, 0]
            d = parse_diag(__import__("struct").pack(">10I", *w)); d.update(kw); return d
        zero = {"hook_drc": 0, "hook_tv": 0, "queued": 0, "skipped": 0, "copy_fail": 0}
        # jogo so na TV com "Gamepad" selecionado
        self.assertIn("TV ou Auto", diag_hint(mk(screen=0), dict(zero, hook_tv=60)))
        # jogo so no Gamepad com "TV" selecionado
        self.assertIn("Gamepad ou Auto", diag_hint(mk(screen=1), dict(zero, hook_drc=60)))
        # nada chega no hook
        self.assertIn("nao esta recebendo", diag_hint(mk(screen=2), zero))
        # falha ao copiar
        self.assertIn("nao consegue copiar", diag_hint(mk(screen=0), dict(zero, hook_drc=60, copy_fail=60)))
        # desligado
        self.assertIn("DESLIGADO", diag_hint(mk(enabled=False), zero))
        # tudo normal
        self.assertIsNone(diag_hint(mk(screen=0), dict(zero, hook_drc=60, queued=30, skipped=30)))

    def test_counter_wraparound(self):
        a = parse_diag(__import__("struct").pack(">10I", 4, 7, 0xFFFFFFF0, 0, 0, 0, 0, 0, 0, 0))
        b = parse_diag(__import__("struct").pack(">10I", 4, 7, 0x00000010, 0, 0, 0, 0, 0, 0, 0))
        self.assertAlmostEqual(diag_rates(b, a, 1.0)["hook_drc"], 32.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
