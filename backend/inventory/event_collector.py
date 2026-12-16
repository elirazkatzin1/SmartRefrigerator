"""Group the analyzed images of one door-close event before merging them into one fridge snapshot.

All cameras photograph the fridge on the same door-close event (the same event_id), but their images
arrive one by one: the cameras upload only once the door opens again and WiFi is back, and each image
is analyzed separately. The event is ready when every expected camera's image has been analyzed, or
after a timeout from the first one, so a camera that failed or whose image never arrives doesn't hold
the event back forever.

A photo that arrives after its event was merged (a camera with a weak WiFi signal) is not thrown away:
if it is of the latest event and arrives within LATE_MERGE_WINDOW_S, the event is merged again with it
(on_late). An older one could overwrite what a newer event saw, so it is ignored.
"""
import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from log import log

logger = logging.getLogger(__name__)

# How many cameras the fridge has. The design is 5; set EXPECTED_CAMERAS while fewer are installed,
# otherwise every event waits for the full timeout
EXPECTED_CAMERAS = int(os.getenv("EXPECTED_CAMERAS", "5"))
# Seconds from the first analyzed image of an event until it is merged with whatever has arrived
EVENT_TIMEOUT_S = float(os.getenv("EVENT_TIMEOUT_S", "15"))
# Seconds after an event was merged in which a late photo of it still merges it again
LATE_MERGE_WINDOW_S = float(os.getenv("LATE_MERGE_WINDOW_S", "120"))


@dataclass
class ReadyEvent:
    event_id: str
    # The cameras whose image was analyzed (successfully or not) before the event was released
    camera_ids: set[int]
    # True when released by the timeout instead of by all cameras arriving
    timed_out: bool


@dataclass
class _PendingEvent:
    camera_ids: set[int] = field(default_factory=set)
    timer: asyncio.Task | None = None


class EventCollector:
    """Calls on_ready once per event_id, when all cameras are in or the timeout has passed.

    Calls on_late(event_id, camera_id) for a late photo of the latest released event, within
    late_window_s of its release. on_ready and on_late never run at the same time, so a late merge
    always comes after the event's first merge.

    State is kept in memory: events still waiting when the server restarts are not released.
    """

    def __init__(self, on_ready: Callable[[ReadyEvent], Awaitable[None]],
                 expected_cameras: int = EXPECTED_CAMERAS, timeout_s: float = EVENT_TIMEOUT_S,
                 on_late: Callable[[str, int], Awaitable[None]] | None = None,
                 late_window_s: float = LATE_MERGE_WINDOW_S):
        self._on_ready = on_ready
        self._on_late = on_late
        self._expected_cameras = expected_cameras
        self._timeout_s = timeout_s
        self._late_window_s = late_window_s
        self._pending: dict[str, _PendingEvent] = {}
        # Events already handed to on_ready, so a late or re-sent image doesn't release them again,
        # with the cameras merged so far
        self._released: dict[str, set[int]] = {}
        # The last event released, and when (time.monotonic())
        self._latest: tuple[str, float] | None = None
        self._lock = asyncio.Lock()

    async def image_analyzed(self, event_id: str, camera_id: int) -> None:
        """Report that one camera's image of this event has been analyzed (done or failed)."""
        if event_id in self._released:
            await self._late_image(event_id, camera_id)
            return

        pending = self._pending.setdefault(event_id, _PendingEvent())
        pending.camera_ids.add(camera_id)
        if pending.timer is None:
            pending.timer = asyncio.create_task(self._release_after_timeout(event_id))

        if len(pending.camera_ids) >= self._expected_cameras:
            pending.timer.cancel()
            await self._release(event_id, timed_out=False)

    async def _release_after_timeout(self, event_id: str) -> None:
        await asyncio.sleep(self._timeout_s)
        pending = self._pending.get(event_id)
        if pending is not None:
            log(logger, "event timed out, merging the cameras that arrived", logging.WARNING, event_id=event_id,
                cameras=sorted(pending.camera_ids), expected=self._expected_cameras)
            await self._release(event_id, timed_out=True)

    async def _release(self, event_id: str, timed_out: bool) -> None:
        pending = self._pending.pop(event_id, None)
        if pending is None:
            return
        self._released[event_id] = set(pending.camera_ids)
        self._latest = (event_id, time.monotonic())
        async with self._lock:
            await self._on_ready(ReadyEvent(event_id, pending.camera_ids, timed_out))

    async def _late_image(self, event_id: str, camera_id: int) -> None:
        merged = self._released[event_id]
        if camera_id in merged:
            # Re-sent by the camera's upload queue: already part of the event
            return
        latest_id, released_at = self._latest
        age_s = time.monotonic() - released_at
        if self._on_late is None or latest_id != event_id or age_s > self._late_window_s:
            log(logger, "image arrived after its event was merged, ignored", logging.WARNING, event_id=event_id,
                camera_id=camera_id, reason="newer event" if latest_id != event_id else "too late",
                seconds=round(age_s))
            return
        merged.add(camera_id)
        log(logger, "late image, merging its event again", event_id=event_id, camera_id=camera_id,
            seconds=round(age_s))
        async with self._lock:
            await self._on_late(event_id, camera_id)
