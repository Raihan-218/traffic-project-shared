"""Box overlap and matching used by the evaluation.

Module owner: Nitin Kumar (independent test evaluation)
"""


def iou(a, b) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    overlap = width * height
    areas = sum((box[2] - box[0]) * (box[3] - box[1]) for box in (a, b))
    return overlap / (areas - overlap)


def match(predicted, actual) -> int:
    """Greedy one-to-one matching, most confident prediction first."""
    free, hits = list(actual), 0
    for item in sorted(predicted, key=lambda d: -d.confidence):
        best = max(free, key=lambda box: iou(item.box, box), default=None)
        if best is not None and iou(item.box, best) >= 0.5:
            free.remove(best)
            hits += 1
    return hits
