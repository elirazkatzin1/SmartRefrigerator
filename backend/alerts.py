"""Real-time fridge alerts for the app's Home screen (SR-92), sent over a WebSocket.

The server keeps the active alerts and sends the whole list to every connected app whenever it
changes: {"type": "alerts", "alerts": [...]}. Sending the full list (instead of add/remove messages)
means an app that reconnects after a dropped connection is up to date right away.

Alert types:
- door_open (warning): the door has been open for DOOR_OPEN_ALERT_S. Cleared when it closes.
- camera_offline (critical): a camera's photo was missing from the last door-close event (it was
  merged after the timeout without it). Cleared once that camera's photo arrives for an event again.
  The cameras send no heartbeat, so a missing photo is the only sign that a camera is down.
- expiring_soon (info): a product expires within EXPIRY_ALERT_DAYS days (0 = today).
- expired (warning): a product's expiration date has passed.
  Both come from Inventory.expiration_date, estimated from the product's shelf life or entered by the
  user (SR-123). They are computed from the inventory each time the list is sent, so they follow
  edits and new days. An estimated date says "probably", since it is a guess.

Door and camera alerts are kept in memory: after a server restart they are empty until the next event.

Besides the list, the server sends one-off activity messages, which the app shows as a notification
and doesn't keep: {"type": "activity", "activity": {...}}. Activity kinds:
- door_opened / door_closed: every door status from the door sensor.
- photos: a door-close event was merged; which cameras sent a photo, and which didn't.
- inventory: what that event changed in the inventory: the products added and the ones taken out.
Each activity is also saved (ActivityLog), so the app can show the history: GET /api/v1/activity.
"""
import asyncio
import logging
import os
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import WebSocket
from sqlalchemy import select

from database import AsyncSessionLocal
from inventory.event_collector import EXPECTED_CAMERAS
from log import log
from models import ActivityLog, Inventory

logger = logging.getLogger(__name__)

DOOR_OPEN_ALERT_S = float(os.getenv("DOOR_OPEN_ALERT_S", "120"))
# Alert about a product from this many days before its expiration date: 2 = when it expires
# today, tomorrow or the day after
EXPIRY_ALERT_DAYS = 2
# Expiry alerts change when the day rolls over, without any event, so the list is resent this often
REFRESH_INTERVAL_S = 600
# How long to wait for one app to take a message. A phone that went to sleep can leave its connection
# hanging without closing it, and a send to it then waits until the connection times out (~1 minute)
SEND_TIMEOUT_S = 2
# Days are counted on an Israel calendar, like in the app
LOCAL_TZ = ZoneInfo("Asia/Jerusalem")

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


@dataclass
class Alert:
    # Stable per alert, e.g. "camera_offline:3", so the app can keep its place in the list
    id: str
    type: str  # door_open | camera_offline | expiring_soon | expired
    severity: str  # info | warning | critical
    message: str
    created_at: str  # ISO 8601 in UTC
    # For expiry alerts: the product's expiration date (YYYY-MM-DD), used to put the soonest first
    expires_on: str | None = None


@dataclass
class Activity:
    """Something that just happened in the fridge: shown once as a notification, not kept in the list."""
    id: str
    kind: str  # door_opened | door_closed | photos | inventory
    message: str
    created_at: str  # ISO 8601 in UTC
    # The door event it is about (photos, inventory), so the app can open that event's screen (SR-128)
    event_id: str | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _display_name(product_name: str) -> str:
    # "cottage_cheese" -> "Cottage cheese", like formatProductName in the app
    return product_name.replace("_", " ").strip().capitalize()


def _expiry_message(name: str, days_left: int, estimated: bool) -> str:
    if days_left < 0:
        if estimated:
            return f"{name} has probably expired"
        return f"{name} expired {'yesterday' if days_left == -1 else f'{-days_left} days ago'}"
    when = "today" if days_left == 0 else "tomorrow" if days_left == 1 else f"in {days_left} days"
    return f"{name} {'probably ' if estimated else ''}expires {when}"


def item_alerts(rows: Iterable[Inventory], today: date) -> list[Alert]:
    """An expiring_soon or expired alert for every product within EXPIRY_ALERT_DAYS of its expiration date."""
    alerts = []
    for row in rows:
        if row.expiration_date is None:
            continue
        days_left = (row.expiration_date - today).days
        if days_left > EXPIRY_ALERT_DAYS:
            continue
        expired = days_left < 0
        alerts.append(Alert(
            # One id per product for both types, so the app sees one alert that changes, not two
            id=f"expiry:{row.id}",
            type="expired" if expired else "expiring_soon",
            severity="warning" if expired else "info",
            message=_expiry_message(_display_name(row.product_name), days_left,
                                    estimated=row.expiration_source == "estimated"),
            created_at=_now_iso(),
            expires_on=row.expiration_date.isoformat(),
        ))
    return alerts


def missing_cameras(reported: Iterable[int], expected: int) -> set[int]:
    """The camera ids (1..expected) that did not send a photo of an event."""
    return set(range(1, expected + 1)) - set(reported)


def _join(numbers: Iterable[int]) -> str:
    # [1, 2, 3] -> "1, 2 and 3"
    names = [str(number) for number in sorted(numbers)]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def photos_message(camera_ids: Iterable[int], missing: Iterable[int]) -> str:
    """E.g. "Photos from cameras 1, 3 and 4. Camera 2 didn't send one"."""
    camera_ids, missing = sorted(camera_ids), sorted(missing)
    if camera_ids:
        message = f"Photo{'s' if len(camera_ids) > 1 else ''} from camera{'s' if len(camera_ids) > 1 else ''} {_join(camera_ids)}"
    else:
        message = "No camera sent a photo"
    if missing and camera_ids:
        message += f". Camera{'s' if len(missing) > 1 else ''} {_join(missing)} didn't send one"
    return message


def _with_count(name: str, count: int) -> str:
    return name if count == 1 else f"{name} x{count}"


def inventory_message(changes: Iterable[dict]) -> str | None:
    """E.g. "Added: Milk, Tomato x2. Taken out: Lemon", from EventAnalysis.changes. None when nothing changed.

    Products not seen but kept for now ("missing", they may be hidden) are not reported as taken out.
    """
    added, taken = [], []
    for change in changes:
        delta = (change["new_quantity"] or 0) - (change["old_quantity"] or 0)
        if change["change"] == "missing" or delta == 0:
            continue
        name = _display_name(change["product_name"])
        (added if delta > 0 else taken).append(_with_count(name, abs(delta)))
    parts = [f"Added: {', '.join(added)}" if added else None, f"Taken out: {', '.join(taken)}" if taken else None]
    return ". ".join(part for part in parts if part) or None


async def _save_activity(kind: str, message: str, created_at: datetime, event_id: str | None = None) -> int:
    async with AsyncSessionLocal() as db:
        row = ActivityLog(kind=kind, message=message, created_at=created_at, event_id=event_id)
        db.add(row)
        await db.commit()
        return row.id


def sort_alerts(alerts: list[Alert]) -> list[Alert]:
    """Most severe first. Within a severity: door and camera alerts (newest first), then expiry alerts
    (the soonest expiration first)."""
    newest_first = sorted(alerts, key=lambda alert: alert.created_at, reverse=True)
    # Python's sort is stable, so each sort keeps the order of the previous one for equal keys
    by_expiry = sorted(newest_first, key=lambda alert: alert.expires_on or "")
    return sorted(by_expiry, key=lambda alert: SEVERITY_ORDER[alert.severity])


async def _load_inventory() -> list[Inventory]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(select(Inventory).where(Inventory.removed_at.is_(None)))).scalars().all())


class AlertHub:
    """Keeps the active alerts and the connected apps, and sends every app the list when it changes."""

    def __init__(self, load_inventory: Callable[[], Awaitable[list[Inventory]]] = _load_inventory,
                 door_open_alert_s: float = DOOR_OPEN_ALERT_S, expected_cameras: int = EXPECTED_CAMERAS,
                 save_activity: Callable[[str, str, datetime, str | None], Awaitable[int]] = _save_activity):
        self._load_inventory = load_inventory
        self._save_activity = save_activity
        self._door_open_alert_s = door_open_alert_s
        self._expected_cameras = expected_cameras
        self._clients: set[WebSocket] = set()
        # door_open and camera_offline alerts; expiry ones are computed when sending
        self._alerts: dict[str, Alert] = {}
        self._door_timer: asyncio.Task | None = None

    async def current_alerts(self) -> list[dict]:
        alerts = list(self._alerts.values())
        try:
            alerts += item_alerts(await self._load_inventory(), datetime.now(LOCAL_TZ).date())
        except Exception:
            # E.g. the database is down: still send the door and camera alerts
            logger.exception("could not load the inventory for alerts")
        return [asdict(alert) for alert in sort_alerts(alerts)]

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.add(websocket)
        await websocket.send_json({"type": "alerts", "alerts": await self.current_alerts()})
        log(logger, "app connected to alerts", clients=len(self._clients))

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self) -> None:
        """Send the current list to every connected app."""
        if not self._clients:
            return
        await self._send({"type": "alerts", "alerts": await self.current_alerts()})

    async def send_activity(self, kind: str, message: str, event_id: str | None = None) -> None:
        """Save it to the history and tell every connected app that something just happened."""
        now = datetime.now(timezone.utc)
        try:
            # Stored in UTC without a timezone, like the other tables
            activity_id = str(await self._save_activity(kind, message, now.replace(tzinfo=None), event_id))
        except Exception:
            # E.g. the database is down: the apps still get it, it is only missing from the history
            logger.exception("could not save the activity", extra={"fields": {"kind": kind}})
            activity_id = f"{kind}:{now.isoformat()}"
        activity = Activity(id=activity_id, kind=kind, message=message, created_at=now.isoformat(), event_id=event_id)
        await self._send({"type": "activity", "activity": asdict(activity)})

    async def _send(self, message: dict) -> None:
        # To all apps at once, each with a time limit, so one app that stopped answering doesn't hold up
        # the others or whatever is waiting for this send (e.g. the camera's door status request)
        clients = list(self._clients)
        results = await asyncio.gather(
            *(asyncio.wait_for(websocket.send_json(message), SEND_TIMEOUT_S) for websocket in clients),
            return_exceptions=True,
        )
        for websocket, result in zip(clients, results):
            if isinstance(result, BaseException):
                # The app went away without closing the connection, or stopped answering
                self._clients.discard(websocket)
                log(logger, "app dropped from alerts", logging.WARNING, error=type(result).__name__,
                    clients=len(self._clients))

    @property
    def expected_cameras(self) -> int:
        return self._expected_cameras

    def offline_cameras(self) -> list[int]:
        """The cameras whose photo was missing from the last door event (the active camera_offline alerts)."""
        prefix = "camera_offline:"
        return sorted(int(key[len(prefix):]) for key in self._alerts if key.startswith(prefix))

    async def door_changed(self, door_open: bool) -> None:
        """Called on every door status. Starts the door-open timer, or clears it and the alert."""
        if self._door_timer is not None:
            self._door_timer.cancel()
            self._door_timer = None
        if door_open:
            self._door_timer = asyncio.create_task(self._alert_when_door_left_open())
        elif self._alerts.pop("door_open", None) is not None:
            await self.broadcast()
        await self.send_activity("door_opened" if door_open else "door_closed",
                                 "The fridge door was opened" if door_open else "The fridge door was closed")

    async def _alert_when_door_left_open(self) -> None:
        await asyncio.sleep(self._door_open_alert_s)
        self._door_timer = None
        minutes = max(1, round(self._door_open_alert_s / 60))
        self._alerts["door_open"] = Alert(
            id="door_open",
            type="door_open",
            severity="warning",
            message=f"The fridge door has been open for over {minutes} minute{'s' if minutes > 1 else ''}",
            created_at=_now_iso(),
        )
        log(logger, "door left open", seconds=self._door_open_alert_s)
        await self.broadcast()

    async def event_merged(self, camera_ids: Iterable[int], changes: Iterable[dict] = (),
                           event_id: str | None = None) -> None:
        """Called after a door-close event was merged into the inventory (camera_ids = the photos that arrived,
        changes = EventAnalysis.changes, empty when the inventory update failed)."""
        camera_ids = set(camera_ids)
        missing = missing_cameras(camera_ids, self._expected_cameras)
        for camera_id in range(1, self._expected_cameras + 1):
            key = f"camera_offline:{camera_id}"
            if camera_id not in missing:
                self._alerts.pop(key, None)
            elif key not in self._alerts:
                self._alerts[key] = Alert(
                    id=key,
                    type="camera_offline",
                    severity="critical",
                    message=f"Camera {camera_id} didn't send a photo of the last door event",
                    created_at=_now_iso(),
                )
        if missing:
            log(logger, "cameras missing from event", logging.WARNING, cameras=sorted(missing))
        # The inventory changed too, so the expiry alerts may have
        await self.broadcast()
        # One notification per merge: what changed (and which camera is missing), or else which cameras sent photos
        message = inventory_message(changes)
        if message:
            if missing:
                message += f". Camera{'s' if len(missing) > 1 else ''} {_join(missing)} didn't send a photo"
            await self.send_activity("inventory", message, event_id)
        else:
            await self.send_activity("photos", photos_message(camera_ids, missing), event_id)

    async def refresh_forever(self) -> None:
        """Resend the list periodically, so expiry alerts follow the date. Run as a task."""
        while True:
            await asyncio.sleep(REFRESH_INTERVAL_S)
            await self.broadcast()


alert_hub = AlertHub()
