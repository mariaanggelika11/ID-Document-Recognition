"""Score persisted real OCR outputs for the authored robustness development set.

This adapter never invokes OCR or reads predictions to choose annotations. The
six authored identities and their variants remain development data, not holdout
or authorized real state-design coverage.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
from typing import Any

from evaluation.evaluate import load_manifest, run

DEFAULT_SOURCE = Path(__file__).resolve().parents[1] / "backend/tests/fixtures/robustness/manifest.json"


def build_manifest(source_path: Path, predictions_dir: Path) -> dict[str, Any]:
    source = json.loads(source_path.read_text(encoding="utf-8"))
    if source.get("purpose") != "general_ocr_robustness_synthetic_only":
        raise ValueError("Only the declared authored robustness fixture format is supported.")
    samples = []
    for source_sample in source["samples"]:
        if source_sample.get("data_category") != "authored_synthetic":
            raise ValueError("This adapter cannot reclassify real images as synthetic.")
        sample_id, condition = source_sample["id"], source_sample["condition"]
        if not isinstance(sample_id, str) or not sample_id or Path(sample_id).name != sample_id:
            raise ValueError("Fixture IDs must be safe basenames.")
        suffix = "-" + condition
        if not sample_id.endswith(suffix) or not sample_id[: -len(suffix)]:
            raise ValueError("Each fixture variant must identify its identity before its condition suffix.")
        expected = copy.deepcopy(source_sample["expected"])
        fields = expected["fields"]
        expected["field_visibility"] = {
            name: "readable" for name, value in fields.items() if isinstance(value, str) and value.strip()
        }
        expected["field_visibility"]["issuing_jurisdiction"] = "readable"
        if fields.get("given_names"):
            expected["given_name_field"] = "given_names"
        elif fields.get("first_name"):
            expected["given_name_field"] = "first_name"
        # In particular, a full_name-only fixture has no independent truth for
        # first/given and family components. Do not invent or mark them unprinted.
        samples.append(
            {
                "id": sample_id,
                "data_category": "synthetic",
                "jurisdiction": expected["issuing_jurisdiction"],
                "layout_id": source_sample["layout"],
                "split": "development",
                "subject_group": sample_id[: -len(suffix)],
                "readability": "readable",
                "quality_group": condition,
                "image_path": str((source_path.parent / source_sample["image_path"]).resolve()),
                "prediction_path": str((predictions_dir / (sample_id + ".json")).resolve()),
                "expected": expected,
            }
        )
    return {"schema_version": "1.0", "evaluation_kind": "ocr_predictions", "samples": samples}


def _private_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, allow_nan=False)
        handle.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--predictions-dir", type=Path, required=True)
    parser.add_argument("--output-manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        source_path, output_path = args.source_manifest.resolve(), args.output_manifest.resolve()
        if output_path == source_path or args.report and args.report.resolve() in (source_path, output_path):
            raise ValueError("Outputs must not overwrite source annotations or one another.")
        manifest = build_manifest(source_path, args.predictions_dir.resolve())
        _private_json(output_path, manifest)
        load_manifest(output_path)
        if args.report:
            report = run(output_path)
            report["notes"].append(
                "Authored robustness fixtures: synthetic development data, not an independent holdout; variants share the same subject group. Full-name-only cases have unannotated components and cannot be strict critical successes."
            )
            _private_json(args.report, report)
    except (ValueError, TypeError, OSError, KeyError):
        parser.exit(2, "Adaptation failed. Check authored fixture format and local prediction files.\n")
    print("Authored development manifest written" + (" and aggregate report scored." if args.report else "."))


if __name__ == "__main__":
    main()
