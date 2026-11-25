"""Usage: python -m evaluation.evaluate manifest.json --output report.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.metrics import evaluate

JURISDICTION_CODES = frozenset("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())


def load_manifest(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "1.0" or not isinstance(manifest.get("samples"), list):
        raise ValueError("Expected schema_version 1.0 and a samples array.")
    ids: set[str] = set()
    groups: dict[str, str] = {}
    for sample in manifest["samples"]:
        if not isinstance(sample, dict):
            raise ValueError("Each sample must be an object.")
        for name in ("id", "data_category", "jurisdiction", "layout_id", "expected", "prediction_path"):
            if name not in sample:
                raise ValueError(f"Sample is missing required key: {name}.")
        if not isinstance(sample["id"], str) or not sample["id"] or sample["id"] in ids:
            raise ValueError("Sample IDs must be unique nonempty strings.")
        ids.add(sample["id"])
        if sample["data_category"] not in ("synthetic", "authorized_real"):
            raise ValueError("Unknown data category.")
        if sample["jurisdiction"] not in JURISDICTION_CODES | {"UNKNOWN"} or not isinstance(sample["layout_id"], str) or not sample["layout_id"]:
            raise ValueError("Expected a US jurisdiction code and nonempty layout ID.")
        if sample.get("split", "test") not in ("train", "validation", "test"):
            raise ValueError("Unknown split.")
        if sample["data_category"] == "authorized_real" and (not isinstance(sample.get("source_authorization"), str) or not sample["source_authorization"].strip()):
            raise ValueError("Authorized real samples require a source_authorization reference.")
        if not isinstance(sample["expected"], dict):
            raise ValueError("Expected annotation must be an object.")
        fields = sample["expected"].get("fields")
        if not isinstance(fields, dict) or not fields or any(value is not None and not isinstance(value, str) for value in fields.values()):
            raise ValueError("Expected fields must be a nonempty string-or-null mapping.")
        if "raw_text" in sample["expected"] and not isinstance(sample["expected"]["raw_text"], str):
            raise ValueError("Expected raw_text must be a string.")
        expected_state = sample["expected"].get("issuing_jurisdiction")
        if expected_state is not None and expected_state not in JURISDICTION_CODES:
            raise ValueError("Unknown expected jurisdiction.")
        if "document_type" in sample["expected"] and sample["expected"]["document_type"] not in ("US_DRIVER_LICENSE", "UNKNOWN"):
            raise ValueError("Unknown expected document type.")
        split, group = sample.get("split", "test"), sample.get("subject_group")
        if group:
            if group in groups and groups[group] != split:
                raise ValueError("Subject group leakage across dataset splits.")
            groups[group] = split
    return manifest


def run(manifest_path: Path) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    rows = []
    for sample in manifest["samples"]:
        prediction = json.loads((manifest_path.parent / sample["prediction_path"]).read_text(encoding="utf-8"))
        if not isinstance(prediction, dict) or not isinstance(prediction.get("fields", {}), dict):
            raise ValueError("Prediction must be an API result object.")
        if prediction.get("status") not in ("completed", "needs_review", "error"):
            raise ValueError("Prediction must include a recognized result status.")
        if not isinstance(prediction.get("requires_review"), bool):
            raise ValueError("requires_review must be boolean.")
        if any(not isinstance(field, dict) or (field.get("value") is not None and not isinstance(field["value"], str)) for field in prediction.get("fields", {}).values()):
            raise ValueError("Prediction fields must follow the string-or-null API contract.")
        if any(field.get("source") == "user" for field in prediction.get("fields", {}).values()):
            raise ValueError("Evaluation accepts machine results before manual correction only.")
        rows.append((sample, prediction))
    report = evaluate(rows)
    report["evaluation_kind"] = manifest.get("evaluation_kind", "ocr_predictions")
    report["notes"] = [
        "Exact matching compares annotated canonical strings without hidden normalization.",
        "Coverage applies only to the supplied sample distribution; synthetic results do not establish real layout support.",
        "No field values, OCR text, file paths or authorization references are included in this report.",
    ]
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run(args.manifest.resolve())
    except (ValueError, TypeError, OSError, KeyError) as error:
        parser.exit(2, "Evaluation failed: " + type(error).__name__ + ". Check the manifest and local prediction files.\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Aggregate evaluation report written; no source values printed.")


if __name__ == "__main__":
    main()
