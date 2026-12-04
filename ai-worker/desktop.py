import os
import time
import tkinter as tk
from ipaddress import ip_address
from pathlib import Path
from threading import Event, Thread
from tkinter import filedialog, ttk
from urllib.parse import urlsplit

import cv2
from PIL import Image, ImageTk

from main import VideoAuthenticationError, main
from camera_discovery import discover_cameras
from onvif_source import CameraConnectionError, onvif_stream
from pose_mediapipe import MediaPipePose, observe_mediapipe


ROOT = Path(__file__).resolve().parent.parent
BG = "#101820"
PANEL = "#192630"
TEXT = "#eef5f5"
MUTED = "#a2b7bf"
MINT = "#73e4bb"
IP_CAMERA = "Câmera IP / Wi-Fi"
STREAM_LINK = "Link direto de vídeo"


def valid_stream_url(source):
    if any(character.isspace() for character in source):
        return False
    try:
        url = urlsplit(source)
        port = url.port
        return (url.scheme in {"rtsp", "rtsps", "http", "https"} and bool(url.hostname)
                and (port is None or port > 0))
    except ValueError:
        return False


class Monitor:
    def __init__(self, window, name=None):
        self.window = window
        self.name = name
        self.live_requested = False
        self.worker = None
        self.stop = Event()
        self.closed = Event()
        self.latest = None
        self.last_live = 0.0
        self.last_alert = 0.0
        self.result = ""
        self.last_displayed = None
        self.file = ""
        if name is None:
            window.title("Monitor de quedas")
            window.geometry("1120x720")
            window.minsize(820, 640)
            window.configure(bg=BG)
            window.protocol("WM_DELETE_WINDOW", self.close)

        header = tk.Frame(window, bg=BG)
        header.pack(fill="x", padx=26, pady=(19, 12))
        tk.Label(header, text=name or "Monitor de quedas", bg=BG, fg=TEXT, font=("Segoe UI", 24, "bold")).pack(side="left")
        tk.Label(header, text="MEDIAPIPE  /  PROCESSAMENTO LOCAL", bg=BG, fg=MINT,
                 font=("Segoe UI", 9, "bold")).pack(side="right")

        content = tk.Frame(window, bg=BG)
        content.pack(fill="both", expand=True, padx=26, pady=(0, 23))
        sidebar = tk.Frame(content, width=262, bg=PANEL, padx=18, pady=16)
        sidebar.pack(side="left", fill="y", padx=(0, 12))
        sidebar.pack_propagate(False)
        self.label(sidebar, "Fonte de vídeo", 15, TEXT)
        self.kind = tk.StringVar(value=IP_CAMERA)
        menu = tk.OptionMenu(sidebar, self.kind, IP_CAMERA, STREAM_LINK, "Webcam / USB", "Arquivo de vídeo",
                             command=self.change_source)
        menu.configure(bg=BG, fg=TEXT, activebackground=PANEL, activeforeground=TEXT, highlightthickness=0)
        menu.pack(fill="x", pady=(12, 10))
        self.hint = self.label(sidebar, "URL direta do vídeo", 10, MUTED)
        self.source = tk.Entry(sidebar, bg=BG, fg=TEXT, insertbackground=TEXT, relief="flat", show="•")
        self.source.pack(fill="x", ipady=8, pady=(4, 8))
        self.source_help = self.label(sidebar, "", 9, MUTED)
        self.source_help.configure(wraplength=220)
        self.credentials = tk.Frame(sidebar, bg=PANEL)
        self.port = self.camera_field("Porta ONVIF (opcional)")
        self.username = self.camera_field("Usuário local (NVR / RTSP)")
        self.password = self.camera_field("Senha local (NVR / RTSP)", secret=True)
        self.use_udp = tk.BooleanVar()
        tk.Checkbutton(self.credentials, text="Usar vídeo por UDP", variable=self.use_udp, bg=PANEL,
                       fg=TEXT, activebackground=PANEL, activeforeground=TEXT, selectcolor=BG,
                       highlightthickness=0).pack(anchor="w")
        self.path_label = self.label(sidebar, "", 9, MUTED)
        self.connect = self.button(sidebar, "Abrir e analisar vídeo…", self.connect_source, accent=True)
        self.connect.pack(fill="x", pady=(10, 7))
        self.disconnect = self.button(sidebar, "Parar análise", self.request_stop)
        self.disconnect.pack(fill="x")
        self.disconnect.configure(state="disabled")
        self.button(sidebar, "Abrir pasta de incidentes", self.open_incidents).pack(fill="x", pady=(18, 0))
        self.health = self.label(sidebar, "Aguardando uma fonte de vídeo", 11, MUTED, bottom=True)

        view = tk.Frame(content, bg=PANEL, padx=12, pady=10)
        view.pack(side="left", fill="both", expand=True)
        self.metrics = self.label(view, "Prévia", 12, TEXT)
        self.video = tk.Label(view, bg="#0b1218", fg=MUTED, text="Conecte uma câmera ou abra um vídeo",
                              font=("Segoe UI", 13))
        self.video.pack(fill="both", expand=True, pady=8)
        self.alert = self.label(view, "Os alertas aparecem aqui durante a análise.", 11, MUTED)
        self.change_source()
        if name is None and (url := os.getenv("MONITOR_HEARTBEAT_URL", "")):
            if url.startswith("https://"):
                Thread(target=self.heartbeat, args=(url,), daemon=True).start()
        self.refresh_timer = window.after(65, self.refresh)

    @staticmethod
    def label(parent, text, size, color, bottom=False):
        label = tk.Label(parent, text=text, bg=PANEL, fg=color, wraplength=215 if bottom else 300,
                         font=("Segoe UI", size), anchor="w", justify="left")
        label.pack(fill="x", side="bottom" if bottom else "top")
        return label

    @staticmethod
    def button(parent, text, command, accent=False):
        return tk.Button(parent, text=text, command=command, relief="flat", pady=6,
                         bg=MINT if accent else BG, fg=BG if accent else TEXT, font=("Segoe UI", 10, "bold"))

    def change_source(self, _value=None):
        self.source.delete(0, "end")
        self.path_label.pack_forget()
        self.credentials.pack_forget()
        if self.kind.get() == "Arquivo de vídeo":
            self.source.pack_forget()
            self.hint.configure(text="Gravação local")
            self.source_help.configure(text="Use um vídeo gravado para testar sem câmera.")
            self.connect.configure(text="Abrir e analisar vídeo…")
            if self.file:
                self.path_label.pack(fill="x", before=self.connect)
        else:
            webcam = self.kind.get() == "Webcam / USB"
            by_ip = self.kind.get() == IP_CAMERA
            self.hint.configure(text="IP da câmera ou gravador" if by_ip else
                                "Número do dispositivo" if webcam else "URL direta do vídeo")
            hints = {IP_CAMERA: "Digite o IP. Deixe a porta vazia para tentar as portas ONVIF comuns.",
                     STREAM_LINK: "Use RTSP, RTSPS ou um vídeo HTTP(S), como MJPEG.",
                     "Webcam / USB": "Use 0 para o primeiro dispositivo de vídeo reconhecido pelo Windows."}
            self.source_help.configure(text=hints[self.kind.get()])
            self.source.configure(show="•" if self.kind.get() == STREAM_LINK else "")
            self.source.pack(fill="x", ipady=8, pady=(4, 8), before=self.source_help)
            if by_ip:
                self.credentials.pack(fill="x", before=self.connect, pady=(8, 0))
            self.connect.configure(text="Conectar câmera")
            if webcam:
                self.source.insert(0, "0")

    def camera_field(self, label, default="", secret=False):
        self.label(self.credentials, label, 9, MUTED)
        field = tk.Entry(self.credentials, bg=BG, fg=TEXT, insertbackground=TEXT, relief="flat",
                         show="•" if secret else "")
        field.pack(fill="x", ipady=3, pady=(1, 4))
        field.insert(0, default)
        return field

    def connect_source(self):
        if self.kind.get() == "Arquivo de vídeo":
            file = filedialog.askopenfilename(parent=self.window, title="Escolha um vídeo para analisar",
                                             filetypes=[("Vídeos", "*.mp4 *.avi *.mkv *.mov"), ("Todos", "*.*")])
            if not file:
                return
            self.file = file
            self.path_label.configure(text=Path(file).name, wraplength=220)
            self.path_label.pack(fill="x", before=self.connect)
        self.start()

    def open_incidents(self):
        folder = ROOT / "artifacts"
        folder.mkdir(exist_ok=True)
        os.startfile(folder)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        kind = self.kind.get()
        source = self.file if kind == "Arquivo de vídeo" else self.source.get().strip()
        onvif = None
        if kind == IP_CAMERA:
            try:
                ip = str(ip_address(source))
                port_text = self.port.get().strip()
                port = int(port_text) if port_text else None
                if port is not None and not 1 <= port <= 65535:
                    raise ValueError
                onvif = (ip, port, self.username.get().strip(), self.password.get())
            except ValueError:
                self.health.configure(text="Informe um IP válido. A porta pode ficar vazia ou ser de 1 a 65535.", fg="#ffb97b")
                return
        valid = {IP_CAMERA: True, STREAM_LINK: valid_stream_url(source),
                 "Webcam / USB": source.isascii() and source.isdecimal(), "Arquivo de vídeo": bool(source and Path(source).is_file())}
        if not valid[kind]:
            hint = "Informe a URL direta do vídeo da câmera." if kind == STREAM_LINK else "Confira a fonte de vídeo."
            self.health.configure(text=hint, fg="#ffb97b")
            return
        self.stop = Event()
        self.live_requested = kind != "Arquivo de vídeo"
        self.latest = None
        self.last_live = self.last_alert = 0.0
        self.result = ""
        self.health.configure(text="Consultando ONVIF…" if onvif else "Conectando…", fg=MINT)
        self.connect.configure(state="disabled")
        self.disconnect.configure(state="normal")
        self.worker = Thread(target=self.run, args=(source, kind == "Arquivo de vídeo", onvif,
                                                    bool(onvif and self.use_udp.get())), daemon=True)
        self.worker.start()

    def run(self, source, is_file, onvif=None, rtsp_udp=False):
        due = time.monotonic()
        model = None

        def render(frame, status):
            nonlocal due
            if is_file and status.startswith("ARQUIVO"):
                self.stop.wait(max(0, due - time.monotonic()))
                due = max(due + .125, time.monotonic())
            if status.startswith("AO VIVO"):
                self.last_live = time.monotonic()
            else:
                self.last_live = 0.0
            if "POSSIVEL QUEDA" in status:
                self.last_alert = time.monotonic()
            self.latest = frame, status.split("  |  POSSIVEL QUEDA")[0]
            return self.stop.is_set()

        try:
            if onvif:
                source = onvif_stream(*onvif, stopped=self.stop.is_set)
            if self.stop.is_set():
                self.result = "Análise encerrada"
                return
            model = MediaPipePose(ROOT / "models" / "pose_landmarker_lite.task")
            main(source=source, model=model, render=render, stop=self.stop, observe=observe_mediapipe,
                 rtsp_udp=rtsp_udp, camera_name=self.name)
            self.result = "Análise encerrada" if self.stop.is_set() else "Fim da gravação"
        except (CameraConnectionError, VideoAuthenticationError) as error:
            self.result = str(error)
        except Exception as error:
            self.result = f"Falha na análise ({type(error).__name__}). Confira a instalação e a fonte."
        finally:
            self.last_live = 0.0
            if model is not None:
                model.close()

    def heartbeat(self, url):
        import requests

        while not self.closed.wait(30):
            if time.monotonic() - self.last_live <= 3:
                try:
                    requests.post(url, timeout=5, allow_redirects=False).raise_for_status()
                except requests.RequestException:
                    continue

    def request_stop(self):
        self.stop.set()
        self.health.configure(text="Encerrando análise…", fg=MUTED)

    def close(self):
        self.closed.set()
        self.stop.set()
        self.window.after_cancel(self.refresh_timer)
        self.window.destroy()

    def refresh(self):
        latest = self.latest
        if self.worker and self.worker.is_alive():
            if latest is not None and latest is not self.last_displayed:
                self.last_displayed = latest
                frame, status = latest
                self.metrics.configure(text=status)
                if frame is None or not status.startswith(("AO VIVO", "ARQUIVO")):
                    self.video.configure(image="", text="Aguardando imagens da câmera")
                else:
                    preview = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    preview.thumbnail((max(1, self.video.winfo_width() - 3), max(1, self.video.winfo_height() - 3)))
                    self.preview = ImageTk.PhotoImage(preview)
                    self.video.configure(image=self.preview, text="")
                self.health.configure(text="Analisando vídeo" if status.startswith(("AO VIVO", "ARQUIVO"))
                                      else "Câmera indisponível · reconectando")
            if self.last_live > 0 and time.monotonic() - self.last_live > 5:
                self.health.configure(text="Sem quadros recentes", fg="#ffb97b")
        elif self.worker:
            self.worker = None
            self.connect.configure(state="normal")
            self.disconnect.configure(state="disabled")
            self.health.configure(text=self.result, fg=MUTED)
        active = self.last_alert > 0 and time.monotonic() - self.last_alert < 8
        self.alert.configure(text="POSSÍVEL QUEDA  ·  Verifique o incidente" if active
                             else "Os alertas aparecem aqui durante a análise.", fg="#ff927f" if active else MUTED)
        self.refresh_timer = self.window.after(65, self.refresh)


class CameraDesk:
    def __init__(self, root):
        self.root = root
        self.monitors = {}
        self.sequence = 0
        self.closed = Event()
        root.title("Monitor de quedas")
        root.geometry("1190x800")
        root.minsize(850, 720)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=16, pady=8)
        Monitor.button(bar, "Adicionar câmera", self.add, accent=True).pack(side="left", padx=4)
        Monitor.button(bar, "Buscar câmeras na rede", self.find).pack(side="left", padx=4)
        Monitor.button(bar, "Fechar aba", self.remove).pack(side="right", padx=4)
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.add()
        url = os.getenv("MONITOR_HEARTBEAT_URL", "")
        if url.startswith("https://"):
            Thread(target=self.heartbeat, args=(url,), daemon=True).start()
        root.after(500, self.update_tabs)

    def add(self):
        self.sequence += 1
        panel = tk.Frame(self.tabs, bg=BG)
        monitor = Monitor(panel, f"Fonte {self.sequence}")
        self.monitors[str(panel)] = monitor
        self.tabs.add(panel, text=monitor.name)
        self.tabs.select(panel)
        return monitor

    def remove(self):
        selected = self.tabs.select()
        if len(self.monitors) > 1 and selected:
            self.monitors.pop(selected).close()

    def update_tabs(self):
        for key, monitor in self.monitors.items():
            now = time.monotonic()
            active = monitor.worker and monitor.worker.is_alive()
            state = "Parada"
            if active:
                state = "Conectando" if monitor.latest is None else monitor.latest[1].split("  |  ")[0]
                if monitor.last_alert and now - monitor.last_alert < 8:
                    state = "Possível queda"
                elif monitor.last_live and now - monitor.last_live > 5:
                    state = "Sem quadros"
            self.tabs.tab(key, text=f"{monitor.name} · {state}")
        self.root.after(500, self.update_tabs)

    def find(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Câmeras na rede")
        dialog.transient(self.root)
        status = tk.Label(dialog, text="Procurando câmeras ONVIF na rede local…", justify="left")
        status.pack(fill="x", padx=16, pady=12)
        listing = tk.Listbox(dialog, width=52, height=7)
        listing.pack(fill="both", expand=True, padx=16)
        result = []
        finished = Event()

        def scan():
            try:
                result.extend(discover_cameras())
            except OSError:
                pass
            finally:
                finished.set()

        def select():
            if not listing.curselection():
                return
            host, port = result[listing.curselection()[0]]
            monitor = self.monitors[self.tabs.select()]
            if monitor.worker and monitor.worker.is_alive():
                monitor = self.add()
            monitor.kind.set(IP_CAMERA)
            monitor.change_source()
            monitor.source.insert(0, host)
            monitor.port.delete(0, "end")
            monitor.port.insert(0, str(port))
            dialog.destroy()

        def poll():
            if not dialog.winfo_exists():
                return
            if not finished.is_set():
                dialog.after(150, poll)
                return
            for host, port in result:
                listing.insert("end", f"{host}   ·   ONVIF {port}")
            status.configure(text="Selecione a câmera e informe o login local na aba." if result else
                             "Nenhuma câmera respondeu. Você ainda pode informar o IP manualmente.")
            if result:
                listing.selection_set(0)
                use.configure(state="normal")

        use = tk.Button(dialog, text="Usar câmera selecionada", command=select, state="disabled")
        use.pack(pady=10)
        Thread(target=scan, daemon=True).start()
        poll()

    def heartbeat(self, url):
        import requests

        while not self.closed.wait(30):
            feeds = [monitor for monitor in tuple(self.monitors.values()) if monitor.live_requested]
            if feeds and all(time.monotonic() - feed.last_live <= 3 for feed in feeds):
                try:
                    requests.post(url, timeout=5, allow_redirects=False).raise_for_status()
                except requests.RequestException:
                    continue

    def close(self):
        self.closed.set()
        for monitor in tuple(self.monitors.values()):
            monitor.close()
        self.root.destroy()


if __name__ == "__main__":
    os.environ.setdefault("INCIDENT_DIR", str(ROOT / "artifacts"))
    app = tk.Tk()
    CameraDesk(app)
    app.mainloop()
