"""Download a reproducible sample of UVH-26 images and write YOLO labels.

Module owner: Nitin Kumar (Computer Vision, ML)

UVH-26 (AIM @ IISc, CC BY 4.0) contains CCTV frames from Bengaluru. The full set
is large, so this script takes a seeded random sample.

    python -m detection.download_uvh26 --split val --count 300 --out ../assets/uvh26
"""

import argparse
import json
import random
import re
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://huggingface.co/datasets/iisc-aim/UVH-26/resolve/main"
API = "https://huggingface.co/api/datasets/iisc-aim/UVH-26/tree/main"


def fetch(url: str, target: Path) -> bool:
    """Download once; a partial download never replaces a finished file."""
    if target.exists():
        return True
    partial = target.with_suffix(target.suffix + ".part")
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                partial.write_bytes(response.read())
            partial.replace(target)
            return True
        except OSError:
            continue
    return False


def list_images(folder: str) -> dict[str, str]:
    """Map file name to repository path, following the paginated listing."""
    found: dict[str, str] = {}
    pending = [f"{API}/{folder}/data?recursive=true"]
    while pending:
        with urllib.request.urlopen(pending.pop(), timeout=60) as response:
            for item in json.load(response):
                if item["type"] == "file":
                    found[Path(item["path"]).name] = item["path"]
            following = re.search(r'<([^>]+)>;\s*rel="next"', response.headers.get("Link", ""))
        if following:
            pending.append(following.group(1))
    return found


def yolo_line(box: list[float], class_id: int, width: int, height: int) -> str:
    x, y, w, h = box
    return (f"{class_id} {(x + w / 2) / width:.6f} {(y + h / 2) / height:.6f} "
            f"{w / width:.6f} {h / height:.6f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("train", "val"), default="val")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=18)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    folder = f"UVH-26-{args.split.capitalize()}"
    images_dir = args.out / "images" / args.split
    labels_dir = args.out / "labels" / args.split
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    annotation_file = args.out / f"{args.split}.json"
    if not fetch(f"{BASE}/{folder}/UVH-26-MV-{args.split.capitalize()}.json", annotation_file):
        raise SystemExit("Could not download the annotation file.")
    coco = json.loads(annotation_file.read_text(encoding="utf-8"))
    boxes = defaultdict(list)
    for item in coco["annotations"]:
        boxes[item["image_id"]].append(item)

    paths = list_images(folder)
    available = sorted((i for i in coco["images"] if i["file_name"] in paths), key=lambda i: i["id"])
    chosen = random.Random(args.seed).sample(available, min(args.count, len(available)))

    def save(image: dict) -> bool:
        name = image["file_name"]
        if not fetch(f"{BASE}/{paths[name]}", images_dir / name):
            return False
        lines = [yolo_line(b["bbox"], b["category_id"] - 1, image["width"], image["height"])
                 for b in boxes[image["id"]]]
        (labels_dir / f"{Path(name).stem}.txt").write_text("\n".join(lines), encoding="utf-8")
        return True

    with ThreadPoolExecutor(8) as pool:
        done = sum(pool.map(save, chosen))
    print(f"Saved {done} of {len(chosen)} images to {images_dir}")


if __name__ == "__main__":
    main()
