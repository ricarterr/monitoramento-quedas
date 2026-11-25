import cv2
import numpy as np


LINKS = (
    (0, 5), (0, 6), (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
)


class BodyTracking:
    def __init__(self):
        self.previous_gray = None
        self.previous = {}
        self.previous_time = None

    def update(self, frame, detections, now):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        recent = self.previous_time is not None and 0 < now - self.previous_time <= 0.4
        if not recent:
            self.previous = {}
        tracked = {}
        for index, (track_id, _, box, landmarks) in enumerate(detections):
            previous = self.previous.get(track_id)
            tracked[index] = self.joints(gray, box, landmarks, previous, now)
        self.previous = {
            track_id: tracked[index] for index, (track_id, _, _, _) in enumerate(detections)
            if track_id is not None
        }
        self.previous_time = now
        self.previous_gray = gray
        return tracked

    def joints(self, gray, box, landmarks, previous, now):
        current = {}
        if landmarks is not None:
            for index, (x, y, confidence) in enumerate(landmarks):
                if confidence >= 0.43 and inside(box, x, y):
                    if previous and index in previous and not previous[index][2]:
                        old_x, old_y, _, _ = previous[index]
                        if np.hypot(x - old_x, y - old_y) <= 30:
                            x, y = .75 * x + .25 * old_x, .75 * y + .25 * old_y
                    current[index] = (x, y, False, now)
        if previous:
            missing = [index for index, (_, _, _, seen) in previous.items()
                       if index not in current and now - seen <= 0.35]
            current.update(self.propagate(gray, box, previous, missing))
        return current

    def propagate(self, gray, box, previous, missing):
        if not missing:
            return {}
        start = np.array([previous[index][:2] for index in missing], np.float32).reshape(-1, 1, 2)
        options = {"winSize": (19, 19), "maxLevel": 2}
        moved, valid, _ = cv2.calcOpticalFlowPyrLK(self.previous_gray, gray, start, None, **options)
        if moved is None or valid is None:
            return {}
        back, reversible, _ = cv2.calcOpticalFlowPyrLK(gray, self.previous_gray, moved, None, **options)
        if back is None or reversible is None:
            return {}
        error = np.linalg.norm((start - back).reshape(-1, 2), axis=1)
        propagated = {}
        for i, (x, y) in enumerate(moved.reshape(-1, 2)):
            if valid[i, 0] and reversible[i, 0] and error[i] <= 1.6 and inside(box, x, y):
                index = missing[i]
                propagated[index] = (x, y, True, previous[index][3])
        return propagated


def inside(box, x, y):
    x1, y1, x2, y2 = box
    return x1 - 5 <= x <= x2 + 5 and y1 - 5 <= y <= y2 + 5


def draw_body(frame, joints, color):
    for a, b in LINKS:
        if a in joints and b in joints:
            x1, y1, estimated_a, _ = joints[a]
            x2, y2, estimated_b, _ = joints[b]
            cv2.line(frame, (round(x1), round(y1)), (round(x2), round(y2)),
                     (165, 190, 220) if estimated_a or estimated_b else color, 2, cv2.LINE_AA)
    for x, y, estimated, _ in joints.values():
        cv2.circle(frame, (round(x), round(y)), 4, (165, 190, 220) if estimated else color,
                   1 if estimated else -1, cv2.LINE_AA)
