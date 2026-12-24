"""Watch one approach and send its counts to the server.

Module owner: Nitin Kumar (Computer Vision, ML)

    export DEVICE_KEY=...
    python -m detection.camera --source video.mp4 --junction J1 --approach Delhi \
        --weights ../assets/weights/uvh26_yolo11s.pt --show

Run one process per approach. Without --server nothing is sent, which is useful
for checking a zone. The controller only trusts a junction when every approach
has reported in the last 10 seconds.
"""

import argparse
import json
import logging
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2

from detection.detector import AmbulanceDetector, VehicleDetector
from detection.frames import FrameSource, preprocess
from detection.zone import Zone, ZoneCounter

log = logging.getLogger("camera")


class Reporter:
    """Sends counts once a second. Passed vehicles are kept until delivered."""

    def __init__(self, server: str, key: str, junction: str, approach: str) -> None:
        self.url = f"{server.rstrip('/')}/api/counts"
        self.key, self.junction, self.approach = key, junction, approach
        self.unsent = 0
        self.last = 0.0

    def report(self, counts: dict[str, int], new: int, emergency: bool) -> None:
        self.unsent += new
        if time.monotonic() - self.last < 1.0:
            return
        self.last = time.monotonic()
        passed = min(self.unsent, 500)
        body = {"junction": self.junction, "approach": self.approach, "counts": counts,
                "passed": passed, "emergency": emergency}
        request = urllib.request.Request(self.url, json.dumps(body).encode(), {
            "Content-Type": "application/json", "X-Device-Key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=2):
                self.unsent -= passed
        except urllib.error.HTTPError as error:
            raise SystemExit(f"Server refused the counts: {error.code} {error.read().decode()}")
        except OSError as error:
            log.warning("server not reachable, will retry (%s)", error)


def draw(image, zone: Zone, detections, present: int, total: int):
    height, width = image.shape[:2]
    corners = [(int(x * width), int(y * height)) for x, y in zone.corners]
    for start, end in zip(corners, corners[1:] + corners[:1]):
        cv2.line(image, start, end, (255, 200, 0), 2)
    for item in detections:
        x1, y1, x2, y2 = map(int, item.box)
        colour = (0, 0, 255) if item.kind == "ambulance" else (0, 200, 0)
        label = item.kind if item.track_id is None else f"{item.kind} {item.track_id}"
        cv2.rectangle(image, (x1, y1), (x2, y2), colour, 2)
        cv2.putText(image, label, (x1, max(14, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
    cv2.putText(image, f"In zone: {present}  Counted: {total}", (16, 34),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="video, camera number, RTSP or image folder")
    parser.add_argument("--junction", required=True)
    parser.add_argument("--approach", required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--ambulance-weights", type=Path)
    parser.add_argument("--zone", type=Path, help='JSON file: {"corners": [[0.1,0.2], ...]}')
    parser.add_argument("--server")
    parser.add_argument("--every", type=float, default=0.2, help="seconds between analysed frames")
    parser.add_argument("--loop", action="store_true", help="restart a file when it ends")
    parser.add_argument("--fast", action="store_true", help="do not wait for real time")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--save", type=Path, help="write annotated frames as a video")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    reporter = None
    if args.server:
        key = os.environ.get("DEVICE_KEY")
        if not key:
            raise SystemExit("Set DEVICE_KEY to the same value as on the server.")
        reporter = Reporter(args.server, key, args.junction, args.approach)
    detector = VehicleDetector(args.weights)
    ambulance = AmbulanceDetector(args.ambulance_weights) if args.ambulance_weights else None
    counter = ZoneCounter(Zone.load(args.zone))
    source = FrameSource(args.source, args.junction, args.approach, args.every)
    writer, frames, spent = None, 0, 0.0

    try:
        while True:
            started, in_this_pass = time.monotonic(), 0
            for frame in source:
                in_this_pass += 1
                height, width = frame.image.shape[:2]
                begin = time.perf_counter()
                image = preprocess(frame.image)
                # Separate photos have no motion to track.
                detections = detector.detect(image, track=not source.is_folder)
                present, new = counter.update(detections, width, height)
                emergency = False
                if ambulance:
                    seen = [d for d in ambulance.detect(image)
                            if counter.zone.contains(d.centre, width, height)]
                    emergency = ambulance.confirmed(bool(seen))
                    detections += seen
                spent += time.perf_counter() - begin
                frames += 1
                if reporter:
                    reporter.report(present, new, emergency)
                if args.show or args.save:
                    picture = draw(frame.image, counter.zone, detections,
                                   sum(present.values()), sum(counter.total.values()))
                    if args.save:
                        if writer is None:
                            writer = cv2.VideoWriter(str(args.save), cv2.VideoWriter_fourcc(*"mp4v"),
                                                     1 / args.every, (width, height))
                        writer.write(picture)
                    if args.show:
                        cv2.imshow(f"{args.junction} {args.approach}", picture)
                        if cv2.waitKey(1) & 0xFF == ord("q"):
                            return
                if not args.fast:
                    time.sleep(max(0.0, started + frame.seconds - time.monotonic()))
            if not args.loop or in_this_pass == 0:
                return
    except KeyboardInterrupt:
        pass
    finally:
        if writer:
            writer.release()
        if args.show:
            cv2.destroyAllWindows()
        if frames:
            log.info("%d frames, %d skipped, %.1f ms per frame, counted %s", frames, source.skipped,
                     1000 * spent / frames, dict(counter.total) or "n/a (photos)")


if __name__ == "__main__":
    main()
