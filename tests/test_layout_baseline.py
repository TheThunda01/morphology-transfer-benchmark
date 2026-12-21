import unittest
from unittest.mock import patch

from morphology.layout_baseline import ROOT, evaluate, layout_features, read_rows


class LayoutBaselineTests(unittest.TestCase):
    def test_features_exclude_identity_and_annotation(self):
        row = {"plate_maps": "p1|p2", "well_positions": "B04", "group": "secret", "moa": "label"}
        self.assertEqual(layout_features(row),
                         {"plate_maps/p1": 1, "plate_maps/p2": 1, "well_positions/B04": 1})

    def test_missing_training_group_is_detected_before_fitting(self):
        def omit_one(directory, filename):
            rows = read_rows(directory, filename)
            if filename == "split_manifest.csv":
                rows.remove(next(row for row in rows if row["split"] == "train"))
            return rows

        with patch("morphology.layout_baseline.read_rows", side_effect=omit_one):
            with self.assertRaisesRegex(ValueError, "eligible groups"):
                evaluate(ROOT / "results")

    def test_unknown_reference_prediction_is_rejected(self):
        def misspell_label(directory, filename):
            rows = read_rows(directory, filename)
            if filename == "test_predictions.csv":
                rows[0]["predicted"] = "unknown"
            return rows

        with patch("morphology.layout_baseline.read_rows", side_effect=misspell_label):
            with self.assertRaisesRegex(ValueError, "prediction outside"):
                evaluate(ROOT / "results")

    def test_pinned_comparison_uses_the_same_denominators(self):
        report = evaluate(ROOT / "results")
        self.assertEqual(report["train_groups"], 48)
        self.assertEqual(report["test_groups"], 14)
        self.assertEqual(sum(report["class_support_test"].values()), 14)
        self.assertEqual(report["test_groups_with_a_training_map"], 13)
        self.assertEqual(report["scores"]["logistic"]["correct"], 7)
        self.assertEqual(report["scores"]["layout_only"]["correct"], 1)
        self.assertEqual(report["scores"]["random_forest"]["correct"], 8)
        self.assertAlmostEqual(report["scores"]["layout_only"]["macro_f1"], 2 / 21)
