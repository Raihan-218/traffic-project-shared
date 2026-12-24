"""Build a one-class ambulance dataset from Open Images.

Module owner: Vaibhav Malav (Team Lead, emergency vehicle model)

Boxes are CC BY 4.0 and images are listed by Open Images as CC BY 2.0. CCTV
frames without ambulances can be added as negatives, which teaches the model not
to raise false alarms on ordinary Indian traffic.

The three CSV files hold the Open Images box annotations filtered to class
/m/012n7d (Ambulance), named train.csv, validation.csv and test.csv.

    python -m detection.download_ambulance --out ../assets/ambulance \
        --negatives ../assets/uvh26/images/train
"""

import argparse
import csv
import shutil
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2

from detection.download_uvh26 import fetch

BUCKET = "https://open-images-dataset.s3.amazonaws.com"


def read_boxes(path: Path) -> dict[str, list[str]]:
    boxes = defaultdict(list)
    with path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["IsGroupOf"] == "1" or row["IsDepiction"] == "1":
                continue
            x1, x2, y1, y2 = (float(row[k]) for k in ("XMin", "XMax", "YMin", "YMax"))
            boxes[row["ImageID"]].append(
                f"0 {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}")
    return boxes


def shrink(path: Path, longest: int) -> None:
    """Reduce large photos once, so training does not decode them every epoch."""
    image = cv2.imread(str(path))
    if image is None or max(image.shape[:2]) <= longest:
        return
    scale = longest / max(image.shape[:2])
    cv2.imwrite(str(path), cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--negatives", type=Path)
    parser.add_argument("--longest-side", type=int, default=800)
    args = parser.parse_args()

    for source, split in (("train", "train"), ("validation", "val"), ("test", "test")):
        images, labels = args.out / "images" / split, args.out / "labels" / split
        images.mkdir(parents=True, exist_ok=True)
        labels.mkdir(parents=True, exist_ok=True)
        boxes = read_boxes(args.out / f"{source}.csv")

        def save(image_id: str) -> bool:
            if not fetch(f"{BUCKET}/{source}/{image_id}.jpg", images / f"{image_id}.jpg"):
                return False
            (labels / f"{image_id}.txt").write_text("\n".join(boxes[image_id]), encoding="utf-8")
            return True

        with ThreadPoolExecutor(12) as pool:
            print(split, sum(pool.map(save, sorted(boxes))), "images with ambulances")

    if args.negatives:
        # Every fifth negative goes to validation so false alarms are measured too.
        for index, image in enumerate(sorted(args.negatives.glob("*.png"))):
            split = "val" if index % 5 == 0 else "train"
            shutil.copy2(image, args.out / "images" / split / f"neg_{image.name}")
            (args.out / "labels" / split / f"neg_{image.stem}.txt").write_text("", encoding="utf-8")

    # Labels are fractions of the image, so they stay correct.
    pictures = [p for p in (args.out / "images").rglob("*") if p.suffix in {".jpg", ".png"}]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda p: shrink(p, args.longest_side), pictures))

    (args.out / "data.yaml").write_text(
        f"path: {args.out.resolve().as_posix()}\ntrain: images/train\nval: images/val\n"
        "test: images/test\nnames:\n  0: ambulance\n", encoding="utf-8")


if __name__ == "__main__":
    main()
