"""Turning detection corrections into YOLO labels (scripts/export_corrections.py), and the shapes of a
correction request. No database needed."""
import unittest

from pydantic import ValidationError

from models import DetectionCorrection
from schemas import CorrectionCreate
from scripts.export_corrections import CLASS_IDS, correct_labels, export_name, yolo_line

WIDTH, HEIGHT = 800, 600
YOGURT_LEFT = [10, 100, 60, 180]
YOGURT_RIGHT = [70, 100, 120, 180]
MILK = [400, 50, 480, 250]
DETECTIONS = [{"class_name": "yogurt", "bbox": YOGURT_LEFT}, {"class_name": "yogurt", "bbox": YOGURT_RIGHT},
              {"class_name": "milk", "bbox": MILK}]


def correction(id: int, kind: str, correct_product=None, bbox=None, detected_product=None) -> DetectionCorrection:
    return DetectionCorrection(id=id, event_id="e1", kind=kind, correct_product=correct_product, bbox=bbox,
                               detected_product=detected_product, analysis_id=1 if bbox or kind == "missing" else None)


def line(product: str, bbox: list[int]) -> str:
    return yolo_line(CLASS_IDS[product], bbox, WIDTH, HEIGHT)


class CorrectLabelsTest(unittest.TestCase):
    def test_uncorrected_boxes_are_kept_as_detected(self):
        result = correct_labels(DETECTIONS, [], [], WIDTH, HEIGHT)

        self.assertEqual(result.labels, [line("yogurt", YOGURT_LEFT), line("yogurt", YOGURT_RIGHT), line("milk", MILK)])
        self.assertEqual(result.missing, [])

    def test_only_the_corrected_box_changes_class(self):
        result = correct_labels(DETECTIONS, [correction(1, "wrong", "white_cheese", YOGURT_RIGHT)], [], WIDTH, HEIGHT)

        self.assertEqual(result.labels,
                         [line("yogurt", YOGURT_LEFT), line("white_cheese", YOGURT_RIGHT), line("milk", MILK)])

    def test_a_box_that_is_not_a_product_is_left_out(self):
        result = correct_labels(DETECTIONS, [correction(1, "not_a_product", None, MILK)], [], WIDTH, HEIGHT)

        self.assertEqual(result.labels, [line("yogurt", YOGURT_LEFT), line("yogurt", YOGURT_RIGHT)])

    def test_a_correction_still_fits_a_box_moved_by_a_new_analysis(self):
        moved = [12, 102, 61, 181]
        result = correct_labels([{"class_name": "yogurt", "bbox": moved}],
                                [correction(1, "wrong", "white_cheese", YOGURT_LEFT)], [], WIDTH, HEIGHT)

        self.assertEqual(result.labels, [line("white_cheese", moved)])

    def test_a_corrected_box_the_photo_no_longer_has_is_still_labeled(self):
        result = correct_labels([], [correction(1, "wrong", "white_cheese", YOGURT_LEFT)], [], WIDTH, HEIGHT)

        self.assertEqual(result.labels, [line("white_cheese", YOGURT_LEFT)])

    def test_an_event_correction_applies_to_every_box_of_the_product_unless_the_box_has_its_own(self):
        event = [correction(1, "wrong", "white_cheese", detected_product="yogurt")]
        box = [correction(2, "wrong", "cream_cheese", YOGURT_RIGHT)]

        result = correct_labels(DETECTIONS, box, event, WIDTH, HEIGHT)

        self.assertEqual(result.labels,
                         [line("white_cheese", YOGURT_LEFT), line("cream_cheese", YOGURT_RIGHT), line("milk", MILK)])

    def test_missing_products_are_listed(self):
        result = correct_labels(DETECTIONS, [correction(1, "missing", "mayonnaise"), correction(2, "missing")],
                                [], WIDTH, HEIGHT)

        self.assertEqual(result.missing, ["mayonnaise", None])
        self.assertEqual(len(result.labels), 3)

    def test_labels_are_yolo_center_and_size_relative_to_the_image(self):
        self.assertEqual(yolo_line(5, [400, 300, 600, 450], WIDTH, HEIGHT), "5 0.625000 0.625000 0.250000 0.250000")

    def test_export_names_are_unique_per_photo(self):
        self.assertEqual(export_name("0092_e9e9e9/cam1.jpg"), "corr_0092_e9e9e9_cam1")


class CorrectionRequestTest(unittest.TestCase):
    def test_the_three_kinds_of_request_are_accepted(self):
        CorrectionCreate(analysis_id=1, bbox=YOGURT_LEFT, correct_product="milk")
        CorrectionCreate(analysis_id=1, bbox=YOGURT_LEFT)  # not a product
        CorrectionCreate(kind="missing", analysis_id=1, correct_product="milk")
        CorrectionCreate(detected_product="yogurt", correct_product="milk")

    def test_mixed_or_incomplete_requests_are_refused(self):
        for body in ({}, {"bbox": YOGURT_LEFT}, {"analysis_id": 1}, {"kind": "missing"},
                     {"kind": "missing", "analysis_id": 1, "bbox": YOGURT_LEFT},
                     {"analysis_id": 1, "bbox": YOGURT_LEFT, "detected_product": "yogurt"},
                     {"analysis_id": 1, "bbox": [1, 2, 3]}):
            with self.subTest(body=body), self.assertRaises(ValidationError):
                CorrectionCreate(**body)


if __name__ == "__main__":
    unittest.main()
