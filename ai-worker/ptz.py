import logging
import time
from xml.sax.saxutils import escape

import requests


LOG = logging.getLogger("monitor")
PTZ_NS = "http://www.onvif.org/ver20/ptz/wsdl"


def axis_speed(error, deadband):
    if abs(error) <= deadband:
        return 0.0
    speed = min(0.65, 0.42 + abs(error) * 0.55)
    return speed if error > 0 else -speed


class PanFollow:
    def __init__(self, endpoint, profile, executor):
        self.endpoint = endpoint
        self.profile = escape(profile)
        self.executor = executor
        self.target = None
        self.last_seen = 0
        self.next_move = 0
        self.job = None
        self.failed = False

    def move(self, pan, tilt):
        body = (
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            f'xmlns:tptz="{PTZ_NS}" xmlns:tt="http://www.onvif.org/ver10/schema">'
            '<s:Body><tptz:ContinuousMove>'
            f'<tptz:ProfileToken>{self.profile}</tptz:ProfileToken>'
            f'<tptz:Velocity><tt:PanTilt x="{pan:.2f}" y="{tilt:.2f}"/></tptz:Velocity>'
            '<tptz:Timeout>PT0.5S</tptz:Timeout>'
            '</tptz:ContinuousMove></s:Body></s:Envelope>'
        )
        response = requests.post(
            self.endpoint, data=body,
            headers={"Content-Type": f'application/soap+xml; action="{PTZ_NS}/ContinuousMove"'},
            timeout=(1, 1.5), allow_redirects=False,
        )
        if response.status_code != 200 or "ContinuousMoveResponse" not in response.text:
            raise RuntimeError("A câmera não confirmou o movimento")

    def pulse(self, pan, tilt):
        try:
            self.move(pan, tilt)
            time.sleep(0.25)
        finally:
            self.move(0, 0)

    def reset_target(self):
        self.target = None
        self.last_seen = 0

    def update(self, detections, tracks, width, height):
        if self.failed:
            return
        now = time.monotonic()
        if self.job and self.job.done():
            if self.job.exception():
                LOG.warning("PTZ pausado: a câmera deixou de confirmar o giro ou a parada")
                self.failed = True
                return
            self.job = None

        visible = {key: (pose, box) for key, pose, box, _ in detections if key is not None}
        if self.target not in visible:
            if self.target is not None and now - self.last_seen < 0.65:
                return
            self.reset_target()
            if len(visible) != 1:
                return
            self.target = next(iter(visible))
        self.last_seen = now

        pose, box = visible[self.target]
        if self.job or now < self.next_move:
            return
        x1, y1, x2, y2 = box
        if (pose is not None and pose.angle >= 45) or x2 - x1 > (y2 - y1) * 1.15:
            return
        if any(track.latched or track.candidate or track.seated_candidate for track in tracks.values()):
            return

        pan = axis_speed((x1 + x2) / (2 * width) - 0.5, 0.10)
        tilt = axis_speed(0.5 - (y1 + y2) / (2 * height), 0.14)
        if pan or tilt:
            self.next_move = now + 0.55
            self.job = self.executor.submit(self.pulse, pan, tilt)
