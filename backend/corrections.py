"""Corrections of what the cameras detected, made by the user on a door event's screen in the app (SR-128).

They are kept to train the next model version (scripts/export_corrections.py turns them into labeled images),
and do not change the inventory: the next door event would detect the same mistake again until the model is
retrained. The inventory is fixed by editing it in the Fridge screen.

Three kinds of correction:
- one box on a photo is another product, or not a product at all (correct_box);
- a product the model did not detect on a photo (mark_missing); its box is drawn later in Roboflow;
- a product on the whole event (correct): made before boxes could be tapped, still accepted.
"""
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from log import log
from models import CorrectionKind, DetectionCorrection, EventAnalysis, ImageAnalysis
from vision.products import PRODUCTS_BY_NAME

logger = logging.getLogger(__name__)


class InvalidCorrection(ValueError):
    """The correction does not fit the event, e.g. a product the cameras did not detect in it."""


async def list_for_event(db: AsyncSession, event_id: str) -> list[DetectionCorrection]:
    result = await db.execute(select(DetectionCorrection).where(DetectionCorrection.event_id == event_id)
                              .order_by(DetectionCorrection.id))
    return list(result.scalars().all())


def _check_correct_product(correct_product: str | None, detected_product: str | None) -> None:
    if correct_product is None:
        return
    if correct_product not in PRODUCTS_BY_NAME:
        raise InvalidCorrection(f"{correct_product} is not a known product")
    if correct_product == detected_product:
        raise InvalidCorrection("The correct product is the one that was detected")


def _check_photo(event: EventAnalysis, analysis: ImageAnalysis | None) -> ImageAnalysis:
    if analysis is None or analysis.event_id != event.event_id:
        raise InvalidCorrection("The photo is not one of this event's photos")
    return analysis


async def _save(db: AsyncSession, row: DetectionCorrection, kind: CorrectionKind,
                correct_product: str | None) -> DetectionCorrection:
    row.kind = kind.value
    row.correct_product = correct_product
    await db.commit()
    await db.refresh(row)
    log(logger, "detection corrected", event_id=row.event_id, analysis_id=row.analysis_id,
        detected=row.detected_product, correct=correct_product or kind.value)
    return row


async def correct(db: AsyncSession, event: EventAnalysis, detected_product: str,
                  correct_product: str | None) -> DetectionCorrection:
    """Record that detected_product in this event is really correct_product (None: not a product at all),
    for all its boxes. Replaces an earlier correction of the same product. Commits."""
    if detected_product not in {item["product_name"] for item in event.snapshot}:
        raise InvalidCorrection(f"{detected_product} was not detected in this event")
    _check_correct_product(correct_product, detected_product)

    row = (await db.execute(select(DetectionCorrection).where(
        DetectionCorrection.event_id == event.event_id,
        DetectionCorrection.analysis_id.is_(None),
        DetectionCorrection.detected_product == detected_product))).scalar_one_or_none()
    if row is None:
        row = DetectionCorrection(event_id=event.event_id, detected_product=detected_product)
        db.add(row)
    kind = CorrectionKind.NOT_A_PRODUCT if correct_product is None else CorrectionKind.WRONG
    return await _save(db, row, kind, correct_product)


async def correct_box(db: AsyncSession, event: EventAnalysis, analysis: ImageAnalysis | None, bbox: list[int],
                      correct_product: str | None) -> DetectionCorrection:
    """Record that the detection with this box on this photo is really correct_product (None: not a product).
    Replaces an earlier correction of the same box. Commits."""
    analysis = _check_photo(event, analysis)
    detection = next((d for d in analysis.detections or [] if list(d["bbox"]) == list(bbox)), None)
    if detection is None:
        raise InvalidCorrection("No detection with this box on the photo")
    _check_correct_product(correct_product, detection["class_name"])

    rows = (await db.execute(select(DetectionCorrection).where(
        DetectionCorrection.analysis_id == analysis.id,
        DetectionCorrection.kind != CorrectionKind.MISSING.value))).scalars().all()
    row = next((r for r in rows if r.bbox == list(bbox)), None)
    if row is None:
        row = DetectionCorrection(event_id=event.event_id, analysis_id=analysis.id, bbox=list(bbox),
                                  detected_product=detection["class_name"])
        db.add(row)
    kind = CorrectionKind.NOT_A_PRODUCT if correct_product is None else CorrectionKind.WRONG
    return await _save(db, row, kind, correct_product)


async def mark_missing(db: AsyncSession, event: EventAnalysis, analysis: ImageAnalysis | None,
                       product: str | None) -> DetectionCorrection:
    """Record that the model missed product on this photo (None: something not in the catalog). Marking the
    same product on the same photo again returns the earlier mark. Commits."""
    analysis = _check_photo(event, analysis)
    _check_correct_product(product, None)

    row = (await db.execute(select(DetectionCorrection).where(
        DetectionCorrection.analysis_id == analysis.id,
        DetectionCorrection.kind == CorrectionKind.MISSING.value,
        DetectionCorrection.correct_product.is_(None) if product is None
        else DetectionCorrection.correct_product == product))).scalars().first()
    if row is not None:
        return row
    row = DetectionCorrection(event_id=event.event_id, analysis_id=analysis.id)
    db.add(row)
    return await _save(db, row, CorrectionKind.MISSING, product)
