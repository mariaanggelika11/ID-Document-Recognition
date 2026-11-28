"""Inventory project-authored fixtures without reclassifying UI screenshots as IDs."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path

from evaluation.dataset import dataset_summary, load_dataset

ROOT = Path(__file__).resolve().parents[1]


def build_authored_registry(source_path: Path, destination: Path) -> dict:
    source = json.loads(source_path.read_text())
    if source.get("purpose") != "general_ocr_robustness_synthetic_only":
        raise ValueError("The declared authored robustness manifest is required.")
    samples = []
    for record in source["samples"]:
        if record.get("data_category") != "authored_synthetic":
            raise ValueError("Only declared authored images can enter this fixture adapter.")
        image = (source_path.parent / record["image_path"]).resolve()
        expected = copy.deepcopy(record["expected"])
        expected["field_visibility"] = {key: "readable" for key, value in expected["fields"].items() if value}
        expected["field_visibility"]["issuing_jurisdiction"] = "readable"
        for name in ("given_names", "first_name"):
            if expected["fields"].get(name):
                expected["given_name_field"] = name
                break
        suffix = "-" + record["condition"]
        if not record["id"].endswith(suffix):
            raise ValueError("Authored variants must identify a source group.")
        samples.append(
            {
                "id": record["id"],
                "card_group": record["id"][: -len(suffix)],
                "issuing_state": expected["issuing_jurisdiction"],
                "layout_id": record["layout"],
                "layout_provenance": "authored_schematic_not_official_state_design",
                "source_kind": "synthetic",
                "capture_mode": "digital_render",
                "conditions": [record["condition"]],
                "image_path": os.path.relpath(image, destination.parent),
                "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                "split": "development",
                "readability": "readable",
                "annotation": {
                    "status": "authored",
                    "author": "backend/scripts/create_robustness_fixtures.py",
                    "reviewers": [],
                },
                "authorization": {
                    "status": "approved",
                    "reference": "project-authored-fixtures",
                    "source": "backend/scripts/create_robustness_fixtures.py",
                    "license": "Project-authored fictitious schematic test assets",
                    "evaluation_permitted": True,
                    "training_permitted": True,
                    "redistribution_permitted": True,
                },
                "expected": expected,
            }
        )
    return {
        "schema_version": "1.0",
        "dataset_id": "authored-robustness-regressions",
        "purpose": "Frozen development regression inventory; never real-photo or independent holdout evidence",
        "evaluation_protocol": {"kind": "development"},
        "samples": samples,
    }


def inventory(root: Path, output_dir: Path, additional_manifests: list[Path] | None = None) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "robustness.dataset.json"
    path.write_text(
        json.dumps(
            build_authored_registry(root / "backend/tests/fixtures/robustness/manifest.json", path),
            indent=2,
        )
        + "\n"
    )
    authored = load_dataset(path)
    additional = [load_dataset(p, require_benchmark_ready=False) for p in additional_manifests or []]
    combined = {
        "dataset_id": "workspace-image-inventory",
        "samples": authored["samples"] + [row for manifest in additional for row in manifest["samples"]],
    }
    summary = dataset_summary(combined)
    summary["fixture_manifest"] = str(path.relative_to(root)) if path.is_relative_to(root) else path.name
    summary["annotation_provenance"] = (
        "Synthetic regression truth is generator-authored; official specimen labels remain provisional AI transcription. No independent human annotation claim."
    )
    summary["document_source_images"] = summary["card_group_count"]
    summary["official_card_design_count"] = len(
        {
            row["layout_id"]
            for manifest in additional
            for row in manifest["samples"]
            if row["source_kind"] == "official_specimen"
        }
    )
    summary["verified_official_card_design_count"] = 0
    summary["printed_annotation_count"] = sum(len(row["expected"]["fields"]) for row in load_dataset(path)["samples"])
    summary["printed_annotation_count_scope"] = (
        "120 generator-authored regression fields only; unreviewed official specimens excluded"
    )
    summary["excluded_from_raw_identity_inventory"] = {
        "documentation_image_count": len(list((root / "docs").rglob("*.png")))
        + len(list((root / "docs").rglob("*.jpg"))),
        "reason": "UI screenshots, report figures and OCR-token fixtures do not establish source-image permission, original capture conditions or independent ground truth.",
        "other_authored_regression_images": 2,
    }
    empty = {
        "schema_version": "1.0",
        "dataset_id": "authorized-real-captures-pending",
        "purpose": "No authorized original camera/scan identity images registered; benchmark not_run",
        "evaluation_protocol": {"kind": "development"},
        "samples": [],
    }
    (output_dir / "real_pending.dataset.json").write_text(json.dumps(empty, indent=2) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "evaluation/datasets")
    parser.add_argument("--report", type=Path, default=ROOT / "docs/data/dataset-inventory.json")
    parser.add_argument(
        "--additional-manifest",
        type=Path,
        action="append",
        default=[],
        help="Include a local external registry without publishing raw annotations",
    )
    args = parser.parse_args()
    report = inventory(ROOT, args.output_dir.resolve(), args.additional_manifest)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "images": report["image_count"],
                "source_cards": report["card_group_count"],
                "official_layouts": report["official_card_design_count"],
                "printed_fields": report["printed_annotation_count"],
            }
        )
    )


if __name__ == "__main__":
    main()
