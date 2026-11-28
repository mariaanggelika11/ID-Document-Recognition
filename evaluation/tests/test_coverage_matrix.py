"""Coverage claims require provenance, actual image results, and independent scope."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evaluation.coverage_matrix import (
    ROOT,
    _orientation_metadata,
    build_matrix,
    protect_output_paths,
    registered_states,
    write_outputs,
)
from evaluation.diagnose import fingerprint


def sample(key="sample-1", group="card-1", state="WA", kind="synthetic"):
    fields = {
        "license_number": "0001234",
        "given_names": "TEST GIVEN",
        "last_name": "TEST FAMILY",
        "date_of_birth": "1987-05-12",
        "expiration_date": "2030-05-12",
        "street_address": "001 TEST STREET",
        "city": "TEST CITY",
        "state": "OR",
        "zip_code": "00123-0456",
    }
    annotation = {"status": "authored", "author": "test-author", "reviewers": []}
    if kind != "synthetic":
        annotation = {
            "status": "human_verified",
            "reviewers": ["reviewer-1"],
            "reviewed_at": "2026-11-28",
        }
    return {
        "id": key,
        "card_group": group,
        "issuing_state": state,
        "layout_id": "authored-layout-1",
        "source_kind": kind,
        "conditions": ["clear"],
        "split": "development",
        "readability": "readable",
        "image_path": key + ".bin",
        "image_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "annotation": annotation,
        "authorization": {
            "status": "approved",
            "reference": "opaque-test-permission",
            "source": "unit-test-authored",
            "license": "test-only",
            "evaluation_permitted": True,
        },
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": state,
            "given_name_field": "given_names",
            "fields": fields,
            "field_visibility": {
                **{field: "readable" for field in fields},
                "issuing_jurisdiction": "readable",
            },
            "full_document_contract": {
                "required_fields": [
                    "license_number",
                    "$given_name",
                    "last_name",
                    "date_of_birth",
                    "issuing_jurisdiction",
                    "street_address",
                    "city",
                    "state",
                    "zip_code",
                    "expiration_date",
                ],
                "evaluation_mode": "FRONT_ONLY",
                "all_readable_fields_required": True,
                "forbid_unprinted_values": True,
            },
        },
    }


def prediction(row):
    return {
        "status": "needs_review",
        "requires_review": True,
        "document_type": "US_DRIVER_LICENSE",
        "issuing_jurisdiction": {"code": row["issuing_state"]},
        "fields": {name: {"value": value, "raw_value": value} for name, value in row["expected"]["fields"].items()},
        "processing": {
            "duration_ms": 120.0,
            "evaluation_mode": "FRONT_ONLY",
            "ocr_inference_count": 1,
        },
    }


class CoverageEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.app = ROOT / "backend"
        self.source_hash = fingerprint(self.app)

    def manifest(self, rows, name="manifest.json"):
        path = self.root / name
        path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "dataset_id": "coverage-test",
                    "samples": rows,
                }
            )
        )
        for row in rows:
            (self.root / row["image_path"]).write_bytes(row["id"].encode())
        return path

    def evidence_run(
        self,
        manifest,
        rows,
        *,
        label="current",
        role="current",
        source=None,
        mock=False,
        exploratory=False,
        corrupt_image=False,
        actuals=None,
        config=None,
    ):
        output = self.root / label
        output.mkdir(exist_ok=True)
        summary = {
            "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "source_sha256": self.source_hash if source is None else source,
            "source_unchanged_during_run": True,
            "route_mocks": mock,
            "exploratory_unscored": exploratory,
            "input_image_hashes": {row["id"]: row["image_sha256"] for row in rows},
            "configuration": config or {"model": "unit-test-only"},
        }
        records = [
            {
                "id": row["id"],
                "image_sha256": "0" * 64 if corrupt_image else row["image_sha256"],
                "actual": actuals[index] if actuals else prediction(row),
            }
            for index, row in enumerate(rows)
        ]
        (output / "summary.json").write_text(json.dumps(summary))
        (output / "records.json").write_text(json.dumps(records))
        return {
            "label": label,
            "role": role,
            "manifest": str(manifest),
            "results_dir": str(output),
        }

    def matrix(self, manifests, runs=(), **kwargs):
        return build_matrix(
            {"manifests": [str(path) for path in manifests], "runs": list(runs)},
            base_dir=self.root,
            app_root=self.app,
            **kwargs,
        )

    @staticmethod
    def state(matrix, code="WA"):
        return next(row for row in matrix["jurisdictions"] if row["code"] == code)

    def test_exactly_51_and_washington_dc_never_alias(self):
        matrix = self.matrix([])
        self.assertEqual(len(matrix["jurisdictions"]), 51)
        self.assertEqual(registered_states(self.app)["WA"], "Washington")
        self.assertEqual(self.state(matrix, "DC")["name"], "District of Columbia")
        self.assertTrue(all(row["registered"] for row in matrix["jurisdictions"]))
        self.assertTrue(all(row["status"] == "NOT_TESTED" for row in matrix["jurisdictions"]))

    def test_inventory_alone_and_parser_registration_cannot_count_as_ocr(self):
        manifest = self.manifest([sample()])
        row = self.state(self.matrix([manifest]))
        self.assertEqual(row["status"], "SYNTHETIC_ONLY")
        self.assertFalse(row["tested"]["current_actual_ocr"])
        self.assertIsNone(row["current_metrics_by_source_kind"]["synthetic"])
        self.assertEqual(row["designs"], ["unknown"])
        self.assertFalse(row["validated"]["for_stated_scope"])

    def test_augmented_images_count_once_per_card_not_independent_cards(self):
        first, second = sample(), sample("sample-2", "card-1")
        second["conditions"] = ["rotated"]
        matrix = self.matrix([self.manifest([first, second])])
        self.assertEqual(matrix["counts"]["image_count"], 2)
        self.assertEqual(matrix["counts"]["unique_card_count"], 1)
        self.assertEqual(matrix["counts"]["real_unique_cards"], 0)
        public = matrix["sanitized_dataset_manifest"]
        self.assertEqual(len(public["samples"]), 2)
        self.assertEqual(len({item["card_group_alias"] for item in public["samples"]}), 1)
        self.assertIn("given_names", public["samples"][0]["readable_field_names"])
        self.assertNotIn("card-1", json.dumps(public))

    def test_hash_bound_actual_scored_but_perfect_synthetic_never_validated(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows)])
        row = self.state(matrix)
        metrics = row["current_metrics_by_source_kind"]["synthetic"]
        self.assertEqual(metrics["printed_field_canonical_exact_match"]["value"], 1)
        self.assertEqual(metrics["complete_document"]["exact_match"]["value"], 1)
        self.assertEqual(metrics["automatic_acceptance_coverage"]["value"], 0)
        self.assertTrue(row["tested"]["current_actual_ocr"])
        self.assertFalse(row["validated"]["for_stated_scope"])
        self.assertEqual(matrix["summary"]["validated_jurisdictions"], 0)

    def test_wrong_address_fails_document_while_identity_fields_match(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        actual = prediction(rows[0])
        actual["fields"]["city"]["value"] = "WRONG CITY"
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows, actuals=[actual])])
        row = self.state(matrix)
        self.assertEqual(
            row["current_metrics_by_source_kind"]["synthetic"]["complete_document"]["exact_match"]["value"],
            0,
        )
        self.assertIn("city", row["problem_fields"])

    def test_old_five_slot_annotation_does_not_get_full_document_credit(self):
        rows = [sample()]
        del rows[0]["expected"]["full_document_contract"]
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows)])
        complete = self.state(matrix)["current_metrics_by_source_kind"]["synthetic"]["complete_document"]
        self.assertEqual(complete["contract_missing_count"], 1)
        self.assertNotEqual(complete["exact_match"]["value"], 1)

    def test_mock_or_hash_mismatch_never_counts_as_actual_evidence(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        for kwargs in ({"mock": True}, {"corrupt_image": True}):
            with self.subTest(kwargs=kwargs):
                matrix = self.matrix([manifest], [self.evidence_run(manifest, rows, **kwargs)])
                self.assertFalse(self.state(matrix)["tested"]["current_actual_ocr"])
                self.assertEqual(len(matrix["rejected_records"]), 1)

    def test_manual_and_oracle_results_cannot_become_actual_ocr_success(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        manual = prediction(rows[0])
        manual["human_corrected"] = True
        oracle = prediction(rows[0])
        oracle["processing"]["not_end_to_end_ocr"] = True
        crop = prediction(rows[0])
        crop["diagnostic_only_not_full_image_ocr"] = True
        for actual in (manual, oracle, crop):
            with self.subTest(kind=actual.get("human_corrected")):
                matrix = self.matrix([manifest], [self.evidence_run(manifest, rows, actuals=[actual])])
                self.assertFalse(self.state(matrix)["tested"]["current_actual_ocr"])
                self.assertEqual(len(matrix["rejected_records"]), 1)

    def test_contract_modes_keep_assisted_results_out_of_front_only_metrics(self):
        front = sample()
        assisted = json.loads(json.dumps(front))
        assisted["expected"]["full_document_contract"]["evaluation_mode"] = "FRONT_WITH_BACK_ASSISTANCE"
        front_path = self.manifest([front], "front.json")
        back_path = self.manifest([assisted], "back.json")
        back_prediction = prediction(assisted)
        back_prediction["processing"]["evaluation_mode"] = "FRONT_WITH_BACK_ASSISTANCE"
        back_prediction["processing"]["barcode_assistance_used"] = True
        matrix = self.matrix(
            [front_path, back_path],
            [
                self.evidence_run(front_path, [front], label="front"),
                self.evidence_run(back_path, [assisted], label="assisted", actuals=[back_prediction]),
            ],
        )
        row = self.state(matrix)
        self.assertEqual(matrix["counts"]["image_count"], 1)
        self.assertEqual(row["current_tested_unique_image_count"], 1)
        self.assertEqual(row["current_scored_image_count"], 2)
        self.assertEqual(row["current_metrics_by_source_kind"]["synthetic"]["sample_count"], 1)
        self.assertEqual(
            row["current_metrics_by_evaluation_mode"]["FRONT_WITH_BACK_ASSISTANCE"]["synthetic"]["sample_count"],
            1,
        )
        self.assertEqual(set(row["evaluation_modes"]), {"FRONT_ONLY", "FRONT_WITH_BACK_ASSISTANCE"})
        cells = [cell for cell in matrix["cells"] if cell["code"] == "WA"]
        self.assertEqual(
            {cell["evaluation_mode"] for cell in cells},
            {"FRONT_ONLY", "FRONT_WITH_BACK_ASSISTANCE"},
        )
        self.assertTrue(all(cell["current_tested_image_count"] == 1 for cell in cells))

    def test_conflicting_top_level_mode_is_ineligible_not_silently_front_only(self):
        rows = [sample()]
        rows[0]["evaluation_mode"] = "FRONT_ONLY"
        rows[0]["expected"]["full_document_contract"]["evaluation_mode"] = "FRONT_WITH_BACK_ASSISTANCE"
        manifest = self.manifest(rows)
        row = self.state(self.matrix([manifest], [self.evidence_run(manifest, rows)]))
        self.assertEqual(row["current_scored_image_count"], 0)
        self.assertIn(
            "conflicting_declared_evaluation_modes",
            row["evidence"][0]["unscored_reasons"],
        )

    def test_changed_pipeline_retains_historical_evidence_without_current_metric(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows, source="0" * 64)])
        row = self.state(matrix)
        self.assertTrue(row["tested"]["historical_actual_ocr"])
        self.assertFalse(row["tested"]["current_actual_ocr"])
        self.assertIsNone(row["current_metrics_by_source_kind"]["synthetic"])
        self.assertEqual(matrix["runs"][0]["classification"], "historical_source_or_configuration")

    def test_draft_specimen_stays_unscored_even_after_successful_inference(self):
        rows = [sample(kind="official_specimen")]
        rows[0]["annotation"] = {"status": "machine_transcribed", "reviewers": []}
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows)])
        row = self.state(matrix)
        self.assertEqual(row["status"], "OFFICIAL_SPECIMEN_ONLY")
        self.assertTrue(row["tested"]["current_actual_ocr"])
        self.assertEqual(row["current_unscored_image_counts"]["official_specimen"], 1)
        self.assertIsNone(row["current_metrics_by_source_kind"]["official_specimen"])
        self.assertEqual(row["counts"]["real_unique_cards"], 0)

    def test_source_partitions_and_real_card_camera_scan_union(self):
        rows = [
            sample("camera", "same-real", kind="camera_real"),
            sample("scan", "same-real", kind="scan_real"),
            sample("synthetic", "fake", kind="synthetic"),
        ]
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows)])
        self.assertEqual(matrix["counts"]["real_unique_cards"], 1)
        self.assertEqual(matrix["counts"]["unique_card_count"], 2)
        self.assertEqual(matrix["summary"]["authorized_real_tested_jurisdictions"], 1)
        partitions = self.state(matrix)["current_metrics_by_source_kind"]
        for kind in ("camera_real", "scan_real", "synthetic"):
            self.assertEqual(partitions[kind]["sample_count"], 1)
        self.assertIsNone(partitions["official_specimen"])

    def test_last_explicit_current_result_wins_without_best_score_selection(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        first = self.evidence_run(manifest, rows, label="earlier")
        wrong = prediction(rows[0])
        wrong["fields"]["given_names"]["value"] = None
        last = self.evidence_run(manifest, rows, label="later", actuals=[wrong])
        row = self.state(self.matrix([manifest], [first, last]))
        self.assertEqual(row["current_scored_image_count"], 1)
        self.assertIn("given_names", row["problem_fields"])
        self.assertEqual(row["evidence"][0]["classification"], "superseded_current_run")

    def test_candidate_never_silently_enters_current_production_metrics(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        row = self.state(self.matrix([manifest], [self.evidence_run(manifest, rows, role="candidate")]))
        self.assertFalse(row["tested"]["current_actual_ocr"])
        self.assertTrue(row["tested"]["historical_actual_ocr"])

    def test_unpaired_supplement_is_not_attributed_to_baseline_improvement(self):
        main, supplement = (
            [sample()],
            [sample("optional-1", "optional-card", state="CO")],
        )
        main_path = self.manifest(main, "main.json")
        extra_path = self.manifest(supplement, "extra.json")
        baseline = self.evidence_run(main_path, main, label="baseline", role="baseline", source="0" * 64)
        baseline["cohort"] = "paired-main"
        current = self.evidence_run(main_path, main, label="new-main")
        current["cohort"] = "paired-main"
        extra = self.evidence_run(extra_path, supplement, label="supplement")
        extra["cohort"] = "unpaired-optional"
        matrix = self.matrix([main_path, extra_path], [baseline, current, extra])
        comparisons = matrix["cohort_comparisons"]
        self.assertTrue(comparisons["paired-main"]["same_manifest_inputs_and_configuration"])
        self.assertEqual(comparisons["paired-main"]["current_image_mode_evaluation_count"], 1)
        self.assertEqual(comparisons["unpaired-optional"]["baseline_image_mode_evaluation_count"], 0)
        self.assertFalse(comparisons["unpaired-optional"]["same_manifest_inputs_and_configuration"])
        self.assertEqual(matrix["current_metrics_by_source_kind"]["synthetic"]["sample_count"], 2)

    def test_no_current_scoring_without_verifying_local_source_bytes(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        row = self.state(self.matrix([manifest], [self.evidence_run(manifest, rows)], check_files=False))
        self.assertFalse(row["tested"]["current_actual_ocr"])
        self.assertIsNone(row["current_metrics_by_source_kind"]["synthetic"])

    def test_official_design_requires_explicit_reference_not_layout_year(self):
        rows = [sample()]
        rows[0]["layout_id"] = "WA-2030-issued"
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest])
        self.assertEqual(self.state(matrix)["designs"], ["unknown"])
        reference = {
            "references": [
                {
                    "issuing_state": "WA",
                    "layout_ids": ["WA-2030-issued"],
                    "design_id": "verified-official-design",
                    "title": "Official reference",
                    "source": "https://example.gov/source",
                }
            ]
        }
        verified = self.matrix([manifest], references=reference)
        self.assertEqual(self.state(verified)["designs"], ["verified-official-design"])

    def test_public_outputs_never_contain_field_values_or_private_image_paths(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        matrix = self.matrix([manifest], [self.evidence_run(manifest, rows)])
        output = self.root / "public"
        write_outputs(matrix, output)
        self.assertEqual(len((output / "jurisdiction-matrix.csv").read_text().splitlines()), 52)
        for path in output.iterdir():
            text = path.read_text()
            self.assertNotIn("TEST GIVEN", text)
            self.assertNotIn("001 TEST STREET", text)
            self.assertNotIn(str(self.root), text)
            self.assertNotIn(rows[0]["image_path"], text)

    def test_report_targets_cannot_overwrite_frozen_ground_truth_or_image_bytes(self):
        rows = [sample()]
        manifest = self.manifest(rows)
        bindings = {"manifests": [str(manifest)], "runs": []}
        for target in (manifest, self.root / rows[0]["image_path"]):
            original = target.read_bytes()
            with self.subTest(target=target.name), self.assertRaises(ValueError):
                protect_output_paths(
                    bindings,
                    self.root / "bindings.json",
                    self.root / "references.json",
                    self.root / "output",
                    target,
                )
            self.assertEqual(target.read_bytes(), original)

    def test_layout_orientation_keeps_rotation_separate_and_drafts_unknown(self):
        catalog = json.loads((ROOT / "evaluation/jurisdiction-reference-evidence.json").read_text())
        rules = catalog["layout_orientation_evidence"]
        row = sample("california-separated-name-labels-rotated", state="CA")
        row["layout_id"] = "abbreviated_columns"
        row["conditions"] = ["rotated"]
        row["authorization"]["source"] = "backend/scripts/create_robustness_fixtures.py"
        metadata = _orientation_metadata(row, rules)
        self.assertEqual(metadata["card_orientation"], "horizontal")
        self.assertEqual(metadata["capture_transform"]["rotation_degrees_ccw"], 90)
        self.assertTrue(metadata["orientation_metadata"]["derived_metadata"])
        row["annotation"] = {"status": "draft", "reviewers": []}
        self.assertEqual(_orientation_metadata(row, rules)["card_orientation"], "unknown")
        row = sample(state="NV")
        row["layout_id"] = "portrait_grid"
        row["authorization"]["source"] = "backend/scripts/create_transfer_fixtures.py"
        self.assertEqual(_orientation_metadata(row, rules)["card_orientation"], "vertical")


if __name__ == "__main__":
    unittest.main()
