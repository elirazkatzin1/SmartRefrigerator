"""Runs after an image upload: analyze the image, and once a door event is complete, update the inventory.

    upload_image -> analyze_upload (background) -> ImageAnalysis row -> EventCollector
                 -> sync_event (when all cameras are in, or after the timeout) -> Inventory
                 -> remerge_event (a photo of the latest event that arrived after it was merged)
"""
import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import select, update

import shopping
from alerts import alert_hub
from database import AsyncSessionLocal
from log import log
from inventory.diff import ChangeType, ProductChange, current_quantities, diff_inventory
from inventory.event_collector import EventCollector, ReadyEvent
from inventory.merge import analyzed_detections, merge_detections
from inventory.update import apply_quantities, apply_removals
from models import AnalysisStatus, EventAnalysis, ImageAnalysis
from vision.errors import ImageRejectedError
from vision.pipeline import analyze_image

logger = logging.getLogger(__name__)

# The image analysis (YOLO inference) is CPU-bound, so it runs off the event loop to keep the server
# answering other requests. It runs in one dedicated thread, one image at a time: an Ultralytics model
# is not safe to use from several threads at once, and the cameras of a door event upload together.
# Images wait in this executor's queue; at ~0.2 s each, a 5-camera event takes about a second
_analysis_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")


def _recorded_change(change: ProductChange, removed: set[str], held: set[str] = frozenset()) -> dict:
    # A product the cameras didn't see is only removed after the tolerance, so the record tells
    # "removed" (taken out of the inventory now) apart from "missing" (kept for now). A lower count held
    # because a camera that saw the product is missing is "missing" too: nothing was taken out
    kind = change.change.value
    if change.change == ChangeType.REMOVED and change.product_name not in removed:
        kind = "missing"
    elif change.product_name in held:
        kind = "missing"
    return {"product_name": change.product_name, "change": kind,
            "old_quantity": change.old_quantity, "new_quantity": change.new_quantity}


def _describe(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"


async def sync_event(event: ReadyEvent) -> None:
    """Merge the analyzed images of a door event, apply the changes to the inventory and record them.

    If any step fails, nothing of the inventory update is committed (the session rolls back), so the
    existing inventory doesn't change, and the event is recorded with the error instead.
    """
    changes = []
    camera_ids = set(event.camera_ids)
    try:
        removed, changes, camera_ids = await _update_inventory(event)
    except Exception as error:
        logger.exception("inventory update failed, inventory left unchanged",
                         extra={"fields": {"event_id": event.event_id, "error": _describe(error)}})
        try:
            async with AsyncSessionLocal() as db:
                db.add(EventAnalysis(event_id=event.event_id, camera_ids=sorted(event.camera_ids),
                                     timed_out=event.timed_out, snapshot=[], changes=[], error=_describe(error)))
                await db.commit()
        except Exception:
            # E.g. the database itself is down: the log above is all that can be done
            logger.exception("could not record the failed event", extra={"fields": {"event_id": event.event_id}})
    else:
        # Products that ran out may go on the shopping list (SR-94). Separate from the inventory update,
        # so a problem here never undoes it
        if removed:
            try:
                async with AsyncSessionLocal() as db:
                    await shopping.add_ran_out_products(db, removed)
            except Exception:
                logger.exception("could not update the shopping list", extra={"fields": {"event_id": event.event_id}})

    # Even when the inventory update failed, the event tells which cameras sent a photo
    try:
        await alert_hub.event_merged(camera_ids, changes, event.event_id)
    except Exception:
        logger.exception("could not update the alerts", extra={"fields": {"event_id": event.event_id}})


async def _update_inventory(event: ReadyEvent) -> tuple[set[str], list[dict], set[int]]:
    """Returns the names of the products removed from the inventory in this event, the changes recorded,
    and the cameras of the event."""
    async with AsyncSessionLocal() as db:
        detections_by_camera = await analyzed_detections(db, event.event_id)
        snapshot = merge_detections(detections_by_camera)
        changes = diff_inventory(snapshot, await current_quantities(db))
        event_time = datetime.utcnow()
        # Only the cameras whose image was analyzed can tell that a product is gone or that there are fewer
        cameras = set(detections_by_camera)
        # Also the photos analyzed before a server restart, which the collector no longer knew about: they were
        # merged, and a late merge must know that their misses were counted (remerge_event)
        camera_ids = set(event.camera_ids) | cameras
        held = await apply_quantities(db, snapshot, changes, event_time, cameras_analyzed=cameras)
        removed = await apply_removals(db, changes, event_time, cameras_analyzed=cameras)
        recorded = [_recorded_change(change, removed, held) for change in changes
                    if change.change != ChangeType.UNCHANGED]
        db.add(EventAnalysis(
            event_id=event.event_id,
            camera_ids=sorted(camera_ids),
            timed_out=event.timed_out,
            snapshot=[{**asdict(item), "camera_ids": sorted(item.camera_ids)} for item in snapshot.values()],
            changes=recorded,
            created_at=event_time,
        ))
        await db.commit()

    # One field per kind of change, listing its products, e.g. added=carrot,milk quantity_changed=lemon:2->1
    by_kind = {}
    for change in recorded:
        entry = change["product_name"]
        if change["change"] == "quantity_changed":
            entry += f":{change['old_quantity']}->{change['new_quantity']}"
        by_kind.setdefault(change["change"], []).append(entry)
    log(logger, "inventory updated", event_id=event.event_id, cameras=sorted(camera_ids),
        timed_out=event.timed_out, products=len(snapshot), **by_kind)
    return removed, recorded, camera_ids


def combine_changes(first: list[dict], later: list[dict]) -> list[dict]:
    """The changes of one event merged twice (EventAnalysis.changes), as one list: from each product's
    quantity before the first merge to its quantity after the later one."""
    later_products = {change["product_name"] for change in later}
    # A lower count held for the late camera ("missing") that the late photo didn't confirm: nothing changed
    by_product = {change["product_name"]: dict(change) for change in first
                  if change["change"] != "missing" or change["product_name"] in later_products}
    for change in later:
        earlier = by_product.get(change["product_name"])
        if earlier is None:
            by_product[change["product_name"]] = dict(change)
            continue
        earlier["new_quantity"] = change["new_quantity"]
        if change["change"] in ("removed", "missing"):
            earlier["change"] = change["change"]
        elif earlier["old_quantity"] == 0:
            earlier["change"] = "added"
        else:
            earlier["change"] = "quantity_changed"
    return [change for change in by_product.values()
            if change["change"] in ("removed", "missing") or change["new_quantity"] != change["old_quantity"]]


async def remerge_event(event_id: str, camera_id: int) -> None:
    """Merge a door event again, now that camera_id's photo of it arrived late (EventCollector.on_late).

    The snapshot of all the photos is compared with the inventory as the first merge left it, so only
    what the late photo adds is applied: products only it saw, and lower counts the first merge held
    for it. A product that already counted a miss in the first merge doesn't count another one.
    The app is told again, with what changed now.
    """
    try:
        async with AsyncSessionLocal() as db:
            record = (await db.execute(select(EventAnalysis).where(EventAnalysis.event_id == event_id))).scalar_one()
            detections_by_camera = await analyzed_detections(db, event_id)
            if camera_id not in detections_by_camera:
                # The late photo failed (black, corrupted): it adds nothing
                log(logger, "late image failed, event not merged again", event_id=event_id, camera_id=camera_id)
                return
            snapshot = merge_detections(detections_by_camera)
            changes = diff_inventory(snapshot, await current_quantities(db))
            cameras = set(detections_by_camera)
            # The cameras whose misses were counted the first time (none if that merge failed)
            first = None if record.error else set(record.camera_ids) & cameras
            held = await apply_quantities(db, snapshot, changes, record.created_at, cameras_analyzed=cameras)
            removed = await apply_removals(db, changes, record.created_at, cameras_analyzed=cameras,
                                           already_counted=first)
            recorded = [_recorded_change(change, removed, held) for change in changes
                        if change.change != ChangeType.UNCHANGED]
            record.camera_ids = sorted(set(record.camera_ids) | {camera_id})
            record.snapshot = [{**asdict(item), "camera_ids": sorted(item.camera_ids)} for item in snapshot.values()]
            record.changes = recorded if record.error else combine_changes(record.changes, recorded)
            record.error = None
            await db.commit()
            all_cameras = set(record.camera_ids)
    except Exception:
        logger.exception("could not merge the late image", extra={"fields": {"event_id": event_id, "camera_id": camera_id}})
        return
    log(logger, "event merged again with a late image", event_id=event_id, camera_id=camera_id,
        changes=",".join(f"{c['product_name']}:{c['change']}" for c in recorded) or "-")

    if removed:
        try:
            async with AsyncSessionLocal() as db:
                await shopping.add_ran_out_products(db, removed)
        except Exception:
            logger.exception("could not update the shopping list", extra={"fields": {"event_id": event_id}})
    try:
        await alert_hub.event_merged(all_cameras, recorded, event_id)
    except Exception:
        logger.exception("could not update the alerts", extra={"fields": {"event_id": event_id}})


collector = EventCollector(sync_event, on_late=remerge_event)


def _timed_analyze(path: str, camera_id: int) -> tuple[list, int]:
    # Timed inside the analysis thread, so the time an image waited in the queue isn't included
    start = time.perf_counter()
    detections = analyze_image(path, camera_id)
    return detections, round((time.perf_counter() - start) * 1000)


async def analyze_upload(analysis_id: int, path: str) -> None:
    """Analyze one uploaded image and record the result in its ImageAnalysis row.

    Runs as a background task, so it never raises: a failed analysis is marked failed with the error,
    and the door event goes on with the other cameras.
    """
    try:
        event_id, camera_id = await _analyze(analysis_id, path)
    except Exception:
        # The row itself couldn't be read or saved (e.g. the database is down). The event is still
        # merged from the other cameras after the timeout
        logger.exception("image analysis could not be run or recorded", extra={"fields": {"analysis_id": analysis_id}})
        return
    await collector.image_analyzed(event_id, camera_id)


async def _analyze(analysis_id: int, path: str) -> tuple[str, int]:
    async with AsyncSessionLocal() as db:
        analysis = await db.get(ImageAnalysis, analysis_id)
        analysis.status = AnalysisStatus.PROCESSING.value
        await db.commit()

        try:
            detections, analysis.processing_time_ms = await asyncio.get_running_loop().run_in_executor(
                _analysis_executor, _timed_analyze, path, analysis.camera_id
            )
            analysis.detections = [asdict(detection) for detection in detections]
            analysis.status = AnalysisStatus.DONE.value
        except ImageRejectedError as error:
            # A black or corrupted image (already logged by preprocess)
            analysis.error = str(error)
            analysis.status = AnalysisStatus.FAILED.value
        except Exception as error:
            # Anything else, e.g. no trained model or an OpenCV error. The traceback goes to the log
            logger.exception("image analysis crashed", extra={"fields": {"analysis_id": analysis_id}})
            analysis.error = _describe(error)
            analysis.status = AnalysisStatus.FAILED.value
        await db.commit()

        log(logger, "image analyzed", logging.INFO if analysis.status == AnalysisStatus.DONE.value else logging.WARNING,
            event_id=analysis.event_id, camera_id=analysis.camera_id, status=analysis.status,
            processing_ms=analysis.processing_time_ms if analysis.processing_time_ms is not None else "-",
            detections=len(analysis.detections or []),
            **({"error": analysis.error} if analysis.error else {}))
        return analysis.event_id, analysis.camera_id


async def fail_interrupted_analyses() -> None:
    """Mark analyses left pending or processing by a server restart as failed, so none stay stuck.

    Called on startup, before new images arrive.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(ImageAnalysis)
            .where(ImageAnalysis.status.in_([AnalysisStatus.PENDING.value, AnalysisStatus.PROCESSING.value]))
            .values(status=AnalysisStatus.FAILED.value, error="The server restarted before the analysis finished")
        )
        await db.commit()
    if result.rowcount:
        log(logger, "analyses interrupted by a restart marked failed", logging.WARNING, count=result.rowcount)
