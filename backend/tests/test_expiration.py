"""The estimated expiration date of a product the cameras added (inventory/expiration.py, SR-127)."""
import unittest
from datetime import date, datetime

from inventory.expiration import estimated_expiration
from vision.products import PRODUCTS


class EstimatedExpirationTest(unittest.TestCase):
    def test_the_day_put_in_plus_the_shelf_life(self):
        self.assertEqual(estimated_expiration("milk", datetime(2026, 12, 1, 9, 0)), date(2026, 12, 8))
        self.assertEqual(estimated_expiration("ketchup", datetime(2026, 12, 1, 9, 0)), date(2027, 5, 30))

    def test_the_day_is_the_israel_day(self):
        # 23:30 UTC on 1/12 is already 2/12 in Israel
        self.assertEqual(estimated_expiration("milk", datetime(2026, 12, 1, 23, 30)), date(2026, 12, 9))

    def test_a_product_not_in_the_catalog_has_no_estimate(self):
        self.assertIsNone(estimated_expiration("toilet_paper", datetime(2026, 12, 1)))

    def test_every_product_has_a_shelf_life(self):
        for product in PRODUCTS:
            with self.subTest(product=product.name):
                self.assertGreater(product.shelf_life_days, 0)


if __name__ == "__main__":
    unittest.main()
