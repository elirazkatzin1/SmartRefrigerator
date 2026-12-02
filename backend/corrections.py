"""Corrections of what the cameras detected, made by the user on a door event's screen in the app (SR-128).

They are kept to train the next model version (exported as labeled images), and do not change the
inventory: the next door event would detect the same mistake again until the model is retrained.
The inventory is fixed by editing it in the Fridge screen.
"""
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from log import log
from models import CorrectionKind, DetectionCorrection, EventAnalysis
from vision.products import PRODUCTS_BY_NAME

logger = logging.getLogger(__name__)


class InvalidCorrection(ValueError):
    """The correction does not fit the event, e.g. a product the cameras did not detect in it."""


async def list_for_event(db: AsyncSession, event_id: str) -> list[DetectionCorrection]:
    result = await db.execute(select(DetectionCorrection).where(DetectionCorrection.event_id == event_id)
                              .order_by(DetectionCorrection.id))
    return list(result.scalars().all())


async def correct(db: AsyncSession, event: EventAnalysis, detected_product: str,
                  correct_product: str | None) -> DetectionCorrection:
    """Record that detected_product in this event is really correct_product (None: not a product at all).
    Replaces an earlier correction of the same product. Commits."""
    if detected_product not in {item["product_name"] for item in event.snapshot}:
        raise InvalidCorrection(f"{detected_product} was not detected in this event")
    if correct_product is not None:
        if correct_product not in PRODUCTS_BY_NAME:
            raise InvalidCorrection(f"{correct_product} is not a known product")
        if correct_product == detected_product:
            raise InvalidCorrection("The correct product is the one that was detected")
    kind = CorrectionKind.NOT_A_PRODUCT if correct_product is None else CorrectionKind.WRONG

    row = (await db.execute(select(DetectionCorrection).where(
        DetectionCorrection.event_id == event.event_id,
        DetectionCorrection.detected_product == detected_product))).scalar_one_or_none()
    if row is None:
        row = DetectionCorrection(event_id=event.event_id, detected_product=detected_product)
        db.add(row)
    row.kind = kind.value
    row.correct_product = correct_product
    await db.commit()
    await db.refresh(row)
    log(logger, "detection corrected", event_id=event.event_id, detected=detected_product,
        correct=correct_product or kind.value)
    return row
