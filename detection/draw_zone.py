"""Click the corners of a counting zone and save them.

Module owner: Nitin Kumar (region of interest)

    python -m detection.draw_zone --source video.mp4 --out zones/J1-Delhi.json

Left click adds a corner, right click removes the last one, s saves, q quits.
Draw around the road before the stop line, on the arriving side only.
"""

import argparse
import json
from pathlib import Path

import cv2

from detection.frames import FrameSource


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    frame = next(iter(FrameSource(args.source, "zone", "zone")), None)
    if frame is None:
        raise SystemExit("No usable frame in this source.")
    height, width = frame.image.shape[:2]
    corners: list[tuple[int, int]] = []

    def click(event, x, y, _flags, _data):
        if event == cv2.EVENT_LBUTTONDOWN:
            corners.append((x, y))
        elif event == cv2.EVENT_RBUTTONDOWN and corners:
            corners.pop()

    cv2.namedWindow("zone")
    cv2.setMouseCallback("zone", click)
    while True:
        picture = frame.image.copy()
        for start, end in zip(corners, corners[1:] + corners[:1]):
            cv2.line(picture, start, end, (255, 200, 0), 2)
        cv2.imshow("zone", picture)
        key = cv2.waitKey(30) & 0xFF
        if key == ord("q"):
            return
        if key == ord("s") and len(corners) >= 3:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            relative = [[round(x / width, 4), round(y / height, 4)] for x, y in corners]
            args.out.write_text(json.dumps({"corners": relative}), encoding="utf-8")
            print("Saved", args.out)
            return


if __name__ == "__main__":
    main()
