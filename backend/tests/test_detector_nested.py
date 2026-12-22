"""Removing a box nested in a more confident box of the same product (vision.detector.drop_nested)."""
import unittest

from vision.detector import Detection, drop_nested


def box(name: str, confidence: float, bbox: tuple[int, int, int, int]) -> Detection:
    return Detection(class_name=name, category=None, confidence=confidence, bbox=bbox)


class DropNestedTest(unittest.TestCase):
    def test_the_top_of_a_bottle_boxed_again_is_removed(self):
        # Camera 2, event 2c7996c1058a72fd: one ketchup bottle, boxed whole and again its top
        bottle = box("ketchup", 0.73, (322, 0, 637, 363))
        top = box("ketchup", 0.54, (367, 0, 635, 166))

        self.assertEqual(drop_nested([bottle, top]), [bottle])

    def test_a_product_in_front_of_another_is_kept(self):
        cheese = box("white_cheese", 0.9, (100, 100, 400, 400))
        egg = box("eggs", 0.6, (150, 250, 220, 330))

        self.assertEqual(drop_nested([cheese, egg]), [cheese, egg])

    def test_a_more_confident_box_inside_a_larger_one_is_kept(self):
        group = box("eggs", 0.55, (100, 100, 400, 200))
        eggs = [box("eggs", 0.9, (110, 110, 190, 190)), box("eggs", 0.85, (300, 110, 390, 190))]

        self.assertEqual(drop_nested([group, *eggs]), [group, *eggs])

    def test_an_egg_cut_off_at_the_edge_next_to_another_is_kept(self):
        # Camera 4, event 7bcf506c4bf040e8: the box of the egg next to the edge takes in the cut-off egg too
        next_to_it = box("eggs", 0.83, (0, 207, 80, 335))
        cut_off = box("eggs", 0.53, (0, 200, 41, 340))

        self.assertEqual(drop_nested([next_to_it, cut_off]), [next_to_it, cut_off])

    def test_side_by_side_products_overlapping_a_little_are_kept(self):
        left = box("yogurt", 0.9, (10, 100, 70, 180))
        right = box("yogurt", 0.7, (60, 100, 120, 180))

        self.assertEqual(drop_nested([left, right]), [left, right])


if __name__ == "__main__":
    unittest.main()
