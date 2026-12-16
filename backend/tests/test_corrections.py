"""Detection corrections from the app (SR-128). Uses the separate test database, like test_shopping.py:
    docker compose up -d db
    docker compose run --rm web python -m unittest discover tests
Without a reachable database these tests are skipped.
"""
import asyncio
import unittest

import asyncpg
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import corrections
from database import Base
from models import DetectionCorrection, EventAnalysis, ImageAnalysis, Inventory
from tests.test_inventory_flow import TEST_DATABASE_URL, ensure_test_database

_database_error: str | None = None


def snapshot_item(product_name: str, quantity: int = 1) -> dict:
    return {"product_name": product_name, "category": None, "quantity": quantity, "confidence": 0.9, "camera_ids": [1]}


YOGURT_LEFT = [10, 100, 60, 180]
YOGURT_RIGHT = [70, 100, 120, 180]


def detection(class_name: str, bbox: list[int]) -> dict:
    return {"class_name": class_name, "category": None, "confidence": 0.9, "bbox": bbox}


class CorrectionsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        global _database_error
        if _database_error is None:
            try:
                await ensure_test_database()
            except (OSError, asyncio.TimeoutError, asyncpg.PostgresError) as error:
                _database_error = str(error) or type(error).__name__
        if _database_error:
            self.skipTest(f"test database not reachable: {_database_error}")
        self.engine = create_async_engine(TEST_DATABASE_URL)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)
        self.db = async_sessionmaker(self.engine, expire_on_commit=False)()
        self.event = EventAnalysis(event_id="e1", camera_ids=[1], timed_out=False,
                                   snapshot=[snapshot_item("yogurt", 2), snapshot_item("milk")], changes=[])
        self.db.add(self.event)
        # Two yogurts on camera 1's photo, and a photo of another event
        self.photo = ImageAnalysis(filename="0001_e1/cam1.jpg", camera_id=1, event_id="e1", status="done",
                                   detections=[detection("yogurt", YOGURT_LEFT), detection("yogurt", YOGURT_RIGHT),
                                               detection("milk", [400, 50, 480, 250])])
        self.other_photo = ImageAnalysis(filename="0002_e2/cam1.jpg", camera_id=1, event_id="e2", status="done",
                                         detections=[detection("yogurt", YOGURT_LEFT)])
        self.db.add_all([self.photo, self.other_photo])
        await self.db.commit()

    async def asyncTearDown(self):
        await self.db.close()
        await self.engine.dispose()

    async def saved(self):
        return [(row.kind, row.detected_product, row.correct_product)
                for row in await corrections.list_for_event(self.db, "e1")]

    async def test_a_wrong_product_is_saved_with_the_correct_one(self):
        await corrections.correct(self.db, self.event, "yogurt", "white_cheese")

        self.assertEqual(await self.saved(), [("wrong", "yogurt", "white_cheese")])

    async def test_no_correct_product_means_not_a_product(self):
        await corrections.correct(self.db, self.event, "milk", None)

        self.assertEqual(await self.saved(), [("not_a_product", "milk", None)])

    async def test_correcting_again_replaces_the_earlier_correction(self):
        first = await corrections.correct(self.db, self.event, "yogurt", "white_cheese")
        second = await corrections.correct(self.db, self.event, "yogurt", "cream_cheese")

        self.assertEqual(second.id, first.id)
        self.assertEqual(await self.saved(), [("wrong", "yogurt", "cream_cheese")])

    async def test_invalid_corrections_are_refused(self):
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct(self.db, self.event, "ketchup", "mustard")  # not detected in the event
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct(self.db, self.event, "yogurt", "toilet_paper")  # not in the catalog
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct(self.db, self.event, "yogurt", "yogurt")
        self.assertEqual(await self.saved(), [])

    async def test_corrections_belong_to_their_event(self):
        other = EventAnalysis(event_id="e2", camera_ids=[1], timed_out=False, snapshot=[snapshot_item("yogurt")], changes=[])
        self.db.add(other)
        await self.db.commit()

        await corrections.correct(self.db, other, "yogurt", "milk")

        self.assertEqual(await self.saved(), [])

    async def test_a_correction_does_not_change_the_inventory(self):
        self.db.add(Inventory(product_name="yogurt", quantity=2, source="ai"))
        await self.db.commit()

        await corrections.correct(self.db, self.event, "yogurt", "white_cheese")

        rows = (await self.db.execute(select(Inventory))).scalars().all()
        self.assertEqual([(row.product_name, row.quantity) for row in rows], [("yogurt", 2)])
        self.assertEqual(len((await self.db.execute(select(DetectionCorrection))).scalars().all()), 1)

    async def photo_corrections(self):
        return [(row.kind, row.analysis_id, row.bbox, row.detected_product, row.correct_product)
                for row in await corrections.list_for_event(self.db, "e1")]

    async def test_one_box_of_two_same_products_is_corrected(self):
        await corrections.correct_box(self.db, self.event, self.photo, YOGURT_RIGHT, "white_cheese")

        self.assertEqual(await self.photo_corrections(),
                         [("wrong", self.photo.id, YOGURT_RIGHT, "yogurt", "white_cheese")])

    async def test_correcting_a_box_again_replaces_its_correction_only(self):
        first = await corrections.correct_box(self.db, self.event, self.photo, YOGURT_RIGHT, "white_cheese")
        await corrections.correct_box(self.db, self.event, self.photo, YOGURT_LEFT, None)
        again = await corrections.correct_box(self.db, self.event, self.photo, YOGURT_RIGHT, "cream_cheese")

        self.assertEqual(again.id, first.id)
        self.assertEqual(await self.photo_corrections(), [
            ("wrong", self.photo.id, YOGURT_RIGHT, "yogurt", "cream_cheese"),
            ("not_a_product", self.photo.id, YOGURT_LEFT, "yogurt", None),
        ])

    async def test_invalid_box_corrections_are_refused(self):
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct_box(self.db, self.event, self.photo, [0, 0, 5, 5], "milk")  # no such box
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct_box(self.db, self.event, self.other_photo, YOGURT_LEFT, "milk")  # other event
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct_box(self.db, self.event, None, YOGURT_LEFT, "milk")
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.correct_box(self.db, self.event, self.photo, YOGURT_LEFT, "yogurt")
        self.assertEqual(await self.saved(), [])

    async def test_missing_products_are_marked_on_the_photo_once_each(self):
        first = await corrections.mark_missing(self.db, self.event, self.photo, "mayonnaise")
        again = await corrections.mark_missing(self.db, self.event, self.photo, "mayonnaise")
        await corrections.mark_missing(self.db, self.event, self.photo, None)  # not in the catalog

        self.assertEqual(again.id, first.id)
        self.assertEqual(await self.photo_corrections(), [
            ("missing", self.photo.id, None, None, "mayonnaise"),
            ("missing", self.photo.id, None, None, None),
        ])

    async def test_a_missing_product_must_be_in_the_catalog_and_on_the_event_photo(self):
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.mark_missing(self.db, self.event, self.photo, "toilet_paper")
        with self.assertRaises(corrections.InvalidCorrection):
            await corrections.mark_missing(self.db, self.event, self.other_photo, "milk")
        self.assertEqual(await self.saved(), [])


if __name__ == "__main__":
    unittest.main()
