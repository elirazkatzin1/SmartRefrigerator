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
from models import DetectionCorrection, EventAnalysis, Inventory
from tests.test_inventory_flow import TEST_DATABASE_URL, ensure_test_database

_database_error: str | None = None


def snapshot_item(product_name: str, quantity: int = 1) -> dict:
    return {"product_name": product_name, "category": None, "quantity": quantity, "confidence": 0.9, "camera_ids": [1]}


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


if __name__ == "__main__":
    unittest.main()
