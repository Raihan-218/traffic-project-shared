"""Measure vehicle detection on labelled UVH-26 images.

Module owner: Nitin Kumar (independent test evaluation)

    python -m detection.evaluate --data ../assets/uvh26 --split val \
        --weights ../assets/weights/uvh26_yolo11s.pt --out docs/results/detection.json

Labels and predictions are merged into the project classes first. A prediction
is correct if the class matches and the boxes overlap with IoU of at least 0.5.
Count error compares vehicles per image, which is what signal timing depends on.
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import cv2

from detection.classes import PROJECT_CLASSES, UVH26_NAMES, to_project_class
from detection.detector import VehicleDetector
from detection.evaluate_boxes import match
from detection.frames import preprocess


def read_labels(path: Path, width: int, height: int) -> dict[str, list]:
    boxes = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        label, x, y, w, h = line.split()
        kind = to_project_class(UVH26_NAMES[int(label)])
        if kind:
            x, y, w, h = float(x) * width, float(y) * height, float(w) * width, float(h) * height
            boxes[kind].append((x - w / 2, y - h / 2, x + w / 2, y + h / 2))
    return boxes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--split", default="val")
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    detector = VehicleDetector(args.weights, args.confidence)
    totals = {k: [0, 0, 0] for k in PROJECT_CLASSES}     # hits, predicted, actual
    count_error = actual_total = predicted_total = 0
    times = []
    images = sorted((args.data / "images" / args.split).glob("*.png"))
    for path in images:
        image = cv2.imread(str(path))
        height, width = image.shape[:2]
        actual = read_labels(args.data / "labels" / args.split / f"{path.stem}.txt", width, height)
        begin = time.perf_counter()
        found = detector.detect(preprocess(image))
        times.append(time.perf_counter() - begin)
        for kind in PROJECT_CLASSES:
            predicted = [d for d in found if d.kind == kind]
            totals[kind][0] += match(predicted, actual[kind])
            totals[kind][1] += len(predicted)
            totals[kind][2] += len(actual[kind])
        real = sum(len(b) for b in actual.values())
        count_error += abs(len(found) - real)
        actual_total += real
        predicted_total += len(found)

    def scores(hits, predicted, actual):
        precision = hits / predicted if predicted else 0.0
        recall = hits / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if hits else 0.0
        return {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
                "labelled": actual}

    report = {
        "weights": args.weights.name, "images": len(images), "confidence": args.confidence,
        "device": detector.device,
        "overall": scores(*(sum(t[i] for t in totals.values()) for i in range(3))),
        "count_error_pct": round(100 * count_error / actual_total, 1),
        "count_bias_pct": round(100 * (predicted_total / actual_total - 1), 1),
        "median_ms_per_image": round(1000 * sorted(times)[len(times) // 2], 1),
        "classes": {k: scores(*t) for k, t in totals.items()},
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
