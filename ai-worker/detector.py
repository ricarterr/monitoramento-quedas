from collections import deque
from dataclasses import dataclass
from math import atan2, degrees


MAX_POSE_GAP = 1.25


@dataclass(frozen=True)
class Pose:
    hip_y: float
    angle: float
    width_ratio: float
    height: float
    confidence: float
    shoulder_y: float | None = None
    inferred: bool = False
    standing_evidence: bool = False

    def descent_from(self, reference, elevated):
        descent = self.hip_y - reference.hip_y
        if elevated and self.shoulder_y is not None and reference.shoulder_y is not None:
            descent = max(descent, self.shoulder_y - reference.shoulder_y)
        return descent / reference.height

    @property
    def upright(self):
        return self.angle < 30 and self.width_ratio < 0.8

    def near_floor(self, reference, elevated=False):
        descent = self.descent_from(reference, elevated)
        if descent < (0.09 if elevated else 0.16):
            return False
        sideways = self.angle >= 50 and self.width_ratio >= 0.8
        foreshortened = (self.angle >= 38 and self.width_ratio >= 0.65
                         and self.height <= reference.height * 0.65)
        elevated_rotation = (elevated and self.angle >= 45 and self.angle - reference.angle >= 25
                             and self.width_ratio >= 0.85)
        return sideways or foreshortened or elevated_rotation


@dataclass(frozen=True)
class Fall:
    onset: float
    confidence: float
    prolonged_lying: bool = False
    seated_impact: bool = False
    staged: bool = False
    rapid_motion: bool = False


class FallDetector:
    def __init__(self, floor_seconds, elevated=False, alert_on_lying=False, rapid_motion=True):
        self.floor_seconds = floor_seconds
        self.elevated = elevated
        self.alert_on_lying = alert_on_lying
        self.rapid_motion = rapid_motion
        self.tracks = {}

    def update(self, now, observations):
        confirmed = []
        for track_id, pose in observations.items():
            track = self.tracks.setdefault(track_id, Track())
            fall = track.update(now, pose, self.floor_seconds, self.elevated, self.rapid_motion)
            if fall is None and self.alert_on_lying:
                fall = track.check_prolonged_lying(now, pose, self.floor_seconds)
            if fall:
                confirmed.append((track_id, fall))
        for track_id, track in list(self.tracks.items()):
            if track_id not in observations:
                track.last_observed_floor = None
            gap = now - track.last_seen
            if gap > MAX_POSE_GAP:
                if not track.latched:
                    track.reset_candidate()
                track.recovery_since = None
                track.history.clear()
            if gap > 10:
                del self.tracks[track_id]
        return confirmed


class Track:
    def __init__(self):
        self.history = deque()
        self.motion_history = deque(maxlen=12)
        self.last_seen = float("-inf")
        self.latched = False
        self.recovery_since = None
        self.lying_since = None
        self.last_lying = None
        self.prolonged_lying_alert = False
        self.seated_impact_alert = False
        self.rapid_motion_alert = False
        self.seated_candidate = None
        self.imbalance = None
        self.reset_candidate()

    def reset_candidate(self):
        self.candidate = None
        self.reference = None
        self.last_floor = None
        self.last_observed_floor = None
        self.observed_floor_seconds = 0.0

    def update(self, now, pose, floor_seconds, elevated, rapid_motion):
        previous = self.last_pose if now - self.last_seen <= 0.4 else None
        if now - self.last_seen > MAX_POSE_GAP:
            self.recovery_since = None
            if not self.latched:
                self.reset_candidate()
            self.history.clear()
            self.motion_history.clear()
            self.imbalance = None
            self.seated_candidate = None
        self.last_seen = now
        self.last_pose = pose
        while self.history and now - self.history[0][0] > 2.0:
            self.history.popleft()

        if self.latched:
            rise = (self.last_floor_hip - pose.hip_y) / self.reference.height
            restored_height = pose.height >= self.reference.height * 0.78
            taller_than_fall = pose.height >= self.last_floor_height * 1.18
            vertical = pose.angle < 32 and pose.width_ratio < 1.0
            recovered = (not pose.inferred and (pose.standing_evidence or
                         (vertical and restored_height and (rise >= 0.06 or taller_than_fall))))
            if not recovered:
                self.recovery_since = None
                return None
            if self.recovery_since is None:
                self.recovery_since = now
                return None
            recovery_delay = 0.75 if pose.standing_evidence else 1.5
            if now - self.recovery_since < recovery_delay:
                return None
            self.latched = False
            self.prolonged_lying_alert = False
            self.seated_impact_alert = False
            self.rapid_motion_alert = False
            self.seated_candidate = None
            self.imbalance = None
            self.recovery_since = None

        if rapid_motion and not pose.inferred:
            self.motion_history.append((now, pose))

        if pose.standing_evidence and not pose.inferred:
            self.reset_candidate()
            self.seated_candidate = None
            if self.imbalance and now - self.imbalance[0] > 0.75:
                self.imbalance = None
            self.lying_since = self.last_lying = None
            self.history.append((now, pose))
            return None

        if rapid_motion:
            rapid_fall = self.check_rapid_motion(now, pose, previous)
            if rapid_fall:
                return rapid_fall

        if elevated and not pose.inferred:
            seated_fall = self.check_seated_impact(now, pose, floor_seconds)
            if seated_fall:
                return seated_fall

        seated_or_upright = pose.upright or (elevated and pose.angle < 30 and pose.width_ratio < 1.2)
        if seated_or_upright and not pose.inferred:
            self.reset_candidate()
            self.history.append((now, pose))
            return None

        if self.candidate and now - self.last_floor > MAX_POSE_GAP:
            self.reset_candidate()
        if self.candidate:
            if not pose.near_floor(self.reference, elevated):
                self.last_observed_floor = None
                return None
            self.last_floor = now
            if pose.inferred:
                self.last_observed_floor = None
                return None
            if self.last_observed_floor is not None:
                dt = now - self.last_observed_floor
                if dt <= 0.40:
                    self.observed_floor_seconds += dt
            self.last_observed_floor = now
            if self.observed_floor_seconds >= floor_seconds:
                self.latched = True
                self.last_floor_hip = pose.hip_y
                self.last_floor_height = pose.height
                return self.candidate
            return None

        if pose.inferred:
            return None

        min_descent = 0.11 if elevated else 0.20
        min_speed = 0.22 if elevated else 0.26
        if elevated and self.imbalance:
            _, reference = self.imbalance
            if pose.near_floor(reference, elevated=True):
                self.reference = reference
                self.last_floor = self.last_observed_floor = now
                self.candidate = Fall(now, min(pose.confidence, reference.confidence), staged=True)
                self.imbalance = None
                return None

        for then, upright in self.history:
            elapsed = now - then
            descent = pose.descent_from(upright, elevated)
            if (elapsed >= 0.12 and descent >= min_descent and descent / elapsed >= min_speed
                    and pose.near_floor(upright, elevated)):
                self.reference = upright
                self.last_floor = self.last_observed_floor = now
                self.candidate = Fall(now, min(pose.confidence, upright.confidence))
                self.history.clear()
                break
        return None

    def check_rapid_motion(self, now, pose, previous):
        if (pose.inferred or previous is None or previous.inferred or pose.shoulder_y is None
                or not 22 <= previous.angle <= 65 or pose.angle < max(45, previous.angle + 10)):
            return None
        for then, reference in reversed(self.motion_history):
            if not 0.20 <= now - then <= 0.9 or reference.shoulder_y is None or reference.angle > 35:
                continue
            shoulder_drop = (pose.shoulder_y - reference.shoulder_y) / reference.height
            hip_drop = (pose.hip_y - reference.hip_y) / reference.height
            torso_rotated = pose.angle - reference.angle >= 30
            body_lowered = hip_drop >= 0.20 or (pose.angle >= 65 and pose.height <= reference.height * 0.78)
            if shoulder_drop >= 0.24 and torso_rotated and body_lowered:
                self.reset_candidate()
                self.reference = reference
                self.last_floor_hip = pose.hip_y
                self.last_floor_height = pose.height
                self.latched = True
                self.rapid_motion_alert = True
                return Fall(now, min(pose.confidence, previous.confidence, reference.confidence), rapid_motion=True)
        return None


    def check_seated_impact(self, now, pose, floor_seconds):
        if self.seated_candidate:
            onset, reference, last, staged = self.seated_candidate
            low = (pose.angle < 43 and pose.height <= reference.height * 0.76
                   and (pose.hip_y - reference.hip_y) >= reference.height * 0.22)
            if now - last > 0.5 or not low:
                self.seated_candidate = None
                return None
            self.seated_candidate = (onset, reference, now, staged)
            if now - onset >= floor_seconds:
                self.reference = reference
                self.last_floor_hip = pose.hip_y
                self.last_floor_height = pose.height
                self.latched = True
                self.seated_impact_alert = True
                self.seated_candidate = None
                return Fall(onset, min(pose.confidence, reference.confidence), seated_impact=True, staged=staged)
            return None

        if self.imbalance and now - self.imbalance[0] > 4.0:
            self.imbalance = None
        if self.imbalance:
            _, reference = self.imbalance
            if pose.angle < 43 and pose.height <= reference.height * 0.76:
                if (pose.hip_y - reference.hip_y) >= reference.height * 0.24:
                    self.seated_candidate = (now, reference, now, True)
                    self.imbalance = None
                    return None

        for then, reference in self.history:
            elapsed = now - then
            if not 0.12 <= elapsed <= 0.8 or not reference.upright:
                continue
            tilt = pose.angle - reference.angle
            descent = pose.descent_from(reference, elevated=True)
            if (33 <= pose.angle <= 60 and tilt >= 23 and descent >= 0.14
                    and descent / elapsed >= 0.30 and not self.imbalance):
                self.imbalance = (now, reference)
                break

        if pose.angle >= 43 or pose.shoulder_y is None:
            return None
        for then, upright in self.history:
            elapsed = now - then
            if not 0.12 <= elapsed <= 0.65 or not upright.upright or upright.shoulder_y is None:
                continue
            drop = (pose.hip_y - upright.hip_y) / upright.height
            shoulders = (pose.shoulder_y - upright.shoulder_y) / upright.height
            if (drop >= 0.32 and drop / elapsed >= 0.65 and shoulders >= 0.25
                    and pose.height <= upright.height * 0.72):
                self.seated_candidate = (now, upright, now, False)
                return None
        return None

    def check_lying_box(self, now, box, floor_seconds):
        # A caixa pode complementar a pose de uma pessoa verificada há pouco.
        if self.latched or now - self.last_seen > floor_seconds + 1:
            return None
        x1, y1, x2, y2 = box
        height = max(1, y2 - y1)
        ratio = (x2 - x1) / height
        if ratio < 1.30:
            self.lying_since = self.last_lying = None
            return None
        if self.last_pose.upright and height > self.last_pose.height * 0.78:
            return None
        fall = self.accumulate_lying(now, self.last_pose, floor_seconds)
        if fall:
            self.last_floor_hip = (y1 + y2) / 2
            self.last_floor_height = height
        return fall

    def check_prolonged_lying(self, now, pose, floor_seconds):
        if self.latched or pose.inferred or pose.standing_evidence:
            return None
        horizontal = (pose.angle >= 48 and pose.width_ratio >= 0.78
                      or pose.angle >= 35 and pose.width_ratio >= 1.25)
        if not horizontal:
            self.lying_since = None
            self.last_lying = None
            return None
        return self.accumulate_lying(now, pose, floor_seconds)

    def accumulate_lying(self, now, pose, floor_seconds):
        if self.last_lying is None or now - self.last_lying > 0.5:
            self.lying_since = now
        self.last_lying = now
        if now - self.lying_since < floor_seconds:
            return None
        self.reference = pose
        self.last_floor_hip = pose.hip_y
        self.last_floor_height = pose.height
        self.latched = True
        self.prolonged_lying_alert = True
        return Fall(self.lying_since, pose.confidence, prolonged_lying=True)


def measure(points, box, person_confidence, threshold):
    # De lado, um ombro e um quadril podem ficar ocultos. Use o lado com pontos confiáveis.
    pairs = [(points[shoulder], points[hip]) for shoulder, hip in ((5, 11), (6, 12))
             if min(points[shoulder][2], points[hip][2], person_confidence) >= threshold]
    if not pairs:
        return None
    dx = sum(hip[0] - shoulder[0] for shoulder, hip in pairs) / len(pairs)
    dy = sum(hip[1] - shoulder[1] for shoulder, hip in pairs) / len(pairs)
    hip_y = sum(hip[1] for _, hip in pairs) / len(pairs)
    shoulder_y = sum(shoulder[1] for shoulder, _ in pairs) / len(pairs)
    confidence = min(person_confidence, *(point[2] for pair in pairs for point in pair))
    x1, y1, x2, y2 = box
    height = y2 - y1
    if height <= 1 or abs(dx) + abs(dy) < 3:
        return None
    standing = False
    if dy > height * 0.14 and abs(dx) < dy * 0.58:
        for hip_index, knee_index, ankle_index in ((11, 13, 15), (12, 14, 16)):
            hip, knee, ankle = (points[i] for i in (hip_index, knee_index, ankle_index))
            if min(hip[2], knee[2], ankle[2]) < max(threshold, 0.43):
                continue
            thigh_y = knee[1] - hip[1]
            shin_y = ankle[1] - knee[1]
            if (thigh_y >= height * 0.10 and shin_y >= height * 0.10
                    and abs(knee[0] - hip[0]) <= thigh_y * 0.7
                    and abs(ankle[0] - knee[0]) <= shin_y * 0.7):
                standing = True
                break
    return Pose(hip_y, degrees(atan2(abs(dx), abs(dy))), (x2 - x1) / height,
                height, confidence, shoulder_y, standing_evidence=standing)
