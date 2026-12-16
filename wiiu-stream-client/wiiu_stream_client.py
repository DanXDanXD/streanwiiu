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

__version__ = "1.0.0"

TCP_PORT = 8092
UDP_PORT = 9445
CHUNK = 1400                    # tamanho maximo de cada pedaco do JPEG
PING, PONG = 0x15, 0x16
MAX_JPEG = 4 * 1024 * 1024      # limite de sanidade (o original aloca qualquer valor)
FRAME_TIMEOUT = 0.5             # frame incompleto parado por mais disso e descartado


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
        self.dropped = 0

    def _drop(self):
        self.dropped += 1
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
                        self.dropped += 1
                return
            self._drop()                      # pacote perdido: reinterpreta abaixo
        # estado idle: o unico datagrama valido aqui e o CRC (4 bytes)
        if n == 4:
            self.crc = struct.unpack(">I", data)[0]
            self.state = "size"


class StreamClient:
    """Conecta no Wii U, mantem o heartbeat (com reconexao) e recebe o video."""

    def __init__(self, host, on_frame, on_status,
                 tcp_port=TCP_PORT, udp_port=UDP_PORT):
        self.host, self.tcp_port, self.udp_port = host, tcp_port, udp_port
        self.on_status = on_status           # on_status(estado, texto)
        self.asm = FrameAssembler(self._frame_hook(on_frame))
        self._stop = threading.Event()
        self._threads = []
        self._socks = []
        self.connected = False
        self.last_frame_time = 0.0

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
                self.asm.feed(data)

    # ---- TCP (heartbeat + reconexao) ----
    def _control_loop(self):
        attempt = 0
        reason = ""
        while not self._stop.is_set():
            sock = None
            try:
                self.on_status("connecting", "Conectando a %s:%d..." %
                               (self.host, self.tcp_port))
                sock = socket.create_connection((self.host, self.tcp_port), timeout=3)
                self._socks.append(sock)
                sock.settimeout(2.0)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.connected, attempt = True, 0
                self.on_status("connected", "Conectado")
                while not self._stop.is_set():
                    sock.sendall(bytes([PING]))
                    r = sock.recv(1)             # timeout de 2s: nao trava mais
                    if not r:
                        raise ConnectionError("conexao fechada pelo Wii U")
                    if r[0] != PONG:
                        raise ConnectionError("resposta inesperada do Wii U")
                    self._wait(1.0)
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
            self.on_status("disconnected", "Sem conexao (%s). Tentando de novo..." % reason)
            self._wait(min(attempt, 5))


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
             "frames": 0, "fps": 0.0, "fps_t": time.monotonic(), "status": ("", "")}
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
        else:
            top.pack(side="top", fill="x", before=video)
            statusbar.pack(side="bottom", fill="x")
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
        if now - state["fps_t"] >= 1.0:
            state["fps"] = state["frames"] / (now - state["fps_t"])
            state["frames"], state["fps_t"] = 0, now
        c = state["client"]
        st, text = state["status"]
        if c and st == "connected":
            if now - c.last_frame_time > 5:
                text = ("Conectado, mas sem imagem. O Menu Home nao e transmitido; "
                        "se estiver em um jogo, libere o UDP %d no firewall." % UDP_PORT)
            else:
                text = "Conectado - %.0f FPS - frames descartados: %d" % (
                    state["fps"], c.asm.dropped)
        if text:
            statusbar.configure(text=text)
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
