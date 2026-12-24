"""Vehicle classes shared by the detector, the counter and the decision engine.

Module owner: Nitin Kumar (Computer Vision, ML)

The detector is trained on UVH-26, which has 14 fine-grained classes. Signal
timing only needs to know how much road space a vehicle uses, so those classes
are merged into the seven project classes below.
"""

PROJECT_CLASSES = ("car", "two_wheeler", "auto", "lcv", "bus", "truck", "bicycle")

UVH26_NAMES = (
    "Hatchback", "Sedan", "SUV", "MUV", "Bus", "Truck", "Three-wheeler",
    "Two-wheeler", "LCV", "Mini-bus", "Tempo-traveller", "Bicycle", "Van", "Others",
)

# Keys are lower case because the published weights and label file differ in case.
_TO_PROJECT = {
    "hatchback": "car", "sedan": "car", "suv": "car", "muv": "car", "van": "car",
    "bus": "bus", "mini-bus": "bus", "tempo-traveller": "lcv", "lcv": "lcv",
    "truck": "truck", "three-wheeler": "auto", "two-wheeler": "two_wheeler",
    "bicycle": "bicycle",
    # COCO names, so an ordinary pretrained YOLO model also works.
    "car": "car", "motorcycle": "two_wheeler",
}


def to_project_class(model_name: str) -> str | None:
    """Return the project class, or None if the object is not a counted vehicle."""
    return _TO_PROJECT.get(model_name.strip().lower())
