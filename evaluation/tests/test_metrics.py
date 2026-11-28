import json
import tempfile
import unittest
from pathlib import Path

from evaluation.evaluate import load_manifest, run
from evaluation.metrics import edit_distance, evaluate, proportion, summarize

FIXTURE = Path(__file__).parents[1] / "fixtures" / "manifest.json"


class MetricsTests(unittest.TestCase):
    def test_given_names_satisfies_name_slot_without_credit_for_unprinted_first_name(self):
        fields = {
            "license_number": "00012345",
            "first_name": None,
            "given_names": "JOHN DOE",
            "last_name": "SAMPLE",
            "date_of_birth": "1990-05-25",
            "expiration_date": "2033-10-01",
        }
        sample = {"expected": {"fields": fields}}
        predicted = {
            "fields": {
                key: {"value": value, "status": "extracted" if value else "missing"} for key, value in fields.items()
            },
            "requires_review": True,
        }
        predicted["fields"]["given_names"]["value"] = "WRONG"
        result = summarize([(sample, predicted)])
        self.assertEqual(result["critical_field_exact_match"]["denominator"], 5)
        self.assertEqual(result["critical_visible_field_exact_match"]["denominator"], 5)
        self.assertEqual(result["critical_visible_field_exact_match"]["value"], 0.8)

    def test_distance_handles_insertions_deletions_substitutions_and_words(self):
        self.assertEqual(edit_distance("kitten", "sitting"), 3)
        self.assertEqual(edit_distance([], ["new"]), 1)
        self.assertEqual(edit_distance(["NOT", "VALID"], ["NOT", "VAL1D"]), 1)

    def test_zero_evidence_does_not_report_perfect_accuracy(self):
        self.assertIsNone(proportion(0, 0)["value"])
        report = summarize([])
        self.assertIsNone(report["full_document_exact_match"]["value"])
        self.assertIsNone(report["latency_ms"]["p95"])
        self.assertIsNone(report["confidence_assessment"]["ece_10_bins"])

    def test_wilson_interval_is_not_certain_after_one_success(self):
        interval = proportion(1, 1)["ci95"]
        self.assertAlmostEqual(interval[0], 0.2065493144)
        self.assertAlmostEqual(interval[1], 1)

    def test_known_fixture_detects_false_acceptance_and_missing_values(self):
        report = run(FIXTURE)
        synthetic = report["partitions"]["synthetic"]["aggregate"]
        self.assertEqual(synthetic["sample_count"], 3)
        self.assertEqual(synthetic["field_exact_match"]["license_number"]["numerator"], 1)
        self.assertEqual(synthetic["critical_field_exact_match"]["value"], 4 / 6)
        self.assertEqual(synthetic["critical_visible_field_exact_match"]["value"], 3 / 5)
        self.assertEqual(synthetic["full_document_exact_match"]["numerator"], 1)
        self.assertEqual(synthetic["jurisdiction_exact_match"]["numerator"], 2)
        self.assertEqual(synthetic["incorrect_value_acceptance"]["value"], 1)
        self.assertEqual(synthetic["incorrect_value_acceptance"]["denominator"], 2)
        self.assertEqual(synthetic["missing_field_detection"]["value"], 0.75)
        self.assertEqual(synthetic["automatic_document_error_rate"]["value"], 0.5)
        self.assertEqual(synthetic["cer"]["edits"], 1)
        self.assertEqual(synthetic["wer"]["edits"], 1)
        self.assertEqual(synthetic["latency_ms"]["p95"], 290)
        self.assertIsNone(synthetic["resources"]["cpu_time_ms_mean"])
        self.assertEqual(report["partitions"]["authorized_real"]["aggregate"]["sample_count"], 0)

    def test_report_does_not_expose_prediction_values_or_source_paths(self):
        serialized = json.dumps(run(FIXTURE))
        for sensitive in ("00001234", "1990-01-02", "INVENTED", "predictions/exact.json", "SYNTHETIC SAMPLE"):
            self.assertNotIn(sensitive, serialized)

    def test_api_error_counts_against_document_accuracy(self):
        sample = {
            "data_category": "synthetic",
            "jurisdiction": "CA",
            "layout_id": "test",
            "expected": {"fields": {"license_number": None}, "issuing_jurisdiction": None},
        }
        result = evaluate([(sample, {"status": "error"})])["partitions"]["synthetic"]["aggregate"]
        self.assertEqual(result["failure_rate"]["value"], 1)
        self.assertEqual(result["field_exact_match"]["license_number"]["value"], 0)
        self.assertEqual(result["missing_field_detection"]["value"], 0)
        self.assertEqual(result["jurisdiction_exact_match"]["value"], 0)
        self.assertEqual(result["full_document_exact_match"]["value"], 0)
        self.assertEqual(result["manual_review_rate"]["value"], 1)

    def test_manifest_rejects_missing_authorization_duplicate_ids_and_subject_leak(self):
        original = json.loads(FIXTURE.read_text())
        for mutate in (
            lambda item: item["samples"][0].update(data_category="authorized_real"),
            lambda item: item["samples"][1].update(id=item["samples"][0]["id"]),
            lambda item: item["samples"][1].update(subject_group=item["samples"][0]["subject_group"], split="train"),
        ):
            changed = json.loads(json.dumps(original))
            mutate(changed)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "manifest.json"
                path.write_text(json.dumps(changed))
                with self.assertRaises(ValueError):
                    load_manifest(path)

    def test_wrong_document_type_cannot_become_full_document_success(self):
        sample = {
            "data_category": "synthetic",
            "jurisdiction": "UNKNOWN",
            "layout_id": "negative",
            "expected": {"fields": {"license_number": None}, "issuing_jurisdiction": None, "document_type": "UNKNOWN"},
        }
        prediction = {
            "status": "needs_review",
            "document_type": "US_DRIVER_LICENSE",
            "fields": {"license_number": {"value": None, "status": "missing"}},
            "requires_review": True,
        }
        result = evaluate([(sample, prediction)])["partitions"]["synthetic"]["aggregate"]
        self.assertEqual(result["field_exact_match"]["license_number"]["value"], 1)
        self.assertEqual(result["document_type_exact_match"]["value"], 0)
        self.assertEqual(result["full_document_exact_match"]["value"], 0)


if __name__ == "__main__":
    unittest.main()
