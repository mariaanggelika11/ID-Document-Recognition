"""Source/permission/annotation isolation is a release gate, not OCR accuracy."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from evaluation.dataset import (
    DatasetValidationError,
    dataset_summary,
    load_dataset,
    validate_collection,
)


def sample(key="s1", group="c1", kind="synthetic", split="development", layout="layout-a"):
    annotation = {"status": "authored", "author": "fixture-author", "reviewers": []}
    if kind != "synthetic":
        annotation = {
            "status": "human_verified",
            "reviewers": ["reviewer-opaque-1"],
            "reviewed_at": "2026-11-28",
        }
    return {
        "id": key,
        "card_group": group,
        "issuing_state": "CA",
        "layout_id": layout,
        "source_kind": kind,
        "conditions": ["clear"],
        "image_path": key + ".png",
        "image_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "split": split,
        "readability": "readable",
        "annotation": annotation,
        "authorization": {
            "status": "approved",
            "reference": "permission-opaque-1",
            "source": "test-authored",
            "license": "test-permission",
            "evaluation_permitted": True,
            "training_permitted": False,
        },
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "CA",
            "fields": {
                "license_number": "0001234",
                "first_name": "AMINA",
                "last_name": "HART",
                "date_of_birth": "1987-05-12",
            },
            "field_visibility": {
                "license_number": "readable",
                "first_name": "readable",
                "last_name": "readable",
                "date_of_birth": "readable",
                "issuing_jurisdiction": "readable",
            },
        },
    }


class DatasetContractTests(unittest.TestCase):
    def load(self, rows, protocol=None, ready=True, check_files=False):
        manifest = {
            "schema_version": "1.0",
            "dataset_id": "contract-test",
            "samples": rows,
        }
        if protocol:
            manifest["evaluation_protocol"] = protocol
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest))
            if check_files:
                for row in rows:
                    (path.parent / row["image_path"]).write_bytes(row["id"].encode())
            return load_dataset(path, require_benchmark_ready=ready, check_files=check_files)

    def test_four_sources_remain_distinct_and_zero_real_is_not_accuracy(self):
        rows = [
            sample(f"s{i}", f"c{i}", kind)
            for i, kind in enumerate(("camera_real", "scan_real", "official_specimen", "synthetic"))
        ]
        report = dataset_summary(self.load(rows))
        self.assertEqual(len(report["state_coverage"]), 51)
        self.assertEqual(report["by_source_kind"]["official_specimen"]["image_count"], 1)
        self.assertIsNone(report["by_source_kind"]["camera_real"]["accuracy"])
        self.assertEqual(report["by_source_kind"]["camera_real"]["benchmark_status"], "not_run")

    def test_no_human_claim_from_machine_or_authored_real_transcription(self):
        for status in ("draft", "machine_transcribed", "authored"):
            row = sample(kind="camera_real")
            row["annotation"] = {"status": status, "author": "model", "reviewers": []}
            with self.subTest(status=status), self.assertRaises(DatasetValidationError):
                self.load([row])

    def test_pending_rights_and_annotations_can_only_be_draft_inventory(self):
        row = sample(kind="official_specimen")
        row["authorization"] = {"status": "pending"}
        row["annotation"] = {"status": "machine_transcribed", "reviewers": []}
        self.load([row], ready=False)
        with self.assertRaises(DatasetValidationError):
            self.load([row])

    def test_field_visibility_missing_value_or_number_as_int_is_rejected(self):
        for name, value in (("license_number", 1234), ("first_name", None)):
            row = sample()
            row["expected"]["fields"][name] = value
            with self.subTest(name=name), self.assertRaises(DatasetValidationError):
                self.load([row])

    def test_unprinted_optional_field_is_not_a_failed_printed_value(self):
        row = sample()
        row["expected"]["fields"]["middle_name"] = None
        row["expected"]["field_visibility"]["middle_name"] = "not_printed"
        self.load([row])

    def test_card_group_and_duplicate_pixels_cannot_cross_splits(self):
        for same_group in (True, False):
            first = sample()
            second = sample("s2", "c1" if same_group else "c2", split="test")
            if not same_group:
                second["image_sha256"] = first["image_sha256"]
            with (
                self.subTest(same_group=same_group),
                self.assertRaises(DatasetValidationError),
            ):
                self.load([first, second])

    def test_same_pixels_cannot_be_counted_as_another_card(self):
        first = sample()
        second = sample("s2", "c2")
        second["image_sha256"] = first["image_sha256"]
        with self.assertRaises(DatasetValidationError):
            self.load([first, second])

    def test_actual_file_hash_is_checked_before_inference(self):
        self.load([sample()], check_files=True)
        row = sample()
        row["image_sha256"] = "0" * 64
        with self.assertRaises(DatasetValidationError):
            self.load([row], check_files=True)

    def test_specimen_camera_capture_cannot_be_labeled_real_identity(self):
        row = sample(kind="camera_real")
        row["capture_mode"] = "camera_of_specimen"
        with self.assertRaises(DatasetValidationError):
            self.load([row])

    def test_capture_metadata_must_match_the_declared_source(self):
        for kind, mode in (
            ("camera_real", "scanner"),
            ("scan_real", "camera"),
            ("official_specimen", "camera"),
            ("synthetic", "scanner"),
        ):
            row = sample(kind=kind)
            row["capture_mode"] = mode
            with (
                self.subTest(kind=kind, mode=mode),
                self.assertRaises(DatasetValidationError),
            ):
                self.load([row])

    def test_cross_manifest_group_leakage_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for index, row in enumerate((sample(), sample("s2", "c1", split="test"))):
                path = Path(directory) / f"manifest-{index}.json"
                path.write_text(
                    json.dumps(
                        {
                            "schema_version": "1.0",
                            "dataset_id": f"split-{index}",
                            "samples": [row],
                        }
                    )
                )
                paths.append(path)
            with self.assertRaises(DatasetValidationError):
                validate_collection(paths, check_files=False)

    def test_evaluation_permission_never_changes_training_permission(self):
        loaded = self.load([sample()])
        self.assertIs(loaded["samples"][0]["authorization"]["training_permitted"], False)
        row = sample()
        row["authorization"]["training_permitted"] = "yes"
        with self.assertRaises(DatasetValidationError):
            self.load([row])

    def test_training_only_permission_can_be_inventoried_but_not_benchmarked(self):
        row = sample()
        row["authorization"].update(evaluation_permitted=False, training_permitted=True)
        self.load([row], ready=False)
        with self.assertRaises(DatasetValidationError):
            self.load([row])

    def test_known_layout_new_cards_and_unseen_layout_tests_are_separate(self):
        rows = [sample(), sample("s2", "c2", split="test")]
        known = {
            "kind": "known_layout_new_cards",
            "configuration_fingerprint": "frozen-config",
        }
        self.load(rows, known)
        unseen = {
            "kind": "unseen_layouts",
            "configuration_fingerprint": "frozen-config",
            "test_layouts_used_for_tuning": False,
        }
        with self.assertRaises(DatasetValidationError):
            self.load(rows, unseen)
        rows[1]["layout_id"] = "layout-new"
        self.load(rows, unseen)
        unseen["validation_layout_ids"] = ["layout-new"]
        with self.assertRaises(DatasetValidationError):
            self.load(rows, unseen)

    def test_authored_oracle_is_not_permitted_for_real_document(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory)
            row = sample(kind="official_specimen")
            row["diagnostics"] = {"oracle_path": "oracle.json"}
            (p / "s1.png").write_bytes(b"s1")
            (p / "oracle.json").write_text(
                json.dumps(
                    {
                        "annotation_status": "authored",
                        "author": "generator",
                        "image_sha256": row["image_sha256"],
                        "coordinate_space": "original_exif_oriented",
                        "tokens": [],
                    }
                )
            )
            (p / "manifest.json").write_text(
                json.dumps({"schema_version": "1.0", "dataset_id": "test", "samples": [row]})
            )
            with self.assertRaises(DatasetValidationError):
                load_dataset(p / "manifest.json")


if __name__ == "__main__":
    unittest.main()
