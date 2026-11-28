"""Meaningful counterexamples for the declared address-inclusive benchmark."""

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evaluation.compare_full_scope import compare_saved_runs
from evaluation.dataset import DatasetValidationError, load_dataset
from evaluation.full_scope import (
    BASE_REQUIRED_FIELDS,
    assess_full_document,
    holdout_provenance,
    normalized_value,
    score_saved_run,
    summarize_full_scope,
    summarize_partitions,
    validate_full_document_contract,
)
from evaluation.prepare_full_scope_robustness import build_full_scope_registry


def fixture(key="one"):
    truth = {
        "license_number": "00001234",
        "given_names": "LÉA INÈS",
        "last_name": "D'ANGELO-SMITH",
        "date_of_birth": "1986-02-19",
        "expiration_date": "2032-02-19",
        "street_address": "001 MAIN ST",
        "city": "SAINT LOUIS",
        "state": "MO",
        "zip_code": "01234-0056",
    }
    sample = {
        "id": key,
        "card_group": key,
        "issuing_state": "MO",
        "layout_id": "authored-layout-1",
        "source_kind": "synthetic",
        "conditions": ["clear"],
        "image_path": key + ".png",
        "image_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "split": "development",
        "readability": "readable",
        "annotation": {"status": "authored", "author": "fixture-author", "reviewers": []},
        "authorization": {
            "status": "approved",
            "reference": "test-only",
            "source": "authored",
            "license": "test-only",
            "evaluation_permitted": True,
            "training_permitted": False,
        },
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "MO",
            "fields": truth,
            "given_name_field": "given_names",
            "field_visibility": {field: "readable" for field in (*truth, "issuing_jurisdiction")},
            "transcriptions": {
                **truth,
                "date_of_birth": "02/19/1986",
                "expiration_date": "02/19/2032",
                "issuing_jurisdiction": "MO",
            },
            "full_document_contract": {
                "required_fields": list(BASE_REQUIRED_FIELDS),
                "evaluation_mode": "FRONT_ONLY",
                "all_readable_fields_required": True,
                "forbid_unprinted_values": True,
            },
        },
    }
    prediction = {
        "status": "completed",
        "document_type": "US_DRIVER_LICENSE",
        "requires_review": False,
        "issuing_jurisdiction": {"code": "MO", "raw_value": "MO", "status": "accepted"},
        "fields": {
            field: {
                "value": value,
                "raw_value": sample["expected"]["transcriptions"][field],
                "status": "accepted",
                "source": "ocr",
            }
            for field, value in truth.items()
        },
        "processing": {"duration_ms": 1200, "ocr_candidate_count": 2, "stage_timings_ms": {"ocr": 900}},
    }
    return sample, prediction


class FullScopeTests(unittest.TestCase):
    def test_expanded_original_authored_images_have_216_printed_values_without_invented_components(self):
        root = Path(__file__).resolve().parents[2]
        registry = build_full_scope_registry(root / "evaluation/datasets/robustness.dataset.json")
        self.assertEqual(len(registry["samples"]), 24)
        printed = sum(
            state == "readable"
            for row in registry["samples"]
            for key, state in row["expected"]["field_visibility"].items()
            if key != "issuing_jurisdiction"
        )
        self.assertEqual(printed, 216)
        for row in registry["samples"]:
            expected = row["expected"]
            self.assertEqual(expected["fields"]["state"], "OR")
            self.assertEqual(expected["fields"]["zip_code"], "97035")
            if row["layout_id"] == "full_name_rows":
                self.assertNotIn("given_name_field", expected)
                self.assertEqual(expected["field_visibility"]["first_name"], "out_of_scope")
                self.assertFalse(
                    assess_full_document(row, {"status": "needs_review", "fields": {}})["annotation_complete"]
                )

    def test_correct_names_wrong_address_fails_complete_document_and_auto_precision(self):
        sample, prediction = fixture()
        prediction["fields"]["city"]["value"] = "KANSAS CITY"
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["per_field"]["given_names"]["canonical_exact_match"]["value"], 1)
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 0)
        self.assertEqual(report["complete_document"]["automatic_accuracy"]["value"], 0)
        self.assertEqual(report["automatic_acceptance_coverage"]["value"], 1)
        self.assertEqual(report["automatic_acceptance_precision"]["value"], 0)
        self.assertEqual(report["dangerous_errors"]["accepted_proven_wrong_document_count"], 1)
        self.assertEqual(report["dangerous_errors"]["accepted_wrong_field_count"], 1)

    def test_additional_readable_unit_and_issue_date_are_required(self):
        sample, prediction = fixture()
        for field, truth in (("address_line_2", "APT 05-B"), ("issue_date", "2025-03-17")):
            with self.subTest(field=field):
                trial = copy.deepcopy(sample)
                trial["expected"]["fields"][field] = truth
                trial["expected"]["field_visibility"][field] = "readable"
                result = assess_full_document(trial, prediction)
                self.assertTrue(result["annotation_complete"])
                self.assertFalse(result["canonical_exact"])

    def test_missing_annotations_cannot_be_correct_nulls_and_full_name_is_not_given_name(self):
        sample, prediction = fixture()
        del sample["expected"]["fields"]["given_names"]
        del sample["expected"]["field_visibility"]["given_names"]
        del sample["expected"]["transcriptions"]["given_names"]
        del prediction["fields"]["given_names"]
        sample["expected"]["fields"]["full_name"] = "LÉA INÈS D'ANGELO-SMITH"
        sample["expected"]["field_visibility"]["full_name"] = "readable"
        prediction["fields"]["full_name"] = {"value": "LÉA INÈS D'ANGELO-SMITH"}
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["annotation_complete_count"], 0)
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 0)
        self.assertEqual(report["dangerous_errors"]["accepted_unproven_document_count"], 1)

    def test_not_printed_hallucination_is_separate_from_out_of_scope_and_cropped(self):
        sample, prediction = fixture()
        for field, visibility in (("middle_name", "not_printed"), ("eye_color", "out_of_scope"), ("height", "cropped")):
            sample["expected"]["fields"][field] = None
            sample["expected"]["field_visibility"][field] = visibility
        sample["expected"]["visibility_reasons"] = {
            "eye_color": "Not part of this evaluation",
            "height": "Lower edge absent",
        }
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 1)
        for field in ("middle_name", "eye_color", "height"):
            self.assertIsNone(report["per_field"][field]["canonical_exact_match"]["value"])
        prediction["fields"]["middle_name"] = {"value": "MARIE"}
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 0)
        self.assertEqual(report["dangerous_errors"]["not_printed_hallucination_count"], 1)

    def test_out_of_scope_required_address_is_incomplete_not_a_success(self):
        sample, prediction = fixture()
        sample["expected"]["fields"]["zip_code"] = None
        sample["expected"]["field_visibility"]["zip_code"] = "out_of_scope"
        sample["expected"]["transcriptions"].pop("zip_code")
        sample["expected"]["visibility_reasons"] = {"zip_code": "Not annotated in historical truth"}
        prediction["fields"].pop("zip_code")
        result = assess_full_document(sample, prediction)
        self.assertFalse(result["annotation_complete"])
        self.assertFalse(result["canonical_exact"])
        self.assertIn("zip_code", result["incomplete_annotation_fields"])

    def test_strict_transcription_and_canonical_and_safe_normalized_are_distinct(self):
        sample, prediction = fixture()
        prediction["fields"]["street_address"]["value"] = "001  MAIN ST"
        prediction["fields"]["street_address"]["raw_value"] = "001  MAIN ST"
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 0)
        self.assertEqual(report["complete_document"]["normalized_match"]["value"], 1)
        self.assertEqual(report["complete_document"]["strict_transcription_match"]["value"], 0)
        self.assertNotEqual(normalized_value("license_number", "00001234"), normalized_value("license_number", "1234"))
        self.assertNotEqual(normalized_value("zip_code", "01234-0056"), normalized_value("zip_code", "012340056"))
        self.assertNotEqual(normalized_value("given_names", "LÉA INÈS"), normalized_value("given_names", "LEA INES"))
        self.assertNotEqual(
            normalized_value("last_name", "D'ANGELO-SMITH"), normalized_value("last_name", "DANGELO SMITH")
        )
        self.assertEqual(normalized_value("date_of_birth", "02/19/1986"), "1986-02-19")

    def test_raw_unavailable_is_unscorable_never_a_favorable_null_match(self):
        sample, prediction = fixture()
        prediction["fields"]["given_names"].pop("raw_value")
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 1)
        self.assertIsNone(report["complete_document"]["strict_transcription_match"]["value"])
        self.assertEqual(report["per_field"]["given_names"]["strict_transcription_missing_raw_count"], 1)
        self.assertEqual(report["per_field"]["given_names"]["strict_transcription_raw_schema_unscorable_count"], 1)

    def test_omitted_readable_output_counts_strict_failure_and_full_cer_wer_deletions(self):
        sample, prediction = fixture()
        prediction["fields"].pop("given_names")
        report = summarize_full_scope([(sample, prediction)])
        field = report["per_field"]["given_names"]
        self.assertEqual(field["strict_transcription_match"]["denominator"], 1)
        self.assertEqual(field["strict_transcription_match"]["numerator"], 0)
        self.assertEqual(field["strict_transcription_missing_raw_count"], 1)
        self.assertEqual(field["strict_transcription_raw_schema_unscorable_count"], 0)
        self.assertEqual(field["strict_transcription_missing_output_failure_count"], 1)
        self.assertEqual(field["transcription_character_error_rate"]["edit_count"], len("LÉA INÈS"))
        self.assertEqual(field["transcription_character_error_rate"]["value"], 1)
        self.assertEqual(field["transcription_word_error_rate"]["edit_count"], 2)
        self.assertEqual(field["transcription_word_error_rate"]["value"], 1)
        self.assertEqual(
            report["printed_field_strict_transcription_match"]["denominator"], len(sample["expected"]["fields"])
        )
        self.assertEqual(report["complete_document"]["strict_transcription_match"]["denominator"], 1)
        self.assertEqual(report["complete_document"]["strict_transcription_match"]["numerator"], 0)

    def test_auto_acceptance_precision_coverage_and_review_are_different(self):
        a, pa = fixture("a")
        b, pb = fixture("b")
        c, pc = fixture("c")
        pb["fields"]["zip_code"]["value"] = "99999"
        pc["requires_review"] = True
        pc["status"] = "needs_review"
        report = summarize_full_scope([(a, pa), (b, pb), (c, pc)])
        self.assertAlmostEqual(report["automatic_acceptance_coverage"]["value"], 2 / 3)
        self.assertEqual(report["automatic_acceptance_precision"]["value"], 0.5)
        self.assertAlmostEqual(report["outcome_rates"]["review"]["value"], 1 / 3)
        self.assertAlmostEqual(report["complete_document"]["exact_match"]["value"], 2 / 3)
        self.assertAlmostEqual(report["complete_document"]["automatic_accuracy"]["value"], 1 / 3)

    def test_inconsistent_top_level_flag_cannot_hide_field_review(self):
        sample, prediction = fixture()
        prediction["fields"]["city"]["status"] = "needs_review"
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 1)
        self.assertEqual(report["automatic_acceptance_coverage"]["value"], 0)
        self.assertEqual(report["outcome_rates"]["review"]["value"], 1)

    def test_swaps_require_both_proven_truth_values(self):
        sample, prediction = fixture()
        prediction["fields"]["given_names"]["value"], prediction["fields"]["last_name"]["value"] = (
            sample["expected"]["fields"]["last_name"],
            sample["expected"]["fields"]["given_names"],
        )
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["dangerous_errors"]["proven_swap_document_count"], 1)
        self.assertEqual(report["dangerous_errors"]["proven_swap_pairs"], {"given_names<->last_name": 1})

    def test_human_corrections_and_back_assistance_do_not_improve_front_only(self):
        sample, prediction = fixture()
        prediction["fields"]["city"]["source"] = "user"
        with self.assertRaisesRegex(ValueError, "Human-corrected"):
            summarize_full_scope([(sample, prediction)])
        prediction["fields"]["city"]["source"] = "ocr"
        prediction["processing"]["barcode_assistance_used"] = True
        report = summarize_full_scope([(sample, prediction)])
        self.assertEqual(report["complete_document"]["exact_match"]["value"], 0)
        self.assertEqual(report["dangerous_errors"]["mode_mismatch_document_count"], 1)

    def test_back_assisted_output_gets_no_field_credit_in_front_only(self):
        sample, prediction = fixture()
        prediction["processing"]["barcode_assistance_used"] = True
        report = summarize_full_scope([(sample, prediction)])
        for metric in (
            "printed_field_canonical_exact_match",
            "printed_field_normalized_match",
            "printed_field_strict_transcription_match",
        ):
            self.assertGreater(report[metric]["denominator"], 0)
            self.assertEqual(report[metric]["numerator"], 0)
        for field in sample["expected"]["field_visibility"]:
            for metric in ("canonical_exact_match", "normalized_match", "strict_transcription_match"):
                self.assertEqual(report["per_field"][field][metric]["numerator"], 0)
            self.assertIsNone(report["per_field"][field]["transcription_character_error_rate"]["value"])

    def test_unreviewed_specimen_and_absent_real_groups_do_not_become_real_accuracy(self):
        sample, prediction = fixture()
        sample["source_kind"] = "official_specimen"
        sample["annotation"] = {"status": "machine_transcribed", "reviewers": []}
        report = summarize_partitions([(sample, prediction)])
        self.assertEqual(report["camera_real"]["run_status"], "not_run")
        self.assertIsNone(report["camera_real"]["full_scope"]["complete_document"]["exact_match"]["value"])
        specimen = report["official_specimen"]["full_scope"]
        self.assertEqual(specimen["annotation_eligible_count"], 0)
        self.assertIsNone(specimen["printed_field_canonical_exact_match"]["value"])

    def test_repeated_captures_are_one_source_group_and_latency_does_not_mean_timeout(self):
        sample, prediction = fixture()
        second = copy.deepcopy(sample)
        second["id"] = "capture-two"
        other = copy.deepcopy(prediction)
        other["processing"]["duration_ms"] = 14000
        report = summarize_full_scope([(sample, prediction), (second, other)])
        self.assertEqual(report["source_card_group_count"], 1)
        self.assertIsNone(report["complete_document"]["exact_match"]["ci95"])
        self.assertEqual(report["outcome_rates"]["timeout"]["value"], 0)
        self.assertEqual(report["latency_ms"]["p95"], 13360)
        other["processing"]["deadline_exceeded"] = True
        self.assertEqual(summarize_full_scope([(second, other)])["outcome_rates"]["timeout"]["value"], 1)

    def test_contract_cannot_silently_omit_address_or_disable_all_readable_fields(self):
        sample, _ = fixture()
        for mutation in ("address", "readable", "given"):
            trial = copy.deepcopy(sample["expected"])
            if mutation == "address":
                trial["full_document_contract"]["required_fields"].remove("city")
            elif mutation == "readable":
                trial["full_document_contract"]["all_readable_fields_required"] = False
            else:
                trial.pop("given_name_field")
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_full_document_contract(trial)

    def test_holdout_requires_explicit_frozen_one_shot_history(self):
        manifest = {
            "evaluation_protocol": {
                "kind": "unseen_layouts",
                "configuration_fingerprint": "frozen",
                "test_layouts_used_for_tuning": False,
                "holdout_use": {
                    "role": "one_shot_holdout",
                    "prior_evaluation_count": 0,
                    "results_used_for_tuning": False,
                },
            }
        }
        self.assertEqual(
            holdout_provenance(manifest, {"source_unchanged_during_run": True})["status"], "declared_one_shot_holdout"
        )
        manifest["evaluation_protocol"]["holdout_use"]["prior_evaluation_count"] = 1
        self.assertEqual(
            holdout_provenance(manifest, {"source_unchanged_during_run": True})["status"],
            "not_proven_independent_holdout",
        )
        manifest["evaluation_protocol"]["holdout_use"]["results_used_for_tuning"] = True
        self.assertEqual(holdout_provenance(manifest)["status"], "historical_regression")

    def test_rescoring_rejects_post_inference_contract_changes_or_missing_records(self):
        sample, prediction = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            manifest_path, records_path, summary_path = (
                path / name for name in ("manifest.json", "records.json", "summary.json")
            )
            (path / sample["image_path"]).write_bytes(sample["id"].encode())
            manifest = {"schema_version": "1.0", "dataset_id": "test", "samples": [sample]}
            manifest_path.write_text(json.dumps(manifest))
            records_path.write_text(
                json.dumps([{"id": sample["id"], "image_sha256": sample["image_sha256"], "actual": prediction}])
            )
            summary = {
                "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "source_sha256": "frozen-source",
                "source_unchanged_during_run": True,
                "input_image_hashes": {sample["id"]: sample["image_sha256"]},
            }
            summary_path.write_text(json.dumps(summary))
            self.assertEqual(score_saved_run(manifest_path, records_path)["input_count"], 1)
            records_path.write_text("[]")
            with self.assertRaisesRegex(ValueError, "every input"):
                score_saved_run(manifest_path, records_path)
            manifest["samples"][0]["expected"]["full_document_contract"]["required_fields"].append("expiration_date")
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "pre-inference"):
                score_saved_run(manifest_path, records_path)

    def test_paired_comparison_counts_improvement_and_rejects_different_input_pairs(self):
        a, pa = fixture("a")
        b, pb = fixture("b")
        old_a = copy.deepcopy(pa)
        old_a["fields"]["city"]["value"] = "WRONG CITY"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            manifest_path = path / "manifest.json"
            for sample in (a, b):
                (path / sample["image_path"]).write_bytes(sample["id"].encode())
            manifest_path.write_text(json.dumps({"schema_version": "1.0", "dataset_id": "paired", "samples": [a, b]}))
            sources = {sample["id"]: sample["image_sha256"] for sample in (a, b)}
            for label, predictions in (("baseline", [old_a, pb]), ("current", [pa, pb])):
                target = path / label
                target.mkdir()
                (target / "records.json").write_text(
                    json.dumps(
                        [
                            {"id": sample["id"], "image_sha256": sample["image_sha256"], "actual": prediction}
                            for sample, prediction in zip((a, b), predictions)
                        ]
                    )
                )
                (target / "summary.json").write_text(
                    json.dumps(
                        {
                            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                            "source_sha256": label,
                            "source_unchanged_during_run": True,
                            "input_image_hashes": sources,
                        }
                    )
                )
            baseline, current = path / "baseline/records.json", path / "current/records.json"
            report = compare_saved_runs(manifest_path, baseline, current)
            changes = report["partitions"]["synthetic"]["changes"]
            self.assertEqual(changes["paired_readable_documents"]["improved"], 1)
            self.assertEqual(changes["paired_readable_documents"]["unchanged_correct"], 1)
            self.assertEqual(changes["complete_document_canonical_exact"]["percentage_point_change"], 50)
            self.assertNotIn("WRONG CITY", json.dumps(report))
            # Both runs can be internally complete yet differ in their selected
            # inputs. A paired comparison must reject that favorable selection.
            current.write_text(json.dumps([{"id": a["id"], "image_sha256": a["image_sha256"], "actual": pa}]))
            summary_path = current.with_name("summary.json")
            summary = json.loads(summary_path.read_text())
            summary["input_image_hashes"].pop(b["id"])
            summary_path.write_text(json.dumps(summary))
            with self.assertRaisesRegex(ValueError, "exact same source image IDs"):
                compare_saved_runs(manifest_path, baseline, current)

    def test_visibility_reason_and_contract_are_validated_before_inference(self):
        sample, _ = fixture()
        sample["expected"]["fields"]["height"] = None
        sample["expected"]["field_visibility"]["height"] = "cropped"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"

            def load():
                path.write_text(json.dumps({"schema_version": "1.0", "dataset_id": "test", "samples": [sample]}))
                return load_dataset(path, check_files=False)

            with self.assertRaisesRegex(DatasetValidationError, "explicit reason"):
                load()
            sample["expected"]["visibility_reasons"] = {"height": "Lower edge cropped"}
            load()
            sample["expected"]["full_document_contract"]["required_fields"].remove("zip_code")
            with self.assertRaisesRegex(DatasetValidationError, "street, city, state and ZIP"):
                load()


if __name__ == "__main__":
    unittest.main()
