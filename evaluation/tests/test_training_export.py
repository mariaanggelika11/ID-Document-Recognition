"""Training preparation must preserve reviewed pixels/text and exclude holdout."""

import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image

from evaluation.dataset import DatasetValidationError
from evaluation.training_export import export, inspect


def dataset(directory: Path, *, complete=True, training=True):
    samples = []
    for index, split in enumerate(("development", "validation", "test")):
        image = Image.new("RGB", (100, 140), (220 + index, 230, 240))
        exif = Image.Exif()
        exif[274] = 6
        path = directory / f"source-{index}.jpg"
        image.save(path, exif=exif)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        oracle = {
            "annotation_status": "authored",
            "author": "unit-fixture-only",
            "image_sha256": digest,
            "coordinate_space": "original_exif_oriented",
            "all_text_regions_reviewed": complete,
            "tokens": [
                {
                    "id": "name",
                    "text": "AMÉLIE O'HAIR",
                    "bbox": [[105, 20], [135, 20], [135, 50], [105, 50]],
                }
            ],
        }
        oracle_path = directory / f"oracle-{index}.json"
        oracle_path.write_text(json.dumps(oracle))
        samples.append(
            {
                "id": f"sample-{index}",
                "card_group": f"identity-{index}",
                "issuing_state": "CA",
                "layout_id": "authored-test-layout",
                "source_kind": "synthetic",
                "conditions": ["clear"],
                "split": split,
                "image_path": path.name,
                "image_sha256": digest,
                "readability": "readable",
                "authorization": {
                    "status": "approved",
                    "reference": "unit-fixture-only",
                    "source": __file__,
                    "license": "authored unit test",
                    "evaluation_permitted": True,
                    "training_permitted": training,
                },
                "annotation": {
                    "status": "authored",
                    "author": "unit-fixture-only",
                    "reviewers": [],
                },
                "expected": {
                    "document_type": "US_DRIVER_LICENSE",
                    "issuing_jurisdiction": "CA",
                    "fields": {"first_name": "AMÉLIE O'HAIR"},
                    "field_visibility": {
                        "first_name": "readable",
                        "issuing_jurisdiction": "readable",
                    },
                },
                "diagnostics": {"oracle_path": oracle_path.name},
            }
        )
    path = directory / "dataset.json"
    path.write_text(json.dumps({"schema_version": "1.0", "dataset_id": "unit-export", "samples": samples}))
    return path


def test_recognition_export_applies_exif_preserves_unicode_and_excludes_test(tmp_path):
    manifest = dataset(tmp_path)
    output = tmp_path / "export"
    result = export(manifest, output, allow_synthetic=True)
    assert result["training_executed"] is False
    assert result["line_counts"] == {"train": 1, "val": 1}
    assert not (output / "images/sample-2.png").exists()
    assert (output / "rec_train.txt").read_text() == "crops/sample-0-0000.png\tAMÉLIE O'HAIR\n"
    assert Image.open(output / "images/sample-0.png").size == (140, 100)
    assert Image.open(output / "crops/sample-0-0000.png").size == (30, 30)
    assert (output / "rec_train.txt").stat().st_mode & 0o777 == 0o600


def test_benchmark_permission_does_not_authorize_training(tmp_path):
    manifest = dataset(tmp_path, training=False)
    result = inspect(manifest, allow_synthetic=True)
    assert result["status"] == "not_ready"
    assert all("training_permission_missing" in row["reasons"] for row in result["blocked"])
    with pytest.raises(DatasetValidationError):
        export(manifest, tmp_path / "export", allow_synthetic=True)
    assert not (tmp_path / "export").exists()


def test_synthetic_cannot_silently_become_real_training_evidence(tmp_path):
    assert inspect(dataset(tmp_path))["status"] == "not_ready"


def test_detector_export_rejects_partially_annotated_regions(tmp_path):
    manifest = dataset(tmp_path, complete=False)
    with pytest.raises(DatasetValidationError, match="all_text_regions_reviewed"):
        export(manifest, tmp_path / "export", detector=True, allow_synthetic=True)
    assert not (tmp_path / "export").exists()


def test_detector_format_contains_complete_reviewed_polygons(tmp_path):
    result = export(dataset(tmp_path), tmp_path / "export", detector=True, allow_synthetic=True)
    assert result["detector_annotations_exported"]
    name, regions = (tmp_path / "export/det_train.txt").read_text().rstrip().split("\t")
    assert name == "images/sample-0.png"
    assert json.loads(regions)[0]["points"][0] == [105, 20]


def test_existing_export_is_not_overwritten(tmp_path):
    manifest = dataset(tmp_path)
    output = tmp_path / "export"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("preserve")
    with pytest.raises(DatasetValidationError, match="not be overwritten"):
        export(manifest, output, allow_synthetic=True)
    assert sentinel.read_text() == "preserve"


def test_ignored_region_marker_never_becomes_recognizer_truth(tmp_path):
    manifest = dataset(tmp_path)
    oracle_path = tmp_path / "oracle-0.json"
    oracle = json.loads(oracle_path.read_text())
    oracle["tokens"][0]["text"] = "###"
    oracle_path.write_text(json.dumps(oracle))
    with pytest.raises(DatasetValidationError, match="recognizer truth"):
        export(manifest, tmp_path / "export", allow_synthetic=True)
    assert not (tmp_path / "export").exists()
