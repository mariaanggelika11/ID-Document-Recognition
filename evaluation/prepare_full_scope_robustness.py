"""Freeze all printed annotations from the existing authored renderer, without OCR.

This extends reference coverage on the SAME 24 development images. It does not
create an unseen holdout, real data, or official state-design validation. Reading
the renderer's literal AST avoids importing image libraries or model code.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path

from evaluation.dataset import FIELDS, load_dataset, resolve_local_path
from evaluation.full_scope import BASE_REQUIRED_FIELDS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "evaluation/datasets/robustness.dataset.json"
DEFAULT_RENDERER = ROOT / "backend/scripts/create_robustness_fixtures.py"


def renderer_annotations(renderer: Path) -> tuple[list[dict], dict[str, str]]:
    tree = ast.parse(renderer.read_text())
    profiles = None
    literal_lines = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "PROFILES" for target in node.targets
        ):
            profiles = ast.literal_eval(node.value)
        if isinstance(node, ast.FunctionDef) and node.name == "render_card":
            for call in ast.walk(node):
                if (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "_text"
                    and len(call.args) >= 4
                    and isinstance(call.args[3], ast.Constant)
                    and isinstance(call.args[3].value, str)
                ):
                    literal_lines.append(call.args[3].value)
    if (
        not profiles
        or "ADDRESS: 84 FICTIONAL EXAMPLE RD" not in literal_lines
        or "TEST CITY OR 97035" not in literal_lines
    ):
        raise ValueError("Renderer's literal authored profiles/address changed; review the adapter before annotating.")
    return profiles, {
        "street_address": "84 FICTIONAL EXAMPLE RD",
        "city": "TEST CITY",
        "state": "OR",
        "zip_code": "97035",
    }


def build_full_scope_registry(registry_path: Path, renderer: Path = DEFAULT_RENDERER) -> dict:
    registry = load_dataset(registry_path)
    profiles, address = renderer_annotations(renderer)
    profiles = {profile["id"]: profile for profile in profiles}
    result = copy.deepcopy(registry)
    result["dataset_id"] += "-all-printed-fields-v1"
    result["purpose"] = (
        "Same authored development captures with all printed fields declared before this audit inference; no new independent data."
    )
    result["evaluation_protocol"] = {
        "kind": "development",
        "holdout_use": {"role": "historical_regression", "prior_evaluation_count": 1, "results_used_for_tuning": True},
    }
    result["annotation_provenance"] = {
        "reference_registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
        "renderer_sha256": hashlib.sha256(renderer.read_bytes()).hexdigest(),
        "method": "Literal renderer AST and existing authored reference values; predictions never read; source images unchanged.",
        "historical_usage": "At least one prior OCR evaluation; exact prior execution count not logged. This data was already used for development and is not a one-shot holdout.",
        "prior_evaluation_count_is_lower_bound": True,
    }
    for sample in result["samples"]:
        profile = profiles.get(sample["card_group"])
        if not profile or sample["source_kind"] != "synthetic":
            raise ValueError("Only original explicitly authored profile groups can be extended.")
        expected = sample["expected"]
        source_fields = dict(profile["fields"])
        for key, printed in (("date_of_birth", profile["dob"]), ("expiration_date", profile["exp"])):
            month, day, year = printed.split("/")
            source_fields[key] = f"{year}-{month}-{day}"
        if expected["fields"] != source_fields or expected["issuing_jurisdiction"] != profile["state"]:
            raise ValueError("Registry differs from authored renderer truth; do not infer replacement annotations.")
        expected["fields"].update(address)
        expected["transcriptions"] = {
            **source_fields,
            **address,
            "date_of_birth": profile["dob"],
            "expiration_date": profile["exp"],
            "issuing_jurisdiction": profile["state_name"],
        }
        for key in address:
            expected["field_visibility"][key] = "readable"
        expected["visibility_reasons"] = {}
        for field in sorted(FIELDS - set(expected["fields"])):
            expected["fields"][field] = None
            if field in ("first_name", "given_names", "middle_name", "last_name", "full_name"):
                expected["field_visibility"][field] = "out_of_scope"
                expected["visibility_reasons"][field] = (
                    "No separate authored component truth; the renderer labels a different name slot and this annotation does not infer name splitting/composition."
                )
            else:
                expected["field_visibility"][field] = "not_printed"
                expected["visibility_reasons"][field] = (
                    "This supported field is absent from the literal authored renderer."
                )
        expected["full_document_contract"] = {
            "required_fields": [*BASE_REQUIRED_FIELDS, "expiration_date"],
            "evaluation_mode": "FRONT_ONLY",
            "all_readable_fields_required": True,
            "forbid_unprinted_values": True,
        }
        sample["image_path"] = str(resolve_local_path(registry_path, sample["image_path"]))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--renderer", type=Path, default=DEFAULT_RENDERER)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.output.resolve() in (arguments.registry.resolve(), arguments.renderer.resolve()):
        raise ValueError("Output must not overwrite source registry or renderer.")
    manifest = build_full_scope_registry(arguments.registry.resolve(), arguments.renderer.resolve())
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(arguments.output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    load_dataset(arguments.output)
    printed = sum(
        state == "readable"
        for sample in manifest["samples"]
        for field, state in sample["expected"]["field_visibility"].items()
        if field != "issuing_jurisdiction"
    )
    print(
        json.dumps(
            {
                "output": str(arguments.output.resolve()),
                "image_count": len(manifest["samples"]),
                "printed_field_annotations": printed,
                "manifest_sha256": hashlib.sha256(arguments.output.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
