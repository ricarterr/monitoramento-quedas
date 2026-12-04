import logging
import os
import subprocess
import time
from bisect import bisect_left
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from pathlib import Path
from threading import BoundedSemaphore, Condition, Thread
from uuid import uuid4

import cv2
import numpy as np

from alerts import configured_channels
from body_tracking import BodyTracking, draw_body
from detector import FallDetector, measure
from ptz import PanFollow


LOG = logging.getLogger("monitor")
CLIP_SIDE = 5
FRAME_SIZE = (640, 480)
PORTRAIT_FRAME_SIZE = (480, 640)
WINDOW_TITLE = "Monitoramento de quedas"
HIDDEN_PROCESS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
INFRARED_CONTRAST = cv2.createCLAHE(clipLimit=1.7, tileGridSize=(8, 8))


class LatestFrameCapture:
    """Mantém somente o quadro mais recente de um stream ao vivo."""

    def __init__(self, capture):
        self.capture = capture
        self.ready = Condition()
        self.latest = None
        self.stopped = False
        self.ended = False
        self.reader = Thread(target=self.drain, daemon=True)
        if self.isOpened():
            self.reader.start()

    def isOpened(self):
        return self.capture.isOpened()

    def drain(self):
        try:
            while True:
                ok, frame = self.capture.read()
                with self.ready:
                    if self.stopped or not ok:
                        return
                    self.latest = frame
                    self.ready.notify()
        finally:
            with self.ready:
                self.ended = True
                self.ready.notify_all()

    def read(self):
        with self.ready:
            self.ready.wait_for(lambda: self.latest is not None or self.ended, timeout=0.15)
            if self.latest is None:
                return (False if self.ended else None), None
            frame, self.latest = self.latest, None
            return True, frame

    def release(self):
        with self.ready:
            self.stopped = True
        if self.reader.ident is not None:
            self.reader.join()
        self.capture.release()


class VideoAuthenticationError(Exception):
    pass


class FfmpegUdpCapture:
    """Decodifica RTSP com o FFmpeg do sistema em câmeras incompatíveis com o cliente do OpenCV."""

    def __init__(self, source):
        width, height = FRAME_SIZE
        self.frame_bytes = width * height * 3
        filters = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
        self.process = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
             "-rtsp_transport", "udp", "-timeout", "15000000",
             "-buffer_size", "1048576", "-i", source,
             "-map", "0:v:0", "-an", "-vf", filters, "-pix_fmt", "bgr24",
             "-c:v", "rawvideo", "-threads:v", "1", "-fps_mode", "passthrough",
             "-f", "rawvideo", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=HIDDEN_PROCESS,
        )

        self.ready = Condition()
        self.latest = None
        self.ended = False
        self.received_frame = False
        self.last_received = time.monotonic()
        self.authentication_failed = False
        self.error_reader = Thread(target=self.drain_errors, daemon=True)
        self.error_reader.start()
        self.reader = Thread(target=self.drain, daemon=True)
        self.reader.start()

    def drain_errors(self):
        for line in self.process.stderr:
            if any(marker in line.lower() for marker in (b"401 unauthorized", b"403 forbidden")):
                self.authentication_failed = True

    def drain(self):
        try:
            while data := self.process.stdout.read(self.frame_bytes):
                if len(data) != self.frame_bytes:
                    break
                with self.ready:
                    self.latest = data
                    self.received_frame = True
                    self.last_received = time.monotonic()
                    self.ready.notify()
        finally:
            with self.ready:
                self.ended = True
                self.ready.notify()

    def isOpened(self):
        return self.process.poll() is None

    def read(self):
        with self.ready:
            self.ready.wait_for(lambda: self.latest is not None or self.ended, timeout=0.15)
            if self.latest is None:
                timeout = 9 if self.received_frame else 15
                if self.ended or time.monotonic() - self.last_received >= timeout:
                    return False, None
                return None, None
            data, self.latest = self.latest, None
        width, height = FRAME_SIZE
        return True, np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)

    def release(self):
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.reader.join(timeout=2)
        self.error_reader.join(timeout=2)
        self.process.stdout.close()
        self.process.stderr.close()


def encode_clip(samples, onset, fps, output):
    timestamps = [stamp for stamp, _ in samples]
    frames = []
    for index in range(CLIP_SIDE * 2 * fps):
        target = onset - CLIP_SIDE + index / fps
        after = bisect_left(timestamps, target)
        nearest = min((i for i in (after - 1, after) if 0 <= i < len(samples)),
                      key=lambda i: abs(timestamps[i] - target))
        frames.append(samples[nearest][1])
    temporary = output.with_suffix(".tmp.mp4")
    try:
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe",
             "-framerate", str(fps), "-vcodec", "mjpeg", "-i", "pipe:0", "-an",
             "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", str(temporary)],
            input=b"".join(frames), check=True, timeout=60, creationflags=HIDDEN_PROCESS,
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def publish(directory, samples, onset, fps, message, channels):
    output = directory / "incident.mp4"
    try:
        encode_clip(samples, onset, fps, output)
    except (subprocess.SubprocessError, OSError) as error:
        LOG.error("%s: falha ao codificar o clipe (%s)", directory.name, type(error).__name__)
        return
    LOG.info("Incidente registrado: %s", directory)
    for name, send in channels:
        try:
            send(message, directory / "snapshot.jpg", output)
            LOG.info("%s: enviado pelo canal %s", directory.name, name)
        except Exception as error:
            LOG.error("%s: %s falha no envio (%s)", directory.name, name, type(error).__name__)


def queue_clip(fall, directory, message, ring, fps, channels, executor, slots):
    start, end = fall.onset - CLIP_SIDE, fall.onset + CLIP_SIDE
    samples = [(ts, data) for ts, data in ring if start - 0.3 <= ts <= end + 0.3]
    if not samples:
        LOG.warning("%s: clipe indisponível", directory.name)
        return
    if samples[0][0] > start + 0.3 or samples[-1][0] < end - 0.3:
        LOG.warning("%s: o clipe repete quadros nos trechos sem vídeo", directory.name)
    if not slots.acquire(blocking=False):
        LOG.error("%s: fila de processamento lotada, imagem preservada", directory.name)
        return
    job = executor.submit(publish, directory, samples, fall.onset, fps, message, channels)
    job.add_done_callback(lambda _: slots.release())


def has_person_evidence(joints, score):
    if joints is None or score < 0.31:
        return False
    reliable = {index for index, joint in enumerate(joints) if joint[2] >= 0.42}
    body = reliable.intersection(range(5, 17))
    links = ((5, 6), (5, 7), (6, 8), (5, 11), (6, 12), (11, 12),
             (11, 13), (12, 14), (13, 15), (14, 16))
    connected = any(a in body and b in body for a, b in links)
    face_and_shoulder = (len(reliable.intersection(range(5))) >= 3
                         and bool(body.intersection((5, 6))) and score >= 0.55)
    return (len(body) >= 3 and connected) or face_and_shoulder


def infrared_input(frame):
    sample = frame[::8, ::8]
    monochrome = np.mean(np.max(sample, axis=2) - np.min(sample, axis=2)) < 5
    if not monochrome:
        return frame, False
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    enhanced = INFRARED_CONTRAST.apply(gray)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR), True


def remove_missing_landmarks(joints):
    if joints is None:
        return None
    # O Ultralytics pode zerar a posição de um ponto e preservar sua confiança.
    return [(x, y, score if x or y else 0.0) for x, y, score in joints]


def observations(model, frame, threshold, known_ids=()):
    image, infrared = infrared_input(frame)
    pose_threshold = max(0.33, threshold - 0.06) if infrared else threshold
    result = model.track(image, persist=True, tracker="bytetrack.yaml", verbose=False,
                         device=os.getenv("DEVICE", "cpu"), classes=[0], imgsz=640)[0]
    boxes = result.boxes.xyxy.cpu().tolist()
    scores = result.boxes.conf.cpu().tolist()
    track_ids = result.boxes.id.int().cpu().tolist() if result.boxes.id is not None else [None] * len(boxes)
    points = result.keypoints.data.cpu().tolist() if result.keypoints is not None else [None] * len(boxes)
    visible = []
    for track_id, box, score, joints in zip(track_ids, boxes, scores, points):
        joints = remove_missing_landmarks(joints)
        verified_person = has_person_evidence(joints, score)
        if not verified_person and (track_id not in known_ids or score < 0.42):
            continue
        pose = measure(joints, box, score, pose_threshold) if verified_person else None
        visible.append((track_id, pose, box, joints))
    return visible


def snapshot(frame, box, joints, path):
    marked = frame.copy()
    x1, y1, x2, y2 = map(int, box)
    cv2.rectangle(marked, (x1, y1), (x2, y2), (30, 35, 255), 2)
    for a, b in ((5, 6), (5, 11), (6, 12), (11, 12), (11, 13), (12, 14),
                 (13, 15), (14, 16), (5, 7), (6, 8), (7, 9), (8, 10)):
        if joints is not None and min(joints[a][2], joints[b][2]) >= 0.4:
            cv2.line(marked, tuple(map(int, joints[a][:2])), tuple(map(int, joints[b][:2])),
                     (0, 230, 255), 2)
    if not cv2.imwrite(str(path), marked):
        raise OSError("Não foi possível salvar a imagem do incidente")


def fit_frame(frame, size=FRAME_SIZE):
    width, height = size
    source_height, source_width = frame.shape[:2]
    scale = min(width / source_width, height / source_height)
    resized = cv2.resize(frame, (max(1, round(source_width * scale)),
                                 max(1, round(source_height * scale))))
    top = (height - resized.shape[0]) // 2
    left = (width - resized.shape[1]) // 2
    return cv2.copyMakeBorder(resized, top, height - resized.shape[0] - top, left,
                              width - resized.shape[1] - left, cv2.BORDER_CONSTANT)


def show_preview(frame, status):
    display = frame.copy()
    cv2.rectangle(display, (0, 0), (display.shape[1], 34), (24, 24, 24), -1)
    cv2.putText(display, status + "  |  Q para sair", (10, 23), cv2.FONT_HERSHEY_SIMPLEX,
                0.57, (255, 255, 255), 1, cv2.LINE_AA)
    try:
        _, _, width, height = cv2.getWindowImageRect(WINDOW_TITLE)
        if width > 0 and height > 0:
            display = fit_frame(display, (width, height))
        cv2.imshow(WINDOW_TITLE, display)
        return cv2.waitKey(1) & 0xFF == ord("q") or cv2.getWindowProperty(
            WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        return True


def run_stream(cap, model, is_file, fps, floor_seconds, threshold, executor, channels, follow=None,
               render=None, stop=None, observe=observations, camera_name=None):
    detector = FallDetector(floor_seconds, elevated=os.getenv("ELEVATED_FALLS") == "1",
                            alert_on_lying=os.getenv("ALERT_ON_LYING") == "1",
                            rapid_motion=os.getenv("RAPID_MOTION", "1") == "1")
    ring = deque()
    pending = []
    render = render or (show_preview if os.getenv("MONITOR_PREVIEW") == "1" else None)
    preview = render is not None
    preview_frames = 0
    preview_started = time.monotonic()
    display_fps = 0.0
    blank = np.zeros((FRAME_SIZE[1], FRAME_SIZE[0], 3), dtype=np.uint8) if preview else None
    last_frame_at = time.monotonic()
    trails = {}
    body_tracking = BodyTracking()
    slots = BoundedSemaphore(8)
    next_frame = 0.0
    source_fps = cap.get(cv2.CAP_PROP_FPS) if is_file else 0
    if is_file and not source_fps > 0:
        raise ValueError("O arquivo de vídeo não informa sua taxa de quadros")
    frame_size = FRAME_SIZE
    file_index = -1
    initialized = time.monotonic()
    wall_start = datetime.now(timezone.utc)

    while stop is None or not stop.is_set():
        ok, raw = cap.read()
        if ok is None:
            if preview and time.monotonic() - last_frame_at >= 2:
                status = "AGUARDANDO PRIMEIRA IMAGEM" if file_index < 0 else "SEM VIDEO | aguardando camera"
                if render(blank, status):
                    return True
            continue
        if not ok:
            if is_file and file_index < 0:
                raise OSError("Não foi possível ler o primeiro quadro do arquivo")
            break
        last_frame_at = time.monotonic()
        file_index += 1
        if file_index == 0 and raw.shape[0] > raw.shape[1]:
            frame_size = PORTRAIT_FRAME_SIZE
        stamp = file_index / source_fps if is_file else time.monotonic() - initialized
        if stamp + 1e-6 < next_frame:
            continue
        next_frame = (int((stamp + 1e-6) * fps) + 1) / fps
        frame = fit_frame(raw, frame_size)
        encoded, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not encoded:
            continue
        ring.append((stamp, jpeg.tobytes()))
        while ring and ring[0][0] < stamp - floor_seconds - 7:
            ring.popleft()

        detected = observe(model, frame, threshold, detector.tracks)
        skeletons = body_tracking.update(frame, detected, stamp)
        measured = {}
        for index, (key, pose, box, joints) in enumerate(detected):
            if key is None:
                continue
            if pose is None and key in detector.tracks:
                torso = skeletons[index]
                for shoulder, hip in ((5, 11), (6, 12)):
                    if shoulder not in torso or hip not in torso:
                        continue
                    a, b = torso[shoulder], torso[hip]
                    if a[2] == b[2]:
                        continue
                    # O ponto estimado mantém uma suspeita em avaliação por até 0,35 s.
                    if not detector.tracks[key].candidate:
                        continue
                    bridged = [[0.0, 0.0, 0.0] for _ in range(17)]
                    bridged[shoulder] = [a[0], a[1], threshold]
                    bridged[hip] = [b[0], b[1], threshold]
                    pose = measure(bridged, box, threshold, threshold)
                    if pose is not None:
                        pose = replace(pose, inferred=True)
                        break
            if pose is not None:
                measured[key] = pose
        falls = detector.update(stamp, measured)
        if follow:
            follow.update(detected, detector.tracks, *frame_size)
        evidence = {key: (box, joints) for key, _, box, joints in detected if key is not None}
        if detector.alert_on_lying:
            for key, pose, box, _ in detected:
                track = detector.tracks.get(key)
                if key not in measured and track:
                    fallback = track.check_lying_box(stamp, box, floor_seconds)
                    if fallback:
                        falls.append((key, fallback))
        for key, fall in falls:
            identifier = uuid4().hex
            directory = Path(os.getenv("INCIDENT_DIR", "/data")) / identifier
            directory.mkdir(parents=True)
            box, joints = evidence[key]
            snapshot(frame, box, joints, directory / "snapshot.jpg")
            when = wall_start + timedelta(seconds=fall.onset)
            clock_label = "horário simulado (UTC)" if is_file else "UTC"
            reason = "Transicao de queda observada"
            if fall.prolonged_lying:
                reason = "Pessoa deitada por tempo prolongado"
            elif fall.rapid_motion:
                reason = "Descida e rotação rápidas do tronco observadas"
            elif fall.seated_impact:
                reason = "Desequilibrio seguido de postura sentada" if fall.staged else "Descida brusca seguida de postura sentada"
            elif fall.staged:
                reason = "Desequilibrio seguido de postura deitada"
            position = f"Posição no vídeo: {fall.onset:.2f} s\n" if is_file else ""
            message = (f"Possível queda — {os.getenv('SITE', 'Unidade')}\n"
                       f"Câmera: {camera_name or os.getenv('CAMERA', 'Entrada')}\n"
                       f"{reason}\n"
                       f"Data ({clock_label}): {when.isoformat(timespec='seconds')}\n"
                       f"{position}"
                       f"Confiança da pose: {fall.confidence:.0%}\n"
                       f"Incidente: {identifier}")
            (directory / "message.txt").write_text(message, encoding="utf-8")
            pending.append((fall, directory, message))
            LOG.info("Alerta de queda registrado: %s", identifier)

        remaining = []
        for fall, directory, message in pending:
            if stamp < fall.onset + CLIP_SIDE:
                remaining.append((fall, directory, message))
                continue
            queue_clip(fall, directory, message, ring, fps, channels, executor, slots)
        pending = remaining

        if preview:
            display = frame.copy()
            trails = {key: trace for key, trace in trails.items() if stamp - trace[-1][0] <= 1.0}
            for index, (track_id, pose, box, _) in enumerate(detected):
                x1, y1, x2, y2 = map(int, box)
                track = detector.tracks.get(track_id)
                color, label = (80, 220, 110), "MONITORANDO"
                if track and track.latched:
                    label = "POSSIVEL QUEDA | DEITADO" if track.prolonged_lying_alert else "QUEDA DETECTADA"
                    if track.seated_impact_alert:
                        label = "POSSIVEL QUEDA | SENTADO"
                    if track.rapid_motion_alert:
                        label = "POSSIVEL QUEDA | MOVIMENTO RAPIDO"
                    color = (35, 35, 245)
                elif track and (track.candidate or track.seated_candidate):
                    observed = stamp - track.seated_candidate[0] if track.seated_candidate else track.observed_floor_seconds
                    remaining_seconds = max(0.0, floor_seconds - observed)
                    color, label = (0, 220, 255), f"VERIFICANDO QUEDA | {remaining_seconds:.1f}s"
                elif track and track.imbalance and pose is not None and not pose.upright:
                    color, label = (0, 220, 255), "DESEQUILIBRIO"
                elif pose is None or track_id is None:
                    color, label = (80, 220, 110), "PESSOA | POSE INCOMPLETA"
                elif pose.angle >= 50 and pose.width_ratio >= 0.8:
                    color, label = (220, 180, 75), "DEITADO"
                if track_id is not None:
                    label = f"#{track_id} {label}"
                    trace = trails.setdefault(track_id, deque(maxlen=12))
                    trace.append((stamp, ((x1 + x2) // 2, (y1 + y2) // 2)))
                    if len(trace) > 1:
                        cv2.polylines(display, [np.array([xy for _, xy in trace], dtype=np.int32)],
                                      False, color, 2, cv2.LINE_AA)
                draw_body(display, skeletons[index], color)
                cv2.rectangle(display, (x1, y1), (x2, y2), color, 3)
                cv2.putText(display, label, (max(0, x1), max(54, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
            preview_frames += 1
            current = time.monotonic()
            elapsed = current - preview_started
            if elapsed >= 1:
                display_fps = preview_frames / elapsed
                preview_started, preview_frames = current, 0
            status = "ARQUIVO" if is_file else "AO VIVO"
            alert = "  |  POSSIVEL QUEDA" if falls and render is not show_preview else ""
            if render(display, f"{status}  |  {display_fps:.1f} FPS  |  {len(detected)} pessoa(s){alert}"):
                return True


    for fall, directory, message in pending:
        if is_file:
            queue_clip(fall, directory, message, ring, fps, channels, executor, slots)
        else:
            LOG.warning("%s: o vídeo parou antes do fim do clipe, imagem preservada", directory.name)


def main(source=None, model=None, render=None, stop=None, observe=observations, rtsp_udp=False, camera_name=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
    source = source if source is not None else os.environ["SOURCE"]
    fps = int(os.getenv("FPS", "8"))
    floor_seconds = float(os.getenv("FLOOR_SECONDS", "5"))
    threshold = float(os.getenv("POSE_MIN", "0.4"))
    if not 5 <= fps <= 10 or not 3 <= floor_seconds <= 15 or not 0 < threshold <= 1:
        raise ValueError("Use FPS entre 5 e 10, FLOOR_SECONDS entre 3 e 15 e POSE_MIN maior que 0 e até 1")
    channels = configured_channels()
    is_local = "://" not in source
    is_file = is_local and not source.isdigit() and not source.startswith("/dev/")
    if is_file and not Path(source).is_file():
        raise FileNotFoundError("O arquivo de vídeo configurado está indisponível")
    if not channels:
        LOG.info("Sem canal de alerta configurado. Os incidentes serão salvos localmente.")

    if model is None:
        from ultralytics import YOLO
        model = YOLO(os.getenv("MODEL", "yolov8n-pose.pt"))
    preview = render is None and os.getenv("MONITOR_PREVIEW") == "1"
    if preview:
        cv2.namedWindow(WINDOW_TITLE, cv2.WINDOW_NORMAL | cv2.WINDOW_FREERATIO)
        cv2.resizeWindow(WINDOW_TITLE, 960, 720)
    with ThreadPoolExecutor(max_workers=2) as executor, ThreadPoolExecutor(max_workers=1) as ptz_executor:
        follow = None
        if os.getenv("PTZ_FOLLOW") == "1" and source.lower().startswith("rtsp://"):
            follow = PanFollow(os.environ["PTZ_ENDPOINT"], os.environ["PTZ_PROFILE"], ptz_executor)
            LOG.info("Rastreamento físico PTZ ligado")
        while stop is None or not stop.is_set():
            if follow:
                follow.reset_target()
            if is_local:
                cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
            elif source.lower().startswith("rtsp://") and (rtsp_udp or os.getenv("OPENCV_FFMPEG_CAPTURE_OPTIONS") == "rtsp_transport;udp"):
                cap = FfmpegUdpCapture(source)
            else:
                cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
                ])
                if source.lower().startswith(("rtsp://", "rtsps://")):
                    cap = LatestFrameCapture(cap)
            try:
                if cap.isOpened():
                    # Os identificadores do ByteTrack e o histórico valem para uma transmissão contínua.
                    if getattr(getattr(model, "predictor", None), "trackers", None):
                        for tracker in model.predictor.trackers:
                            tracker.reset()
                    if run_stream(cap, model, is_file, fps, floor_seconds, threshold, executor, channels,
                                  follow, render, stop, observe, camera_name):
                        return
                elif is_file:
                    raise OSError("Não foi possível decodificar o arquivo configurado")
            finally:
                cap.release()
            if is_file or (stop is not None and stop.is_set()):
                return
            if getattr(cap, "authentication_failed", False):
                raise VideoAuthenticationError("A câmera recusou o login do vídeo. Use o usuário e a senha locais da conexão NVR/RTSP.")
            LOG.warning("Câmera indisponível ou desconectada. Nova tentativa em 3 segundos.")
            if render is not None:
                if render(None, "RECONECTANDO CAMERA"):
                    return
                stop.wait(3) if stop is not None else time.sleep(3)
            elif preview:
                blank = np.zeros((FRAME_SIZE[1], FRAME_SIZE[0], 3), dtype=np.uint8)
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    if show_preview(blank, "RECONECTANDO CAMERA"):
                        return
                    time.sleep(0.1)
            else:
                time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    finally:
        if os.getenv("MONITOR_PREVIEW") == "1":
            cv2.destroyAllWindows()
