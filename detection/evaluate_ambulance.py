"""Measure the ambulance detector: how many it finds and how often it is wrong.

Module owner: Vaibhav Malav (emergency vehicle model)

    python -m detection.evaluate_ambulance --weights ../assets/weights/ambulance_yolo11n.pt \
        --positives ../assets/ambulance/images/test --negatives ../assets/uvh26/images/val \
        --out docs/results/ambulance.json

Positives are Open Images test photos, each containing an ambulance. Negatives
are Bengaluru CCTV frames from the UVH-26 validation split, which were not used
for training. UVH-26 has no ambulance label, so every negative image that raises
an alarm is listed and should be looked at: it may show a real ambulance.
"""

import argparse
import json
from pathlib import Path

from detection.detector import AmbulanceDetector

THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


def best_scores(detector: AmbulanceDetector, folder: Path) -> dict[str, float]:
    import cv2
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".png"})
    return {p.name: max((d.confidence for d in detector.detect(cv2.imread(str(p)))), default=0.0)
            for p in files}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--positives", type=Path, required=True)
    parser.add_argument("--negatives", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    detector = AmbulanceDetector(args.weights, confidence=min(THRESHOLDS))
    positives = best_scores(detector, args.positives)
    negatives = best_scores(detector, args.negatives)
    report = {
        "weights": args.weights.name, "ambulance_images": len(positives),
        "cctv_images": len(negatives),
        "thresholds": [{
            "confidence": t,
            "ambulances_found_pct": round(100 * sum(s >= t for s in positives.values()) / len(positives), 1),
            "false_alarm_images": sum(s >= t for s in negatives.values()),
        } for t in THRESHOLDS],
        "highest_scoring_cctv_images": dict(
            sorted(negatives.items(), key=lambda item: -item[1])[:5]),
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
