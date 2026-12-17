#!/usr/bin/env python3
"""
Wii U Stream Client - app simples para ver o stream do plugin
"Screen Streaming" (Maschell) no PC. Digite o IP do Wii U e pronto.

Protocolo (confirmado no binario do plugin e no cliente Java original):
  TCP 8092 : cliente envia 0x15 a cada ~1s, Wii U responde 0x16 (heartbeat).
  UDP 9445 : o Wii U envia ao IP do cliente, por frame:
             [4B CRC32 do JPEG][8B tamanho][JPEG em pedacos de ate 1400B]
             (big-endian, cada item em datagramas separados)
"""
import io
import json
import os
import socket
import struct
import sys
import threading
import time
import zlib

__version__ = "1.2.0"

TCP_PORT = 8092
UDP_PORT = 9445
CHUNK = 1400                    # tamanho maximo de cada pedaco do JPEG
PING, PONG = 0x15, 0x16
STATUS_REQ, STATUS_ACK = 0x17, 0x18   # diagnostico (plugin v0.4+): 0x18 + 10 palavras de 32 bits
DIAG_WORDS = 10
MAX_JPEG = 4 * 1024 * 1024      # limite de sanidade (o original aloca qualquer valor)
CONNECT_TIMEOUT = 5.0           # tempo para o Wii U aceitar a conexao TCP
PONG_TIMEOUT = 8.0              # jogos pesados deixam o plugin sem CPU por alguns segundos
FRAME_TIMEOUT = 0.5             # frame incompleto parado por mais disso e descartado


DIAG_KEYS = ("magic", "flags", "hook_drc", "hook_tv", "queued", "skipped", "copy_fail",
             "wh", "fmt", "misc")
RATE_KEYS = ("hook_drc", "hook_tv", "queued", "skipped", "copy_fail")
SCREEN_NAMES = {0: "Gamepad", 1: "TV", 2: "Auto"}
PRIORITY_NAMES = {0: "jogo primeiro", 1: "equilibrada", 2: "stream primeiro"}


def parse_diag(payload):
    """Converte os 40 bytes do plugin em um dict."""
    d = dict(zip(DIAG_KEYS, struct.unpack(">%dI" % DIAG_WORDS, payload)))
    d["enabled"] = bool(d["flags"] & 1)
    d["foreground"] = bool(d["flags"] & 2)
    d["active"] = bool(d["flags"] & 4)
    d["width"], d["height"] = d["wh"] >> 16, d["wh"] & 0xFFFF
    d["aa"] = d["misc"] & 0xFF
    d["quality"] = (d["misc"] >> 8) & 0xFF
    d["screen"] = (d["misc"] >> 16) & 0xF
    d["resolution"] = (d["misc"] >> 20) & 0xF
    d["encoders"] = (d["misc"] >> 24) & 0xF
    d["priority"] = (d["misc"] >> 28) & 0xF
    return d


def diag_rates(cur, prev, dt):
    """Taxas por segundo entre duas amostras (contadores de 32 bits)."""
    dt = max(dt, 0.001)
    return {k: ((cur[k] - prev[k]) & 0xFFFFFFFF) / dt for k in RATE_KEYS}


def diag_text(d, r):
    return ("Plugin: Gamepad %.0f/s, TV %.0f/s | capturados %.0f/s, pulados %.0f/s, falhas %.0f/s | "
            "origem %dx%d (fmt %d, AA %d) | streaming: %s, JPEG %d%%, %d encoder(s), prioridade %s" % (
                r["hook_drc"], r["hook_tv"], r["queued"], r["skipped"], r["copy_fail"],
                d["width"], d["height"], d["fmt"], d["aa"],
                SCREEN_NAMES.get(d["screen"], "?"), d["quality"], d["encoders"],
                PRIORITY_NAMES.get(d["priority"], "?")))


def diag_hint(d, r):
    """Explica em portugues por que nao ha imagem (ou None se estiver tudo bem)."""
    if not d["enabled"]:
        return "O streaming esta DESLIGADO no menu do plugin (Screen Streaming -> Streaming enabled)."
    if not d["active"]:
        return "O plugin esta inativo neste app. Feche e abra o jogo de novo."
    if r["hook_drc"] < 1 and r["hook_tv"] < 1:
        return ("O plugin nao esta recebendo imagem deste app (nenhum frame passa pelo GX2). "
                "Pode ser um app que usa outro metodo de video.")
    if d["screen"] == 0 and r["hook_drc"] < 1 <= r["hook_tv"]:
        return ("Este jogo so desenha na TV. No menu do Aroma (L + D-Pad baixo + Minus) -> "
                "Screen Streaming -> Screen to stream: escolha TV ou Auto.")
    if d["screen"] == 1 and r["hook_tv"] < 1 <= r["hook_drc"]:
        return ("Este jogo so desenha no Gamepad. Em 'Screen to stream' escolha Gamepad ou Auto.")
    if r["queued"] < 0.5 and r["copy_fail"] >= 1:
        return ("O plugin nao consegue copiar a tela deste jogo (origem %dx%d, formato %d, AA %d). "
                "Me envie estes numeros." % (d["width"], d["height"], d["fmt"], d["aa"]))
    return None


class FrameAssembler:
    """Remonta frames a partir dos datagramas, com ressincronizacao exata.

    Todo pedaco que nao e o ultimo tem exatamente 1400 bytes e o ultimo tem
    exatamente o que falta. Se um datagrama nao bate com isso, algo se perdeu:
    o frame atual e descartado e o datagrama e reinterpretado como inicio de
    um novo frame (o CRC de 4 bytes). Assim a perda de um pacote custa so 1 frame.
    """

    def __init__(self, on_frame):
        self.on_frame = on_frame
        self.state = "idle"          # idle -> size -> data
        self.crc = 0
        self.size = 0
        self.buf = bytearray()
        self.last_rx = 0.0
        self.ok = 0
        self.lost = 0        # frames incompletos (pacote UDP perdido / atrasado)
        self.bad_crc = 0     # frames completos mas corrompidos

    @property
    def dropped(self):
        return self.lost + self.bad_crc

    def _drop(self):
        self.lost += 1
        self.state = "idle"
        self.buf = bytearray()

    def tick(self, now=None):
        """Chamar periodicamente: descarta frame incompleto parado."""
        now = time.monotonic() if now is None else now
        if self.state != "idle" and now - self.last_rx > FRAME_TIMEOUT:
            self._drop()

    def feed(self, data, now=None):
        self.last_rx = time.monotonic() if now is None else now
        n = len(data)
        if self.state == "size":
            if n == 8:
                size = struct.unpack(">Q", data)[0]
                if 0 < size <= MAX_JPEG:
                    self.size, self.buf, self.state = size, bytearray(), "data"
                    return
            self._drop()                      # reinterpreta abaixo
        elif self.state == "data":
            if n == min(self.size - len(self.buf), CHUNK):
                self.buf += data
                if len(self.buf) == self.size:
                    jpeg, self.buf, self.state = bytes(self.buf), bytearray(), "idle"
                    if zlib.crc32(jpeg) & 0xFFFFFFFF == self.crc:
                        self.ok += 1
                        self.on_frame(jpeg)
                    else:
                        self.bad_crc += 1
                return
            self._drop()                      # pacote perdido: reinterpreta abaixo
        # estado idle: o unico datagrama valido aqui e o CRC (4 bytes)
        if n == 4:
            self.crc = struct.unpack(">I", data)[0]
            self.state = "size"


class StreamClient:
    """Conecta no Wii U, mantem o heartbeat (com reconexao) e recebe o video."""

    def __init__(self, host, on_frame, on_status,
                 tcp_port=TCP_PORT, udp_port=UDP_PORT,
                 connect_timeout=CONNECT_TIMEOUT, pong_timeout=PONG_TIMEOUT):
        self.host, self.tcp_port, self.udp_port = host, tcp_port, udp_port
        self.connect_timeout, self.pong_timeout = connect_timeout, pong_timeout
        self.reconnects = 0
        self.on_status = on_status           # on_status(estado, texto)
        self.asm = FrameAssembler(self._frame_hook(on_frame))
        self._stop = threading.Event()
        self._threads = []
        self._socks = []
        self.connected = False
        self.last_frame_time = 0.0
        self.bytes_rx = 0
        self.diag = None            # ultimo diagnostico recebido do plugin (dict)
        self.diag_time = 0.0
        self.diag_supported = None  # None = ainda nao testado

    def _frame_hook(self, cb):
        def hook(jpeg):
            self.last_frame_time = time.monotonic()
            cb(jpeg)
        return hook

    # ---- ciclo de vida ----
    def start(self):
        try:
            self._peer_ip = socket.gethostbyname(self.host)
        except OSError:
            self.on_status("error", "IP/host invalido: %s" % self.host)
            return False
        try:
            self._udp = self._open_udp()
        except OSError as e:
            self.on_status("error", "Nao foi possivel abrir a porta UDP %d "
                           "(outro cliente aberto?): %s" % (self.udp_port, e))
            return False
        for fn in (self._udp_loop, self._control_loop):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self._threads.append(t)
        return True

    def stop(self):
        self._stop.set()
        for s in list(self._socks):
            try:
                s.close()
            except OSError:
                pass
        for t in self._threads:
            t.join(timeout=3)

    def _wait(self, secs):
        return self._stop.wait(secs)

    # ---- UDP (video) ----
    def _open_udp(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass
        try:
            s.bind(("", self.udp_port))
        except OSError:
            s.close()
            raise
        s.settimeout(0.25)
        self._socks.append(s)
        return s

    def _udp_loop(self):
        while not self._stop.is_set():
            try:
                data, addr = self._udp.recvfrom(65535)
            except socket.timeout:
                self.asm.tick()
                continue
            except OSError:
                break
            if addr[0] == self._peer_ip:     # ignora lixo de outras origens
                self.bytes_rx += len(data)
                self.asm.feed(data)

    # ---- diagnostico (plugin v0.4+) ----
    @staticmethod
    def _recv_exact(sock, n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("conexao fechada pelo Wii U")
            buf += chunk
        return buf

    def _request_diag(self, sock):
        sock.sendall(bytes([STATUS_REQ]))
        r = sock.recv(1)
        if not r:
            raise ConnectionError("conexao fechada pelo Wii U")
        if r[0] != STATUS_ACK:
            raise ConnectionError("resposta inesperada do Wii U")
        self.diag = parse_diag(self._recv_exact(sock, DIAG_WORDS * 4))
        self.diag_time = time.monotonic()

    def _probe_diag(self, sock):
        """Plugins antigos ignoram o byte 0x17 (sem resposta): detecta uma unica vez."""
        sock.sendall(bytes([STATUS_REQ]))
        sock.settimeout(1.5)
        try:
            r = sock.recv(1)
            if r and r[0] == STATUS_ACK:
                self.diag = parse_diag(self._recv_exact(sock, DIAG_WORDS * 4))
                self.diag_time = time.monotonic()
                self.diag_supported = True
            else:
                raise ConnectionError("resposta inesperada do Wii U")
        except socket.timeout:
            self.diag_supported = False
        finally:
            sock.settimeout(self.pong_timeout)

    # ---- TCP (heartbeat + reconexao) ----
    def _control_loop(self):
        attempt = 0
        reason = ""
        while not self._stop.is_set():
            sock = None
            stage = "connect"
            try:
                self.on_status("connecting", "Conectando a %s:%d..." %
                               (self.host, self.tcp_port))
                stage = "connect"
                sock = socket.create_connection((self.host, self.tcp_port),
                                                timeout=self.connect_timeout)
                self._socks.append(sock)
                stage = "heartbeat"
                sock.settimeout(self.pong_timeout)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.connected, attempt = True, 0
                self.on_status("connected", "Conectado")
                self.diag_supported, self.diag = None, None
                while not self._stop.is_set():
                    if self.diag_supported:
                        self._request_diag(sock)         # tambem conta como heartbeat
                    else:
                        sock.sendall(bytes([PING]))
                        r = sock.recv(1)                 # timeout de 2s: nao trava mais
                        if not r:
                            raise ConnectionError("conexao fechada pelo Wii U")
                        if r[0] != PONG:
                            raise ConnectionError("resposta inesperada do Wii U")
                        if self.diag_supported is None:
                            self._probe_diag(sock)
                    self._wait(1.0)
            except socket.timeout:
                if stage == "connect":
                    reason = ("o Wii U nao respondeu na porta %d: plugin nao carregado neste app, "
                              "IP errado ou rede" % self.tcp_port)
                else:
                    reason = ("o plugin parou de responder por %.0f s: jogo usando toda a CPU "
                              "ou travado" % self.pong_timeout)
            except OSError as e:
                reason = str(e) or e.__class__.__name__
            finally:
                self.connected = False
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                    if sock in self._socks:
                        self._socks.remove(sock)
            if self._stop.is_set():
                break
            attempt += 1
            self.reconnects += 1
            self.on_status("disconnected", "Sem conexao: %s. Tentando de novo (reconexao #%d)..."
                           % (reason, self.reconnects))
            self._wait(min(attempt, 3))


# ======================= Interface grafica (tkinter) =======================

def _config_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "WiiUStreamClient", "config.json")


def _load_config():
    try:
        with open(_config_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_config(cfg):
    try:
        os.makedirs(os.path.dirname(_config_path()), exist_ok=True)
        with open(_config_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except OSError:
        pass


def run_gui(initial_ip=None):
    import tkinter as tk
    from tkinter import ttk
    from PIL import Image, ImageTk

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    cfg = _load_config()
    root = tk.Tk()
    root.title("Wii U Stream Client")
    root.geometry("960x600")
    root.minsize(520, 360)
    root.configure(bg="black")

    state = {"client": None, "latest": None, "image": None, "fullscreen": False,
             "frames": 0, "fps": 0.0, "fps_t": time.monotonic(), "status": ("", ""),
             "stats": "", "snap": (0, 0, 0, 0),
             "dsnap": None, "dtext": "", "hint": None}
    lock = threading.Lock()
    new_frame = threading.Event()

    top = ttk.Frame(root, padding=6)
    top.pack(side="top", fill="x")
    ttk.Label(top, text="IP do Wii U:").pack(side="left")
    ip_var = tk.StringVar(value=initial_ip or cfg.get("ip", ""))
    entry = ttk.Entry(top, textvariable=ip_var, width=18)
    entry.pack(side="left", padx=6)
    btn = ttk.Button(top, text="Conectar")
    btn.pack(side="left")
    ttk.Label(top, text="  F11: tela cheia").pack(side="right")

    video = tk.Label(root, bg="black", fg="#888", font=("Segoe UI", 12),
                     text="Digite o IP do Wii U e clique em Conectar.\n"
                          "(o plugin precisa estar carregado no console)")
    video.pack(side="top", fill="both", expand=True)
    statusbar = ttk.Label(root, text="Desconectado", anchor="w", padding=(6, 2))
    statusbar.pack(side="bottom", fill="x")
    diagbar = ttk.Label(root, text="", anchor="w", padding=(6, 1), foreground="#555")
    diagbar.pack(side="bottom", fill="x", before=statusbar)

    def on_status(st, text):
        if state["client"] is not None or st == "error":
            state["status"] = (st, text)

    def on_frame(jpeg):
        with lock:
            state["latest"] = jpeg
        new_frame.set()

    def decoder():
        while True:
            new_frame.wait()
            new_frame.clear()
            with lock:
                jpeg, state["latest"] = state["latest"], None
            if jpeg is None:
                continue
            try:
                im = Image.open(io.BytesIO(jpeg))
                im.load()
            except Exception:
                continue
            state["image"] = im
            state["frames"] += 1
    threading.Thread(target=decoder, daemon=True).start()

    def disconnect():
        c = state["client"]
        state["client"] = None
        if c:
            threading.Thread(target=c.stop, daemon=True).start()
        btn.configure(text="Conectar")
        entry.configure(state="normal")
        state["status"] = ("", "Desconectado")

    def connect(_evt=None):
        if state["client"]:
            disconnect()
            return
        ip = ip_var.get().strip()
        if not ip:
            statusbar.configure(text="Informe o IP do Wii U.")
            return
        c = StreamClient(ip, on_frame, on_status)
        if c.start():
            state["client"] = c
            cfg["ip"] = ip
            _save_config(cfg)
            btn.configure(text="Desconectar")
            entry.configure(state="disabled")
        # se falhou, on_status ja guardou a mensagem de erro
    btn.configure(command=connect)
    entry.bind("<Return>", connect)

    def toggle_fs(_evt=None, force=None):
        fs = (not state["fullscreen"]) if force is None else force
        state["fullscreen"] = fs
        root.attributes("-fullscreen", fs)
        if fs:
            top.pack_forget()
            statusbar.pack_forget()
            diagbar.pack_forget()
        else:
            top.pack(side="top", fill="x", before=video)
            statusbar.pack(side="bottom", fill="x")
            diagbar.pack(side="bottom", fill="x", before=statusbar)
    root.bind("<F11>", toggle_fs)
    root.bind("<Escape>", lambda e: toggle_fs(force=False))
    video.bind("<Double-Button-1>", toggle_fs)

    shown = {"photo": None, "last": None}

    def tick():
        im = state["image"]
        if im is not None and im is not shown["last"]:
            shown["last"] = im
            w, h = max(video.winfo_width(), 1), max(video.winfo_height(), 1)
            s = min(w / im.width, h / im.height)
            out = im.resize((max(int(im.width * s), 1), max(int(im.height * s), 1)),
                            Image.BILINEAR)
            shown["photo"] = ImageTk.PhotoImage(out)
            video.configure(image=shown["photo"], text="")
        now = time.monotonic()
        c = state["client"]
        if now - state["fps_t"] >= 1.0:
            dt = now - state["fps_t"]
            state["fps"] = state["frames"] / dt
            state["frames"], state["fps_t"] = 0, now
            if c:
                ok0, lost0, crc0, b0 = state["snap"]
                ok, lost, crc, b = c.asm.ok, c.asm.lost, c.asm.bad_crc, c.bytes_rx
                tot = (ok - ok0) + (lost - lost0) + (crc - crc0)
                pct = lambda n: (100.0 * n / tot) if tot else 0.0
                state["stats"] = ("%.0f KB/s | enviados ~%.0f/s | perda: %.0f%% pacotes, %.0f%% corrompidos"
                                  % ((b - b0) / 1024.0 / dt, tot / dt,
                                     pct(lost - lost0), pct(crc - crc0)))
                state["snap"] = (ok, lost, crc, b)
                d = c.diag
                if d is not None:
                    if state["dsnap"] is not None:
                        r = diag_rates(d, state["dsnap"], dt)
                        state["dtext"] = diag_text(d, r)
                        state["hint"] = diag_hint(d, r)
                    state["dsnap"] = d
                else:
                    state["dtext"], state["hint"], state["dsnap"] = "", None, None
        st, text = state["status"]
        if c and st == "connected":
            if now - c.last_frame_time > 5:
                if state["hint"]:
                    text = "Conectado, mas sem imagem. " + state["hint"]
                elif c.diag is not None:
                    text = ("Conectado, mas sem imagem. O plugin captura normalmente: "
                            "libere o UDP %d no firewall do Windows." % UDP_PORT)
                else:
                    text = ("Conectado, mas sem imagem. O Menu Home nao e transmitido; "
                            "se estiver em um jogo, libere o UDP %d no firewall." % UDP_PORT)
            else:
                text = "Conectado - %.0f FPS | %s" % (state["fps"], state["stats"])
        if text:
            statusbar.configure(text=text)
        diagbar.configure(text=state["dtext"] if c else "")
        if c is None and st == "error":
            btn.configure(text="Conectar")
            entry.configure(state="normal")
        root.after(15, tick)
    tick()

    def on_close():
        c = state["client"]
        if c:
            c.stop()
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", on_close)
    if not ip_var.get():
        entry.focus_set()
    elif initial_ip:
        root.after(200, connect)
    root.mainloop()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ip = None
    if "--version" in argv:
        print(__version__)
        return 0
    if "--ip" in argv:
        i = argv.index("--ip")
        ip = argv[i + 1] if i + 1 < len(argv) else None
    run_gui(ip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
