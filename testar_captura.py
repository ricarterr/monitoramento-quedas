import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "ai-worker"))
from main import LatestFrameCapture, PORTRAIT_FRAME_SIZE, fit_frame, remove_missing_landmarks


class FakeCapture:
    def __init__(self):
        self.frames = iter(range(3))
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        frame = next(self.frames, None)
        return frame is not None, frame

    def release(self):
        self.released = True


class CaptureTests(unittest.TestCase):
    def test_missing_landmark_is_removed_without_losing_border_points(self):
        landmarks = [(0, 0, 0.48), (0, 20, 0.63), (35, 0, 0.75)]
        self.assertEqual(remove_missing_landmarks(landmarks), [(0, 0, 0.0), *landmarks[1:]])

    def test_live_capture_delivers_latest_frame_before_end(self):
        source = FakeCapture()
        capture = LatestFrameCapture(source)
        try:
            capture.reader.join(timeout=2)
            self.assertFalse(capture.reader.is_alive())
            self.assertEqual(capture.read(), (True, 2))
            self.assertEqual(capture.read(), (False, None))
        finally:
            capture.release()
        self.assertTrue(source.released)

    def test_portrait_preserves_aspect_ratio_and_usable_area(self):
        source = np.full((1920, 1080, 3), 255, dtype=np.uint8)
        frame = fit_frame(source, PORTRAIT_FRAME_SIZE)
        self.assertEqual(frame.shape, (640, 480, 3))
        self.assertEqual(np.count_nonzero(frame[0, :, 0]), 360)


if __name__ == "__main__":
    unittest.main()
