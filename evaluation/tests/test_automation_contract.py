"""Auditable metric fixtures, not a benchmark of OCR accuracy."""

import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.request import Request

from evaluation.adapt_robustness import DEFAULT_SOURCE, build_manifest
from evaluation.evaluate import load_manifest
from evaluation.metrics import clustered_proportion, evaluate, summarize
from evaluation.run_inference import request_prediction


def annotated_case():
    truth = {
        "license_number": "00012345",
        "given_names": "ANA MARIA",
        "last_name": "DE LA CRUZ",
        "date_of_birth": "1990-05-25",
        "expiration_date": "2033-10-01",
    }
    sample = {
        "id": "metric-case",
        "data_category": "synthetic",
        "jurisdiction": "CA",
        "layout_id": "invented-v1",
        "split": "development",
        "subject_group": "invented-person",
        "readability": "readable",
        "quality_group": "sharp",
        "prediction_path": "prediction.json",
        "expected": {
            "fields": truth,
            "given_name_field": "given_names",
            "issuing_jurisdiction": "CA",
            "document_type": "US_DRIVER_LICENSE",
            "field_visibility": {name: "readable" for name in (*truth, "issuing_jurisdiction")},
        },
    }
    prediction = {
        "status": "completed",
        "requires_review": False,
        "document_type": "US_DRIVER_LICENSE",
        "issuing_jurisdiction": {"code": "CA", "source": "ocr"},
        "fields": {name: {"value": value, "status": "extracted", "source": "ocr"} for name, value in truth.items()},
    }
    return sample, prediction


class AutomationContractTests(unittest.TestCase):
    def test_readable_review_partial_and_timeout_remain_in_automation_denominator(self):
        good = annotated_case()
        review = copy.deepcopy(good)
        review[1].update(status="needs_review", requires_review=True)
        wrong = copy.deepcopy(good)
        wrong[1]["fields"]["given_names"].update(value="WRONG", confidence=0.99)
        partial = copy.deepcopy(review)
        partial[1]["fields"]["given_names"].update(value=None, status="missing")
        error = copy.deepcopy(review)
        error[1].update(status="error", fields={}, error_status=504)
        timed_out = copy.deepcopy(review)
        timed_out[1]["processing"] = {"deadline_exceeded": True, "duration_ms": 10000}
        unscorable = copy.deepcopy(good)
        del unscorable[0]["expected"]["field_visibility"]["given_names"]
        unreadable = copy.deepcopy(error)
        unreadable[0]["readability"] = "unreadable"
        result = summarize([good, review, wrong, partial, error, timed_out, unscorable, unreadable])
        critical = result["critical_document"]
        self.assertEqual(critical["readable_document_count"], 7)
        self.assertEqual(critical["incomplete_annotation_count"], 1)
        # A partial timeout can preserve correct strings; it still never becomes
        # an automatic success or an accepted document.
        self.assertEqual(critical["exact_match"]["value"], 3 / 7)
        self.assertEqual(critical["automatic_accuracy"]["value"], 1 / 7)
        self.assertEqual(critical["automatic_acceptance_precision"]["value"], 1 / 3)
        self.assertEqual(critical["unscorable_automatic_acceptance_count"], 1)
        self.assertEqual(result["automatic_acceptance_coverage"]["value"], 3 / 8)
        self.assertEqual(result["outcome_rates"]["partial_document"]["numerator"], 1)
        self.assertEqual(result["outcome_rates"]["empty_document"]["numerator"], 2)
        self.assertEqual(result["outcome_rates"]["timeout"]["numerator"], 3)
        self.assertEqual(result["outcome_rates"]["failure"]["numerator"], 3)
        self.assertEqual(result["high_confidence_automatic_field_error"]["value"], 1)

    def test_issuing_state_is_critical_expiry_is_additional_and_full_name_cannot_fill_given_slot(self):
        sample, prediction = annotated_case()
        prediction["fields"]["expiration_date"]["value"] = "2030-01-01"
        self.assertEqual(summarize([(sample, prediction)])["critical_document"]["exact_match"]["value"], 1)
        prediction["issuing_jurisdiction"]["code"] = "TX"
        self.assertEqual(summarize([(sample, prediction)])["critical_document"]["exact_match"]["value"], 0)
        prediction["issuing_jurisdiction"]["code"] = "CA"
        prediction["fields"]["full_name"] = {"value": "ANA MARIA DE LA CRUZ", "status": "extracted"}
        prediction["fields"]["given_names"] = {"value": None, "status": "missing"}
        self.assertEqual(summarize([(sample, prediction)])["critical_document"]["exact_match"]["value"], 0)

    def test_name_contract_is_selected_from_annotation_and_field_review_blocks_automation(self):
        sample, prediction = annotated_case()
        sample["expected"]["fields"]["first_name"] = "ANA"
        sample["expected"]["field_visibility"]["first_name"] = "readable"
        sample["expected"]["given_name_field"] = "first_name"
        # Matching given_names must not conceal a missing explicitly scored first_name.
        self.assertEqual(summarize([(sample, prediction)])["critical_document"]["exact_match"]["value"], 0)
        prediction["fields"]["first_name"] = {"value": "ANA", "status": "needs_review"}
        result = summarize([(sample, prediction)])
        self.assertEqual(result["critical_document"]["exact_match"]["value"], 1)
        self.assertEqual(result["critical_document"]["automatic_accuracy"]["value"], 0)
        self.assertEqual(result["outcome_rates"]["inconsistent_automatic_acceptance_count"], 1)

    def test_unprinted_fields_are_not_empty_failures_and_unannotated_cases_cannot_claim_target(self):
        sample, prediction = annotated_case()
        sample["expected"]["fields"]["middle_name"] = None
        sample["expected"]["field_visibility"]["middle_name"] = "not_printed"
        prediction["fields"]["middle_name"] = {"value": None, "status": "missing"}
        result = summarize([(sample, prediction)])
        self.assertEqual(result["outcome_rates"]["empty_printed_fields"]["denominator"], 5)
        self.assertEqual(result["outcome_rates"]["empty_printed_fields"]["numerator"], 0)
        del sample["readability"]
        result = summarize([(sample, prediction)])
        self.assertIsNone(result["critical_document"]["automatic_accuracy"]["value"])
        self.assertEqual(result["critical_document"]["unannotated_readability_count"], 1)

    def test_p99_client_and_stages_and_declared_cold_warm_groups(self):
        rows = []
        for duration, phase in ((100, "cold"), (200, "warm"), (1000, "warm")):
            sample, prediction = annotated_case()
            prediction["processing"] = {
                "duration_ms": duration,
                "client_duration_ms": duration + 50,
                "stage_timings_ms": {"ocr": duration - 10},
                "execution_phase": phase,
                "extraction_assessment": {"recapture_recommended": True},
            }
            rows.append((sample, prediction))
        partition = evaluate(rows)["partitions"]["synthetic"]
        aggregate = partition["aggregate"]
        self.assertEqual(aggregate["latency_ms"]["p99"], 984)
        self.assertEqual(aggregate["client_latency_ms"]["p99"], 1034)
        self.assertEqual(aggregate["stage_latency_ms"]["ocr"]["p99"], 974)
        self.assertEqual(aggregate["outcome_rates"]["recapture"]["value"], 1)
        self.assertEqual(aggregate["critical_document"]["automatic_accuracy"]["value"], 0)
        self.assertEqual(partition["by_execution_phase"]["cold"]["sample_count"], 1)
        self.assertEqual(partition["by_split"]["development"]["sample_count"], 3)

    def test_repeated_captures_do_not_become_independent_subject_confidence(self):
        result = clustered_proportion([("person-a", True)] * 100 + [("person-b", False)] * 100)
        self.assertEqual(result["independent_subject_group_count"], 2)
        self.assertEqual(result["ci95"], [0, 1])
        self.assertGreater(result["wilson_ci95_descriptive"][0], 0.4)
        # One subject or missing subject annotations cannot establish this CI.
        self.assertIsNone(clustered_proportion([("person-a", True)] * 100)["ci95"])
        self.assertIsNone(clustered_proportion([("person-a", True), (None, False)])["ci95"])
        self.assertIsNone(clustered_proportion([("person-a", True), ("person-b", True)])["ci95"])

    def test_real_samples_require_subject_and_split_and_visibility_must_be_consistent(self):
        sample, _ = annotated_case()
        sample.update(data_category="authorized_real", source_authorization="internal-consent-reference")
        for field in ("split", "subject_group"):
            invalid = copy.deepcopy(sample)
            del invalid[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load_sample(invalid)
        self.load_sample(sample)
        sample["expected"]["field_visibility"]["given_names"] = "not_printed"
        with self.assertRaises(ValueError):
            self.load_sample(sample)

    def load_sample(self, sample):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps({"schema_version": "1.0", "samples": [sample]}))
            return load_manifest(path)


class InferenceOutcomeTests(unittest.TestCase):
    def test_timeout_http_error_and_invalid_response_are_retained_as_distinct_outcomes(self):
        request = Request("http://127.0.0.1/test")
        for error, code in (
            (TimeoutError(), "timeout"),
            (URLError(TimeoutError()), "timeout"),
            (URLError("connection refused"), "transport_failure"),
            (HTTPError(request.full_url, 504, "timeout", {}, None), 504),
        ):
            opener = Mock()
            opener.open.side_effect = error
            result = request_prediction(opener, request, 10)
            self.assertEqual(result["error_status"], code)
            self.assertTrue(result["requires_review"])
            self.assertIn("client_duration_ms", result["processing"])
        for body in (b"not JSON", b"[]", b'{"status":"completed","fields":{}}'):
            opener = Mock()
            opener.open.return_value.__enter__ = Mock(return_value=io.BytesIO(body))
            opener.open.return_value.__exit__ = Mock(return_value=False)
            self.assertEqual(request_prediction(opener, request, 10)["error_status"], "invalid_response")


class RobustnessAdapterTests(unittest.TestCase):
    def test_authored_variants_remain_development_groups_and_full_name_is_not_split(self):
        manifest = build_manifest(DEFAULT_SOURCE, Path("/private/tmp/metric-only-predictions"))
        samples = manifest["samples"]
        self.assertEqual(len(samples), 24)
        groups = {sample["subject_group"] for sample in samples}
        self.assertEqual(len(groups), 6)
        self.assertEqual({sample["split"] for sample in samples}, {"development"})
        self.assertEqual({sample["data_category"] for sample in samples}, {"synthetic"})
        for group in groups:
            self.assertEqual(sum(sample["subject_group"] == group for sample in samples), 4)
        rows = []
        for sample in samples:
            expected = sample["expected"]
            if "full_name" in expected["fields"]:
                self.assertNotIn("first_name", expected["fields"])
                self.assertNotIn("last_name", expected["field_visibility"])
            # Perfect annotated strings in a metric test still require review.
            rows.append(
                (
                    sample,
                    {
                        "status": "needs_review",
                        "requires_review": True,
                        "document_type": expected["document_type"],
                        "issuing_jurisdiction": {"code": expected["issuing_jurisdiction"]},
                        "fields": {
                            name: {"value": value, "status": "extracted"} for name, value in expected["fields"].items()
                        },
                    },
                )
            )
        result = summarize(rows)["critical_document"]
        self.assertEqual(result["complete_annotation_count"], 20)
        self.assertEqual(result["incomplete_annotation_count"], 4)
        self.assertEqual(result["exact_match"]["value"], 20 / 24)
        self.assertEqual(result["automatic_accuracy"]["value"], 0)


if __name__ == "__main__":
    unittest.main()
