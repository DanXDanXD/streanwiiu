"""Simula o plugin do Wii U (protocolo v1) para testes: TCP 8092 + UDP 9445."""
import io, random, socket, struct, threading, time, zlib
from PIL import Image, ImageDraw

CHUNK = 1400


def make_frames(n=60, size=(320, 180), seed=7):
    rnd = random.Random(seed)
    frames = []
    for i in range(n):
        im = Image.effect_noise(size, 40).convert("RGB")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 90, 24], fill=(i * 4 % 256, 80, 160))
        d.text((6, 6), "frame %d" % i, fill=(255, 255, 255))
        b = io.BytesIO(); im.save(b, "JPEG", quality=60)
        frames.append(b.getvalue())
    return frames


def datagrams_for(jpeg):
    """Sequencia exata de datagramas que o plugin envia para um frame."""
    yield struct.pack(">I", zlib.crc32(jpeg) & 0xFFFFFFFF)
    yield struct.pack(">Q", len(jpeg))
    for i in range(0, len(jpeg), CHUNK):
        yield jpeg[i:i + CHUNK]


class MockWiiU:
    """Aceita UMA conexao por vez, como o plugin real."""

    def __init__(self, tcp_port=8092, udp_port=9445, fps=30, loss=0.0, seed=1):
        self.tcp_port, self.udp_port, self.fps, self.loss = tcp_port, udp_port, fps, loss
        self.frames = make_frames()
        self.sent_crcs = set()
        self.rnd = random.Random(seed)
        self.mute_pings = False
        self.connections = 0
        self._stop = threading.Event()
        self._conn = None
        self.srv = socket.socket(); self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", tcp_port)); self.srv.listen(1); self.srv.settimeout(0.2)
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self.thread.start(); return self

    def stop(self):
        self._stop.set(); self.thread.join(3); self.srv.close()

    def drop_connection(self):
        c = self._conn
        if c:
            try: c.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            c.close()

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, addr = self.srv.accept()
            except (socket.timeout, OSError):
                continue
            self._conn = conn; self.connections += 1
            streaming = threading.Event()
            t = threading.Thread(target=self._stream, args=(addr[0], streaming), daemon=True)
            t.start()
            conn.settimeout(0.2)
            while not self._stop.is_set():
                try:
                    b = conn.recv(1)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not b:
                    break
                if b[0] == 0x15 and not self.mute_pings:
                    try: conn.sendall(b"\x16")
                    except OSError: break
            streaming.set(); t.join(2)
            try: conn.close()
            except OSError: pass
            self._conn = None

    def _stream(self, ip, done):
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        i = 0
        while not done.is_set() and not self._stop.is_set():
            jpeg = self.frames[i % len(self.frames)]; i += 1
            self.sent_crcs.add(zlib.crc32(jpeg) & 0xFFFFFFFF)
            for d in datagrams_for(jpeg):
                if self.loss and self.rnd.random() < self.loss:
                    continue
                u.sendto(d, (ip, self.udp_port))
            time.sleep(1.0 / self.fps)
        u.close()
