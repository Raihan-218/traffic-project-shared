"""Frame reading, duplicate removal and preprocessing.

Module owner: Nitesh Sharma (preprocessing pipeline), Sheikh Raihan (duplicate removal)

A source is a video file, a camera number, an RTSP address or a folder of
images. Unreadable frames are skipped and logged, as FR-001 and FR-002 require.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("frames")
IMAGE_TYPES = {".jpg", ".jpeg", ".png"}
MIN_SIDE = 160
DARK_BELOW = 70        # mean brightness (0-255) treated as night
BLACK_BELOW = 5        # lens covered or camera failed


@dataclass
class Frame:
    id: str
    junction: str
    approach: str
    captured_at: datetime
    seconds: float         # position in the video
    image: np.ndarray


class FrameSource:
    def __init__(self, source: str, junction: str, approach: str, every_s: float = 0.2) -> None:
        self.source, self.junction, self.approach = source, junction, approach
        self.every_s = every_s
        self.skipped = 0
        self.is_folder = Path(source).is_dir()

    def _raw(self) -> Iterator[tuple[float, np.ndarray | None]]:
        if self.is_folder:
            files = sorted(p for p in Path(self.source).iterdir() if p.suffix.lower() in IMAGE_TYPES)
            for index, path in enumerate(files):
                yield index * self.every_s, cv2.imread(str(path))
            return
        video = cv2.VideoCapture(int(self.source) if self.source.isdigit() else self.source)
        if not video.isOpened():
            raise OSError(f"cannot open video source {self.source!r}")
        try:
            fps = video.get(cv2.CAP_PROP_FPS) or 25.0
            step = max(1, round(fps * self.every_s))
            number = 0
            while video.grab():
                if number % step == 0:
                    ok, image = video.retrieve()
                    yield number / fps, image if ok else None
                number += 1
        finally:
            video.release()

    def __iter__(self) -> Iterator[Frame]:
        for number, (seconds, image) in enumerate(self._raw()):
            if not is_usable(image):
                self.skipped += 1
                log.warning("skipped unusable frame %d from %s", number, self.source)
                continue
            yield Frame(f"{self.junction}-{self.approach}-{number:06d}".replace(" ", ""),
                        self.junction, self.approach, datetime.now(timezone.utc), seconds, image)


def is_usable(image: np.ndarray | None) -> bool:
    return (image is not None and image.ndim == 3 and min(image.shape[:2]) >= MIN_SIDE
            and float(image.mean()) >= BLACK_BELOW)


def difference_hash(image: np.ndarray) -> int:
    small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int("".join("1" if bit else "0" for bit in bits), 2)


class DuplicateFilter:
    """Drops near-identical frames when building a training set.

    Not used for live counting: at a red light the scene really is still.
    """

    def __init__(self, max_distance: int = 2) -> None:
        self.max_distance = max_distance
        self.last: int | None = None

    def is_new(self, image: np.ndarray) -> bool:
        current = difference_hash(image)
        new = self.last is None or (current ^ self.last).bit_count() > self.max_distance
        if new:
            self.last = current
        return new


def preprocess(image: np.ndarray, night_enhance: bool = True) -> np.ndarray:
    """Raise local contrast in dark frames.

    Resizing with padding and scaling to 0..1 are done by the YOLO loader, so
    the picture is not distorted or resized twice.
    """
    if not night_enhance or image.mean() >= DARK_BELOW:
        return image
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
