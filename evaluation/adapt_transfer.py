"""Bind previously authored synthetic transfer probes to a frozen source.

Separate protocols test new cards on known schematic layouts and wholly new
schematic layouts. No outcomes are consulted or fed back into production rules.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from evaluation.dataset import load_dataset
from evaluation.diagnose import fingerprint, private_json

KNOWN_LAYOUTS = [
    "abbreviated_columns",
    "numbered_rows",
    "stacked_columns",
    "inline_rows",
    "separated_columns",
    "full_name_rows",
]


def adapt(source_path: Path, output_dir: Path, app_root: Path) -> list[Path]:
    source = json.loads(source_path.read_text())
    if source.get("schema_version") != "transfer-probes-1" or source.get("configuration_tuning_allowed") is not False:
        raise ValueError("Only predeclared non-tuning synthetic transfer probes are supported.")
    paths = []
    for kind, protocol in (
        ("known_layout_new_card", "known_layout_new_cards"),
        ("unseen_layout", "unseen_layouts"),
    ):
        samples = []
        for row in source["samples"]:
            if row["protocol"] != kind:
                continue
            expected = copy.deepcopy(row["expected"])
            expected["field_visibility"] = {key: "readable" for key in expected["fields"]}
            expected["field_visibility"]["issuing_jurisdiction"] = "readable"
            if "given_names" in expected["fields"]:
                expected["given_name_field"] = "given_names"
            elif "first_name" in expected["fields"]:
                expected["given_name_field"] = "first_name"
            # Full-name-only truth remains incomplete for independently named
            # given/family slots, rather than fabricated not_printed components.
            samples.append(
                {
                    "id": row["id"],
                    "card_group": row["subject_group"],
                    "issuing_state": row["jurisdiction"],
                    "layout_id": row["layout_id"],
                    "source_kind": "synthetic",
                    "capture_mode": "digital_render",
                    "conditions": [row["condition"]],
                    "image_path": str((source_path.parent / row["image_path"]).resolve()),
                    "image_sha256": row["image_sha256"],
                    "split": "test",
                    "readability": "readable",
                    "annotation": {
                        "status": "authored",
                        "reviewers": [],
                        "author": "create_transfer_fixtures.py",
                    },
                    "authorization": {
                        "status": "approved",
                        "reference": "repo-authored-transfer-probes",
                        "source": "backend/scripts/create_transfer_fixtures.py",
                        "license": "project-authored",
                        "evaluation_permitted": True,
                        "training_permitted": False,
                        "redistribution_permitted": True,
                    },
                    "expected": expected,
                }
            )
        manifest = {
            "schema_version": "1.0",
            "dataset_id": "synthetic-transfer-" + protocol,
            "evaluation_protocol": {
                "kind": protocol,
                "configuration_fingerprint": fingerprint(app_root),
                "development_layout_ids": KNOWN_LAYOUTS,
                "validation_layout_ids": [],
                "test_layouts_used_for_tuning": False,
            },
            "samples": samples,
        }
        path = output_dir / (protocol + ".dataset.json")
        private_json(path, manifest)
        load_dataset(path)
        paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--app-root", type=Path, default=Path(__file__).resolve().parents[1] / "backend")
    args = parser.parse_args()
    for path in adapt(args.source.resolve(), args.output_dir.resolve(), args.app_root.resolve()):
        print(path)


if __name__ == "__main__":
    main()
