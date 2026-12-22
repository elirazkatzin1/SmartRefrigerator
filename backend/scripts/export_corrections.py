"""Turn the detection corrections made in the app (SR-128) into labeled images for the next model version.

Run inside the backend container:
    docker compose run --rm --no-deps web python -m scripts.export_corrections

For every photo with a correction, the labels are the model's own detections, corrected:
- a box marked as another product gets that product's class;
- a box marked "not a product" is left out;
- a correction of a product on the whole event (made before boxes could be tapped) applies to all the boxes
  of that product on the event's photos;
- every other box is kept as the model detected it: the user looked at the photo and did not correct it.

Photos without a missing product are complete, and go to storage/dataset/images and labels, next to the
images imported from Roboflow (scripts.annotations import). Then run scripts.split_dataset to train on them.

Photos with a missing product still need its box drawn, so they go to storage/to_label/corrections with the
corrected labels already in, classes.txt, and missing.txt listing what to add on each photo. Upload the
folder to Roboflow, draw the missing boxes, export as YOLOv8 and import it with scripts.annotations import.

The image is saved as the detector saw it (lens corrected), so the boxes fit. Every run writes all the
photos again, so corrections changed or undone in the app are updated. The files are named corr_<event
folder>_cam<N>, so a photo exported before is replaced, not duplicated.
"""
import asyncio
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
from sqlalchemy import select

from database import AsyncSessionLocal
from models import CorrectionKind, DetectionCorrection, ImageAnalysis
from scripts.annotations import DATASET_DIR, TO_LABEL_DIR
from vision.calibration import undistort
from vision.errors import ImageRejectedError
from vision.preprocess import load_image
from vision.products import PRODUCTS, PRODUCTS_BY_NAME, yolo_class_names

IMAGES_DIR = Path(__file__).resolve().parent.parent / "storage" / "images"
CORRECTIONS_TO_LABEL_DIR = TO_LABEL_DIR / "corrections"
CLASS_IDS = {product.name: class_id for class_id, product in enumerate(PRODUCTS)}
# A correction belongs to a detection if their boxes overlap this much (intersection over union): the photo
# may have been analyzed again since (scripts.reanalyze_events), which can move a box by a few pixels
SAME_BOX_IOU = 0.5


@dataclass
class Corrected:
    """A photo's labels after its corrections."""
    labels: list[str]
    # Product names (None: not in the catalog) marked missing on the photo
    missing: list[str | None]


def iou(a: list[int], b: list[int]) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    intersection = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
    return intersection / union


def yolo_line(class_id: int, bbox: list[int], width: int, height: int) -> str:
    x1, y1, x2, y2 = bbox
    return (f"{class_id} {(x1 + x2) / 2 / width:.6f} {(y1 + y2) / 2 / height:.6f} "
            f"{(x2 - x1) / width:.6f} {(y2 - y1) / height:.6f}")


def correct_labels(detections: list[dict], photo_corrections: list[DetectionCorrection],
                   event_corrections: list[DetectionCorrection], width: int, height: int) -> Corrected:
    """The YOLO label lines of a photo of width x height pixels: its detections with the corrections applied.

    photo_corrections are the photo's own (boxes and missing products), event_corrections the ones of
    products on the whole event."""
    box_corrections = [c for c in photo_corrections if c.kind != CorrectionKind.MISSING.value and c.bbox]
    by_product = {c.detected_product: c for c in event_corrections}
    labels, used = [], set()
    for detection in detections:
        match = max(box_corrections, key=lambda c: iou(c.bbox, detection["bbox"]), default=None)
        if match is not None and iou(match.bbox, detection["bbox"]) >= SAME_BOX_IOU:
            used.add(match.id)
            correction = match
        else:
            correction = by_product.get(detection["class_name"])
        name = detection["class_name"] if correction is None else correction.correct_product
        if name in CLASS_IDS:  # None: not a product, left out
            labels.append(yolo_line(CLASS_IDS[name], detection["bbox"], width, height))
    # A corrected box the photo no longer has (analyzed again since) is still a labeled product
    for correction in box_corrections:
        if correction.id not in used and correction.correct_product in CLASS_IDS:
            labels.append(yolo_line(CLASS_IDS[correction.correct_product], correction.bbox, width, height))
    missing = [c.correct_product for c in photo_corrections if c.kind == CorrectionKind.MISSING.value]
    return Corrected(labels, missing)


def export_name(filename: str) -> str:
    """'0092_e9e9.../cam1.jpg' -> 'corr_0092_e9e9..._cam1'."""
    path = Path(filename)
    return f"corr_{path.parent.name}_{path.stem}"


def _remove_earlier_export(name: str) -> None:
    for directory in (DATASET_DIR, CORRECTIONS_TO_LABEL_DIR):
        (directory / "images" / f"{name}.jpg").unlink(missing_ok=True)
        (directory / "labels" / f"{name}.txt").unlink(missing_ok=True)


def _write(directory: Path, name: str, image, labels: list[str]) -> None:
    (directory / "images").mkdir(parents=True, exist_ok=True)
    (directory / "labels").mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(directory / "images" / f"{name}.jpg"), image, [cv2.IMWRITE_JPEG_QUALITY, 95])
    (directory / "labels" / f"{name}.txt").write_text("".join(f"{line}\n" for line in labels), encoding="utf-8")


async def export() -> None:
    async with AsyncSessionLocal() as db:
        all_corrections = (await db.execute(select(DetectionCorrection).order_by(DetectionCorrection.id))).scalars().all()
        by_photo, by_event = defaultdict(list), defaultdict(list)
        for correction in all_corrections:
            if correction.analysis_id is not None:
                by_photo[correction.analysis_id].append(correction)
            else:
                by_event[correction.event_id].append(correction)
        photos = (await db.execute(select(ImageAnalysis).where(
            (ImageAnalysis.id.in_(list(by_photo))) | (ImageAnalysis.event_id.in_(list(by_event)))))).scalars().all()

    complete, to_label, skipped = 0, [], []
    for photo in sorted(photos, key=lambda p: p.filename):
        name = export_name(photo.filename)
        _remove_earlier_export(name)
        try:
            image = undistort(load_image(IMAGES_DIR / photo.filename), photo.camera_id)
        except ImageRejectedError as error:
            skipped.append(f"{photo.filename}: {error}")
            continue
        height, width = image.shape[:2]
        corrected = correct_labels(photo.detections or [], by_photo.get(photo.id, []),
                                   by_event.get(photo.event_id, []), width, height)
        if corrected.missing:
            _write(CORRECTIONS_TO_LABEL_DIR, name, image, corrected.labels)
            products = ", ".join(PRODUCTS_BY_NAME[p].name if p else "a product not in the catalog"
                                 for p in corrected.missing)
            to_label.append(f"{name}.jpg: {products}")
        else:
            _write(DATASET_DIR, name, image, corrected.labels)
            complete += 1

    if to_label:
        CORRECTIONS_TO_LABEL_DIR.mkdir(parents=True, exist_ok=True)
        (CORRECTIONS_TO_LABEL_DIR / "classes.txt").write_text("\n".join(yolo_class_names()) + "\n", encoding="utf-8")
        (CORRECTIONS_TO_LABEL_DIR / "missing.txt").write_text("\n".join(to_label) + "\n", encoding="utf-8")
    else:
        (CORRECTIONS_TO_LABEL_DIR / "missing.txt").unlink(missing_ok=True)
    print(f"{complete} corrected photos written to storage/{DATASET_DIR.name}")
    print(f"{len(to_label)} photos with missing products written to storage/{TO_LABEL_DIR.name}/"
          f"{CORRECTIONS_TO_LABEL_DIR.name}: draw their boxes in Roboflow (see missing.txt)")
    for line in skipped:
        print(f"skipped {line}")


if __name__ == "__main__":
    asyncio.run(export())
