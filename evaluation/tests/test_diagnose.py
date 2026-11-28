"""Diagnostic simulations test attribution and privacy, never OCR accuracy."""

import json
import os
from copy import deepcopy

import pytest

from evaluation.diagnose import (
    aggregate,
    diagnose_errors,
    private_json,
    protect_sources,
    run_worker,
    validate_app_root,
    validate_oracle,
)


def sample(kind="synthetic"):
    return {
        "id": "opaque-case-1",
        "card_group": "card-1",
        "issuing_state": "CA",
        "layout_id": "layout-a",
        "source_kind": kind,
        "split": "development",
        "conditions": ["clear"],
        "readability": "readable",
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "CA",
            "given_name_field": "given_names",
            "fields": {
                "license_number": "00001234",
                "given_names": "AMINA NOOR",
                "last_name": "HART",
                "date_of_birth": "1988-01-17",
            },
            "field_visibility": {
                "license_number": "readable",
                "given_names": "readable",
                "last_name": "readable",
                "date_of_birth": "readable",
                "issuing_jurisdiction": "readable",
            },
        },
    }


def prediction(given="AMINA NOOR"):
    fields = {
        key: {
            "value": value,
            "raw_value": value,
            "status": "extracted",
            "source": "ocr",
        }
        for key, value in sample()["expected"]["fields"].items()
    }
    fields["given_names"]["value"] = given
    return {
        "status": "needs_review",
        "requires_review": True,
        "document_type": "US_DRIVER_LICENSE",
        "issuing_jurisdiction": {"code": "CA"},
        "fields": fields,
        "evidence": [],
        "processing": {"duration_ms": 100},
    }


def annotation():
    return {
        "annotation_status": "authored",
        "author": "test-fixture",
        "image_sha256": "a" * 64,
        "coordinate_space": "original_exif_oriented",
        "tokens": [
            {
                "id": "given",
                "text": "AMINA NOOR",
                "bbox": [[100, 100], [200, 100], [200, 130], [100, 130]],
            }
        ],
        "field_token_ids": {"given_names": ["given"]},
    }


def test_correct_ocr_text_in_wrong_field_is_mapping_failure():
    actual = prediction(None)
    actual["evidence"] = [
        {
            "id": "text-1",
            "text": "GIVEN NAMES AMINA NOOR",
            "bbox": [[100, 100], [200, 100], [200, 130], [100, 130]],
        }
    ]
    errors = diagnose_errors(sample(), actual, prediction(), annotation())
    assert len(errors) == 1
    assert errors[0]["first_stage_hypothesis"] == "field_mapping_or_candidate_selection"
    assert errors[0]["relevant_actual_ocr"][0]["id"] == "text-1"


def test_reference_extractor_failure_identifies_layout_instead_of_recognizer():
    errors = diagnose_errors(sample(), prediction(None), prediction(None), annotation())
    assert errors[0]["first_stage_hypothesis"] == "mapping_layout"


@pytest.mark.parametrize(
    "overlap,category",
    [(False, "text_detection_or_crop"), (True, "text_recognition_or_segmentation")],
)
def test_verified_reference_success_distinguishes_region_presence(overlap, category):
    actual = prediction("AMINA N00R")
    if overlap:
        actual["evidence"] = [
            {
                "id": "text-1",
                "text": "AMINA N00R",
                "bbox": [[100, 100], [200, 100], [200, 130], [100, 130]],
            }
        ]
    errors = diagnose_errors(sample(), actual, prediction(), annotation())
    assert errors[0]["first_stage_hypothesis"] == category


def test_manual_crop_success_is_a_context_hypothesis_not_an_ocr_success():
    errors = diagnose_errors(sample(), prediction(None), prediction(), annotation(), prediction())
    assert errors[0]["first_stage_hypothesis"] == "crop_or_context_sensitive"


def test_iso_date_truth_uses_printed_oracle_date_to_identify_correct_raw_ocr():
    actual, oracle = prediction(), prediction()
    actual["fields"]["date_of_birth"]["value"] = None
    actual["evidence"] = [{"id": "date", "text": "DOB 01/17/1988", "bbox": []}]
    oracle["fields"]["date_of_birth"]["raw_value"] = "01/17/1988"
    errors = diagnose_errors(sample(), actual, oracle)
    assert errors[0]["first_stage_hypothesis"] == "field_mapping_or_candidate_selection"
    assert errors[0]["oracle_printed_reference"] == "01/17/1988"


def test_missing_reference_remains_explicitly_undetermined():
    errors = diagnose_errors(sample(), prediction(None))
    assert errors[0]["first_stage_hypothesis"] == "undetermined_requires_reviewed_reference"


def test_timeout_is_never_credited_with_oracle_success():
    failed = {"status": "error", "fields": {}, "processing": {"duration_ms": 10000}}
    errors = diagnose_errors(sample(), failed, prediction(), annotation())
    assert all(error["first_stage_hypothesis"] == "timeout_or_service_failure" for error in errors)


def test_oracle_cannot_claim_authored_text_is_human_verified_real_data():
    with pytest.raises(ValueError):
        validate_oracle(annotation(), sample("camera_real"), "a" * 64, (500, 500))
    validate_oracle(annotation(), sample(), "a" * 64, (500, 500))
    human = dict(annotation(), annotation_status="human_verified", reviewers=["reviewer-1"])
    validate_oracle(human, sample("official_specimen"), "a" * 64, (500, 500))


@pytest.mark.parametrize("change", ["hash", "frame", "bounds", "nan", "unknown_token"])
def test_oracle_reference_requires_same_image_and_valid_geometry(change):
    oracle = deepcopy(annotation())
    if change == "hash":
        oracle["image_sha256"] = "b" * 64
    elif change == "frame":
        oracle["coordinate_space"] = "processed"
    elif change == "bounds":
        oracle["tokens"][0]["bbox"][0][0] = -1
    elif change == "nan":
        oracle["tokens"][0]["bbox"][0][0] = float("nan")
    else:
        oracle["field_token_ids"]["given_names"] = ["not-a-token"]
    with pytest.raises(ValueError):
        validate_oracle(oracle, sample(), "a" * 64, (500, 500))


def test_four_categories_and_oracle_success_do_not_inflate_actual_ocr_metrics():
    record = {
        "id": "opaque-case-1",
        "actual": prediction(None),
        "errors": diagnose_errors(sample(), prediction(None), prediction()),
        "oracle_all_fields_match": True,
        "oracle_annotation_status": "authored",
    }
    report = aggregate([record], [sample("official_specimen")])
    assert set(report["partitions"]) == {
        "camera_real",
        "scan_real",
        "official_specimen",
        "synthetic",
    }
    observed = report["partitions"]["official_specimen"]
    assert observed["actual_ocr"]["field_exact_match"]["given_names"]["numerator"] == 0
    assert observed["oracle_all_field_match_count"] == 1
    assert observed["actual_ocr"]["critical_document"]["automatic_accuracy"]["numerator"] == 0
    assert report["partitions"]["camera_real"]["run_status"] == "not_run"
    assert "AMINA" not in json.dumps(report)


def test_sensitive_per_sample_output_has_private_permissions(tmp_path):
    output = tmp_path / "private" / "errors.json"
    private_json(output, {"expected": "private-field-value"})
    assert json.loads(output.read_text())["expected"] == "private-field-value"
    assert os.stat(output).st_mode & 0o777 == 0o600


def test_empty_real_registry_is_not_run_without_loading_application_or_models(tmp_path, monkeypatch):
    import sys

    source = tmp_path / "manifest.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "dataset_id": "empty-authorized-real",
                "samples": [],
            }
        )
    )
    monkeypatch.setitem(sys.modules, "app.ocr.engine", None)
    report = run_worker(source, tmp_path / "unused-source", tmp_path / "out")
    assert report["run_status"] == "not_run" and report["model_loaded"] is False
    for partition in report["partitions"].values():
        assert partition["run_status"] == "not_run"
        assert partition["actual_ocr"]["critical_document"]["automatic_accuracy"]["value"] is None


def test_unknown_requested_sample_cannot_silently_become_an_empty_success(tmp_path):
    source = tmp_path / "manifest.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "dataset_id": "empty-authorized-real",
                "samples": [],
            }
        )
    )
    with pytest.raises(ValueError, match="Selected sample"):
        run_worker(
            source,
            tmp_path / "unused-source",
            tmp_path / "out",
            select=["misspelled-id"],
        )


def test_exploratory_outputs_never_score_unverified_annotations():
    record = {"id": "opaque-case-1", "actual": prediction(), "errors": []}
    report = aggregate([record], [sample("official_specimen")], score_annotations=False)
    partition = report["partitions"]["official_specimen"]
    assert partition["run_status"] == "run"
    assert partition["accuracy_status"] == "not_scored_pending_human_review"
    assert partition["actual_ocr"] is None and partition["accuracy"] is None
    assert partition["reference_annotations_used_for_scoring"] is False
    assert partition["latency_ms"]["p50"] == 100


def test_exploratory_mode_still_rejects_pending_image_rights_before_model_import(tmp_path, monkeypatch):
    import sys

    import evaluation.dataset

    draft = sample("official_specimen")
    draft["authorization"] = {"status": "pending", "evaluation_permitted": False}
    monkeypatch.setattr(
        evaluation.dataset,
        "load_dataset",
        lambda *_args, **_kwargs: {"samples": [draft]},
    )
    monkeypatch.setitem(sys.modules, "app.ocr.engine", None)
    with pytest.raises(ValueError, match="authorization"):
        run_worker(tmp_path / "manifest.json", tmp_path, tmp_path / "out", exploratory=True)


def test_outputs_cannot_overwrite_a_source_image_or_manifest(tmp_path):
    image = tmp_path / "source.png"
    manifest_path = tmp_path / "registry.json"
    manifest = {"samples": [{"id": "case-1", "image_path": str(image)}]}
    with pytest.raises(ValueError, match="overwrite"):
        protect_sources(manifest_path, manifest, tmp_path / "predictions", ["current"], image)
    with pytest.raises(ValueError, match="overwrite"):
        protect_sources(tmp_path / "summary.json", {"samples": []}, tmp_path, [""], None)


def test_application_root_typo_cannot_fall_back_to_another_importable_app(tmp_path):
    with pytest.raises(ValueError, match="fallback import"):
        validate_app_root(tmp_path / "missing-version")
