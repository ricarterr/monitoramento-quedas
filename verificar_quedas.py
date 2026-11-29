"""Valida sequências sintéticas de quedas e movimentos cotidianos a 8 quadros por segundo."""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ai-worker"))
from detector import FallDetector, Pose

up = Pose(130, 8, .52, 175, .9, 63, standing_evidence=True)
trip = Pose(164, 41, .65, 142, .88, 106)
support = Pose(173, 36, .66, 138, .88, 112)
sit = Pose(194, 23, .96, 116, .87, 124)
hard = Pose(235, 24, .96, 105, .87, 152)
flat = Pose(235, 75, 1.65, 75, .87, 186)
slow = [Pose(130 + 64 * i / 24, 8 + 15 * i / 24, .52 + .44 * i / 24,
             175 - 59 * i / 24, .9, 63 + 61 * i / 24) for i in range(1,25)]
cases = (
    ("queda direta", [up]*12 + [flat]*32, (False, False)),
    ("descida brusca sentada", [up]*12 + [hard]*32, (True, False)),
    ("tropeço e apoio, termina sentado", [up]*12 + [trip]*4 + [support]*12 + [sit]*32, (True, True)),
    ("desequilibrio, termina deitado", [up]*12 + [trip]*4 + [support]*12 + [flat]*32, (False, True)),
    ("tropeço com recuperação", [up]*12 + [trip]*4 + [up]*32, None),
    ("sentar devagar", [up]*12 + slow + [sit]*32, None),
    ("pessoa em pe", [up]*48, None),
)
for name, poses, expected in cases:
    detector = FallDetector(3, elevated=True, alert_on_lying=True)
    actual = [(ev.seated_impact, ev.staged) for i, pose in enumerate(poses)
              for _, ev in detector.update(i/8, {1: pose})]
    assert actual == ([expected] if expected else []), (name, expected, actual)
    print("OK:", name)

detector = FallDetector(3)
poses = [up] * 12 + [flat] + [replace(flat, inferred=True)] * 25 + [flat]
for index, pose in enumerate(poses):
    assert not detector.update(index / 8, {1: pose}), index
for index in range(len(poses), len(poses) + 23):
    assert not detector.update(index / 8, {1: flat}), index
assert [track_id for track_id, _ in detector.update((len(poses) + 23) / 8, {1: flat})] == [1]
print("OK: pose inferida preserva suspeita sem antecipar confirmacao")

rapid_motion = [up] * 4 + [trip, Pose(189, 58, .72, 126, .88, 122)]
detector = FallDetector(3)
rapid_events = [event for index, pose in enumerate(rapid_motion)
                for _, event in detector.update(index / 8, {1: pose})]
assert len(rapid_events) == 1 and rapid_events[0].rapid_motion, rapid_events
print("OK: descida e rotacao progressivas alertam antes da espera no chao")

detector = FallDetector(3, rapid_motion=False)
for index, pose in enumerate(rapid_motion):
    assert not detector.update(index / 8, {1: pose})
print("OK: alerta rapido pode ser desativado")
