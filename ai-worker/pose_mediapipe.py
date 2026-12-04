from math import hypot
from time import monotonic_ns

import cv2
import mediapipe as mp

from detector import measure
from main import infrared_input


COCO_JOINTS = (0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28)


class MediaPipePose:
    def __init__(self, model_path):
        vision = mp.tasks.vision
        self.landmarker = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO, num_poses=4,
        ))
        self.tracks = {}
        self.next_id = 1
        self.timestamp = 0

    def close(self):
        self.landmarker.close()

    def observe(self, frame, threshold):
        image, infrared = infrared_input(frame)
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        self.timestamp = max(self.timestamp + 1, monotonic_ns() // 1_000_000)
        result = self.landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self.timestamp)
        height, width = frame.shape[:2]
        candidates = []
        for landmarks in result.pose_landmarks:
            points = [(landmarks[i].x * width, landmarks[i].y * height,
                       min(landmarks[i].visibility, landmarks[i].presence)) for i in COCO_JOINTS]
            visible = [(x, y) for x, y, score in points if score >= threshold and 0 <= x < width and 0 <= y < height]
            if len(visible) < 4:
                continue
            xs, ys = zip(*visible)
            box = (min(xs), min(ys), max(xs), max(ys))
            pose = measure(points, box, 1.0, max(.33, threshold - .06) if infrared else threshold)
            candidates.append((pose, box, points))

        self.tracks = {key: (box, stamp) for key, (box, stamp) in self.tracks.items()
                       if self.timestamp - stamp <= 750}
        matches = sorted((distance, key, index)
                         for index, (_, box, _) in enumerate(candidates)
                         for key, (previous, _) in self.tracks.items()
                         if (distance := box_distance(box, previous)) <= .65)
        assignments = {}
        used = set()
        for _, key, index in matches:
            if key not in used and index not in assignments:
                assignments[index] = key
                used.add(key)
        observations = []
        for index, (pose, box, points) in enumerate(candidates):
            key = assignments.get(index)
            if key is None:
                key = self.next_id
                self.next_id += 1
            self.tracks[key] = (box, self.timestamp)
            observations.append((key, pose, box, points))
        return observations


def box_distance(first, second):
    dx = (first[0] + first[2] - second[0] - second[2]) / 2
    dy = (first[1] + first[3] - second[1] - second[3]) / 2
    return hypot(dx, dy) / max(1, second[2] - second[0], second[3] - second[1])


def observe_mediapipe(model, frame, threshold, _known_ids):
    return model.observe(frame, threshold)
