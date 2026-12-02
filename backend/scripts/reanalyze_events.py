"""Analyze the images of saved door events again and update the inventory from them, as if the door
had just closed. For events whose analysis failed, e.g. because there was no trained model yet.

Run inside the backend container, with the server stopped (it would sync the same events too):
    docker compose stop web
    docker compose run --rm web python -m scripts.reanalyze_events              # the latest event
    docker compose run --rm web python -m scripts.reanalyze_events --latest 3   # the latest 3, oldest first
    docker compose run --rm web python -m scripts.reanalyze_events 0079_5df30ff426675e6e

The inventory always follows the latest event, so re-running the latest one is enough to bring it up
to date. Each event is synced at the current time, so replaying many events doesn't recreate their
history: it only repeats the adds and removes, one after the other.
"""
import argparse
import asyncio
import re
from pathlib import Path

from sqlalchemy import delete, select

from analysis import _analyze, sync_event
from database import AsyncSessionLocal
from inventory.event_collector import ReadyEvent
from main import EVENT_FOLDER_PATTERN, IMAGES_DIR
from models import AnalysisStatus, EventAnalysis, ImageAnalysis

CAMERA_FILE = re.compile(r"^cam(\d+)\.jpg$")


def event_folders(names: list[str], latest: int) -> list[Path]:
    folders = sorted(path for path in IMAGES_DIR.iterdir() if path.is_dir() and EVENT_FOLDER_PATTERN.match(path.name))
    if names:
        by_name = {path.name: path for path in folders}
        missing = [name for name in names if name not in by_name]
        if missing:
            raise SystemExit(f"No event folder {', '.join(missing)} in {IMAGES_DIR}")
        return sorted(by_name[name] for name in names)
    return folders[-latest:]


async def reanalyze(folder: Path) -> None:
    event_id = EVENT_FOLDER_PATTERN.match(folder.name).group(2)
    analysis_ids = []
    async with AsyncSessionLocal() as db:
        for image in sorted(folder.iterdir()):
            match = CAMERA_FILE.match(image.name)
            if not match:
                continue
            filename = f"{folder.name}/{image.name}"
            analysis = (await db.execute(select(ImageAnalysis).where(ImageAnalysis.filename == filename))).scalar_one_or_none()
            if analysis is None:
                analysis = ImageAnalysis(filename=filename, camera_id=int(match.group(1)), event_id=event_id)
                db.add(analysis)
            analysis.status, analysis.detections, analysis.error = AnalysisStatus.PENDING.value, None, None
            await db.flush()
            analysis_ids.append((analysis.id, str(image)))
        # The event is recorded again by the sync below
        await db.execute(delete(EventAnalysis).where(EventAnalysis.event_id == event_id))
        await db.commit()

    camera_ids = set()
    for analysis_id, path in analysis_ids:
        camera_ids.add((await _analyze(analysis_id, path))[1])
    await sync_event(ReadyEvent(event_id=event_id, camera_ids=camera_ids, timed_out=False))
    print(f"{folder.name}: cameras {sorted(camera_ids)} analyzed, inventory updated")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("events", nargs="*", help="event folders under storage/images, e.g. 0079_5df30ff426675e6e")
    parser.add_argument("--latest", type=int, default=1, help="without event names: how many of the latest events")
    args = parser.parse_args()
    for folder in event_folders(args.events, args.latest):
        await reanalyze(folder)


if __name__ == "__main__":
    asyncio.run(main())
