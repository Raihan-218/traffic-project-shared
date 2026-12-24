"""Tests for zones, counting, frame handling and class names.

Module owner: Nitin Kumar (Computer Vision)

Run in the detection environment, because OpenCV is needed.
"""

import pytest

cv2 = pytest.importorskip("cv2")
import numpy as np

from detection.classes import PROJECT_CLASSES, UVH26_NAMES, to_project_class
from detection.evaluate_boxes import iou, match
from detection.frames import DuplicateFilter, FrameSource, is_usable, preprocess
from detection.zone import Detection, Zone, ZoneCounter
from decision.density import PCU


def car(x, y, track=None):
    return Detection("car", 0.9, (x - 5, y - 5, x + 5, y + 5), track)


def test_classes_match_the_decision_engine():
    assert set(PROJECT_CLASSES) == set(PCU)
    mapped = {to_project_class(n) for n in UVH26_NAMES} - {None}
    assert mapped == set(PROJECT_CLASSES)
    assert to_project_class("person") is None


def test_zone_uses_fractions_of_the_frame():
    zone = Zone([(0, 0.5), (1, 0.5), (1, 1), (0, 1)])
    assert zone.contains((50, 80), 100, 100)
    assert not zone.contains((50, 20), 100, 100)
    assert zone.contains((960, 900), 1920, 1080)
    with pytest.raises(ValueError):
        Zone([(0, 0), (50, 50), (100, 0)])


def test_each_vehicle_is_counted_once():
    counter = ZoneCounter(Zone([(0, 0.5), (1, 0.5), (1, 1), (0, 1)]))
    assert counter.update([car(50, 20, 1)], 100, 100) == ({}, 0)
    assert counter.update([car(50, 80, 1), car(20, 80, 2)], 100, 100) == ({"car": 2}, 2)
    assert counter.update([car(50, 81, 1)], 100, 100) == ({"car": 1}, 0)
    assert counter.total["car"] == 2


def test_matching_is_one_to_one():
    box = (0, 0, 10, 10)
    assert iou(box, box) == 1.0
    twice = [Detection("car", 0.9, box), Detection("car", 0.8, box)]
    assert match(twice, [box]) == 1


def test_frames_are_skipped_when_unusable(tmp_path):
    good = np.full((200, 300, 3), 120, np.uint8)
    cv2.imwrite(str(tmp_path / "1.png"), good)
    (tmp_path / "2.png").write_bytes(b"not an image")
    cv2.imwrite(str(tmp_path / "3.png"), np.zeros((200, 300, 3), np.uint8))
    source = FrameSource(str(tmp_path), "J1", "Chomu Pulia")
    frames = list(source)
    assert [f.id for f in frames] == ["J1-ChomuPulia-000000"]
    assert source.skipped == 2
    assert not is_usable(None)


def test_duplicate_filter_and_night_enhancement():
    rng = np.random.default_rng(0)
    first = cv2.resize(rng.integers(0, 255, (8, 9, 3), np.uint8), (360, 320))
    second = cv2.resize(rng.integers(0, 255, (8, 9, 3), np.uint8), (360, 320))
    unique = DuplicateFilter()
    assert [unique.is_new(i) for i in (first, first, second)] == [True, False, True]
    dark = (first * 0.2).astype(np.uint8)
    assert preprocess(dark).std() > dark.std()
    assert preprocess(first) is first
