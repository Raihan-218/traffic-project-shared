"""YOLO vehicle detector and ambulance detector.

Module owner: Nitin Kumar (Computer Vision, ML)

Tracking uses ByteTrack. In Irrahman et al. (2026), Fig. 7, ByteTrack scored
higher than BoostTrack on the same intersection videos (HOTA 61.3 vs 56.8), and
it is already part of Ultralytics.
"""

from collections import deque
from pathlib import Path

import numpy as np
import torch
from ultralytics import YOLO

from detection.classes import to_project_class
from detection.zone import Detection


class VehicleDetector:
    def __init__(self, weights: Path, confidence: float = 0.25, image_size: int = 640,
                 device: str | None = None) -> None:
        self.model = YOLO(str(weights))
        self.confidence, self.image_size = confidence, image_size
        self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")

    def detect(self, image: np.ndarray, track: bool = False) -> list[Detection]:
        options = dict(conf=self.confidence, imgsz=self.image_size, device=self.device, verbose=False)
        if track:
            result = self.model.track(image, persist=True, tracker="bytetrack.yaml", **options)[0]
        else:
            result = self.model.predict(image, **options)[0]
        found = []
        boxes = result.boxes
        ids = boxes.id.int().tolist() if boxes.id is not None else [None] * len(boxes)
        for box, score, label, track_id in zip(
                boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.int().tolist(), ids):
            kind = to_project_class(result.names[label])
            if kind is not None:
                found.append(Detection(kind, score, tuple(box), track_id))
        return found


class AmbulanceDetector:
    """One-class detector with a vote over recent frames against false alarms."""

    def __init__(self, weights: Path, confidence: float = 0.6, needed: int = 3, window: int = 5,
                 device: str | None = None) -> None:
        self.model = YOLO(str(weights))
        self.confidence = confidence
        self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
        self.needed = needed
        self.votes: deque[bool] = deque(maxlen=window)

    def detect(self, image: np.ndarray) -> list[Detection]:
        result = self.model.predict(image, conf=self.confidence, device=self.device, verbose=False)[0]
        return [Detection("ambulance", score, tuple(box))
                for box, score in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist())]

    def confirmed(self, seen_now: bool) -> bool:
        self.votes.append(seen_now)
        return sum(self.votes) >= self.needed
