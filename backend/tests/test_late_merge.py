"""A camera photo that arrives after its door event was merged merges the event again (analysis.remerge_event).

Runs against the test database, like test_failures (skipped when it isn't reachable):
    docker compose run --rm web python -m unittest discover tests
"""
import unittest
from unittest import mock

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import analysis
import test_inventory_flow
from database import Base
from inventory.event_collector import ReadyEvent
from models import AnalysisStatus, EventAnalysis, ImageAnalysis, Inventory
from test_inventory_flow import TEST_DATABASE_URL, detection, ensure_test_database


class LateMergeTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if test_inventory_flow._database_error is None:
            try:
                await ensure_test_database()
            except Exception as error:
                test_inventory_flow._database_error = str(error) or type(error).__name__
        if test_inventory_flow._database_error:
            self.skipTest(f"test database not reachable: {test_inventory_flow._database_error}")

        self.engine = create_async_engine(TEST_DATABASE_URL)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        for name, value in (("AsyncSessionLocal", sessions), ("alert_hub", mock.AsyncMock())):
            patcher = mock.patch.object(analysis, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.alert_hub = analysis.alert_hub
        self.db = sessions()

    async def asyncTearDown(self):
        await self.db.close()
        await self.engine.dispose()

    async def photo(self, event_id: str, camera_id: int, detections: list[dict]) -> None:
        self.db.add(ImageAnalysis(filename=f"{event_id}/cam{camera_id}.jpg", camera_id=camera_id, event_id=event_id,
                                  status=AnalysisStatus.DONE.value, detections=detections))
        await self.db.commit()

    async def door_event(self, event_id: str, photos: dict[int, list[dict]], timed_out: bool = False) -> None:
        for camera_id, detections in photos.items():
            await self.photo(event_id, camera_id, detections)
        await analysis.sync_event(ReadyEvent(event_id, set(photos), timed_out=timed_out))

    async def quantities(self) -> dict[str, int]:
        rows = (await self.db.execute(select(Inventory).where(Inventory.removed_at.is_(None)))).scalars().all()
        totals = {}
        for row in rows:
            totals[row.product_name] = totals.get(row.product_name, 0) + row.quantity
        return totals

    async def changes(self, event_id: str) -> list[tuple[str, str, int, int]]:
        self.db.expire_all()
        record = (await self.db.execute(select(EventAnalysis).where(EventAnalysis.event_id == event_id))).scalar_one()
        return [(c["product_name"], c["change"], c["old_quantity"], c["new_quantity"]) for c in record.changes]

    async def test_eggs_of_a_late_camera_are_not_taken_out(self):
        # 2 eggs only camera 1 sees, 3 only camera 4 sees
        await self.door_event("e0", {1: [detection("eggs", x=0.3)] * 2, 4: [detection("eggs", x=0.6)] * 3})

        # Camera 1's photo is late: the eggs it saw are not taken out meanwhile
        await self.door_event("e1", {4: [detection("eggs", x=0.6)] * 3}, timed_out=True)
        self.assertEqual(await self.quantities(), {"eggs": 5})
        self.assertEqual(await self.changes("e1"), [("eggs", "missing", 5, 3)])

        await self.photo("e1", 1, [detection("eggs", x=0.3)] * 2)
        await analysis.remerge_event("e1", 1)

        self.assertEqual(await self.quantities(), {"eggs": 5})
        # Nothing changed in this event after all
        self.assertEqual(await self.changes("e1"), [])
        rows = (await self.db.execute(select(Inventory))).scalars().all()
        self.assertEqual(len(rows), 1)

    async def test_fewer_items_seen_with_the_late_photo_are_taken_out(self):
        await self.door_event("e0", {1: [detection("eggs", x=0.3)] * 2, 4: [detection("eggs", x=0.6)] * 3})
        await self.door_event("e1", {4: [detection("eggs", x=0.6)] * 3}, timed_out=True)

        # One of camera 1's eggs was really used
        await self.photo("e1", 1, [detection("eggs", x=0.3)])
        await analysis.remerge_event("e1", 1)

        self.assertEqual(await self.quantities(), {"eggs": 4})
        self.assertEqual(await self.changes("e1"), [("eggs", "quantity_changed", 5, 4)])

    async def test_product_only_the_late_camera_sees_is_added(self):
        await self.door_event("e1", {4: [detection("milk")]}, timed_out=True)

        await self.photo("e1", 1, [detection("butter")])
        await analysis.remerge_event("e1", 1)

        self.assertEqual(await self.quantities(), {"milk": 1, "butter": 1})
        self.assertEqual(await self.changes("e1"), [("milk", "added", 0, 1), ("butter", "added", 0, 1)])
        self.alert_hub.event_merged.assert_awaited_with({1, 4}, [
            {"product_name": "butter", "change": "added", "old_quantity": 0, "new_quantity": 1}], "e1")

    async def test_a_miss_is_not_counted_twice_for_one_event(self):
        await self.door_event("e0", {1: [detection("butter")], 4: [detection("milk")]})
        # Camera 4 reports without the milk: one miss
        await self.door_event("e1", {4: []}, timed_out=True)

        await self.photo("e1", 1, [detection("butter")])
        await analysis.remerge_event("e1", 1)

        # Still one miss, so the milk is kept (it is removed after 2)
        milk = (await self.db.execute(select(Inventory).where(Inventory.product_name == "milk"))).scalar_one()
        self.assertEqual((milk.missed_events, milk.removed_at), (1, None))

    async def test_the_late_camera_counts_its_own_misses(self):
        await self.door_event("e0", {1: [detection("butter")], 4: [detection("milk")]})
        # Camera 1 missing: the butter only it sees doesn't count a miss yet
        await self.door_event("e1", {4: [detection("milk")]}, timed_out=True)

        await self.photo("e1", 1, [])
        await analysis.remerge_event("e1", 1)

        butter = (await self.db.execute(select(Inventory).where(Inventory.product_name == "butter"))).scalar_one()
        self.assertEqual(butter.missed_events, 1)

    async def test_photos_merged_before_a_restart_are_not_counted_twice(self):
        # Cameras 3 and 4 were analyzed, then the server restarted and the collector only knew camera 1
        await self.door_event("e0", {1: [detection("butter")], 4: [detection("yogurt")]})
        await self.photo("e1", 3, [])
        await self.photo("e1", 4, [])
        await self.door_event("e1", {1: [detection("butter")]}, timed_out=True)

        await self.photo("e1", 2, [])
        await analysis.remerge_event("e1", 2)

        # The yogurt missed once (camera 4), not twice
        yogurt = (await self.db.execute(select(Inventory).where(Inventory.product_name == "yogurt"))).scalar_one()
        self.assertEqual((yogurt.missed_events, yogurt.removed_at), (1, None))

    async def test_failed_late_photo_changes_nothing(self):
        await self.door_event("e1", {4: [detection("milk")]}, timed_out=True)
        self.db.add(ImageAnalysis(filename="e1/cam1.jpg", camera_id=1, event_id="e1",
                                  status=AnalysisStatus.FAILED.value, error="black image"))
        await self.db.commit()
        self.alert_hub.event_merged.reset_mock()

        await analysis.remerge_event("e1", 1)

        self.assertEqual(await self.quantities(), {"milk": 1})
        self.alert_hub.event_merged.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
