"""Train or fine-tune a YOLO model.

Module owner: Vaibhav Malav (emergency model), Nitesh Sharma (fine-tuning)

Ambulance detector:
    python -m detection.train --data ../assets/ambulance/data.yaml --base yolo11n.pt \
        --name ambulance --epochs 40

The default batch size suits a GPU with 4 GB of memory.
"""

import argparse
from pathlib import Path

import torch
from ultralytics import YOLO


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--base", default="yolo11n.pt")
    parser.add_argument("--name", required=True)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--workers", type=int, default=2, help="more is faster but needs RAM")
    parser.add_argument("--project", type=Path, default=Path("runs").resolve())
    args = parser.parse_args()

    model = YOLO(args.base)
    model.train(data=str(args.data), epochs=args.epochs, batch=args.batch, imgsz=args.image_size,
                project=str(args.project), name=args.name, seed=18, patience=10, workers=args.workers,
                device=0 if torch.cuda.is_available() else "cpu")
    print("Best weights:", model.trainer.best)


if __name__ == "__main__":
    main()
