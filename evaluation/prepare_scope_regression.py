"""Freeze extended authored annotations from render sources, never predictions.

Existing transfer tests have already been exposed. This suite is development
regression only; no claim of independent holdout or official state design.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from evaluation.dataset import FIELDS, load_dataset, resolve_local_path
from evaluation.diagnose import private_json
from evaluation.full_scope import BASE_REQUIRED_FIELDS

ROOT = Path(__file__).resolve().parents[1]
STATES = {
    "CA": "CALIFORNIA",
    "NY": "NEW YORK",
    "FL": "FLORIDA",
    "TX": "TEXAS",
    "WA": "WASHINGTON",
    "VA": "VIRGINIA",
    "CO": "COLORADO",
    "NV": "NEVADA",
    "DC": "DISTRICT OF COLUMBIA",
    "MI": "MICHIGAN",
}
ADDRESS = {"street_address": "84 FICTIONAL EXAMPLE RD", "city": "TEST CITY", "state": "OR", "zip_code": "97035"}


def extend(sample, *, address=None, source):
    sample = copy.deepcopy(sample)
    expected = sample["expected"]
    fields, visibility = expected["fields"], expected["field_visibility"]
    if address:
        fields.update(address)
        visibility.update({key: "readable" for key in address})
    reasons = expected.setdefault("visibility_reasons", {})
    # Derived name combinations/constituents are not independent printed slots.
    for key in FIELDS:
        if key not in fields:
            fields[key] = None
            visibility[key] = (
                "out_of_scope"
                if key in {"first_name", "given_names", "middle_name", "last_name", "full_name"}
                else "not_printed"
            )
            if visibility[key] == "out_of_scope":
                reasons[key] = "This renderer does not print this independent semantic name slot."
    transcription = expected.setdefault("transcriptions", {})
    for key, value in fields.items():
        if visibility[key] == "readable":
            if key in {"date_of_birth", "issue_date", "expiration_date"}:
                year, month, day = value.split("-")
                transcription[key] = f"{month}/{day}/{year}"
            else:
                transcription[key] = value
    transcription["issuing_jurisdiction"] = STATES[expected["issuing_jurisdiction"]]
    expected["full_document_contract"] = {
        "required_fields": list(BASE_REQUIRED_FIELDS) + ["expiration_date"],
        "evaluation_mode": "FRONT_ONLY",
        "all_readable_fields_required": True,
        "forbid_unprinted_values": True,
    }
    sample["split"] = "development"
    sample["annotation"]["extension_source"] = source
    sample["annotation"]["prior_use"] = (
        "Previously exposed source; current extended annotations frozen before this run; regression only."
    )
    return sample


def prepare(output):
    samples = []
    paths = [
        ROOT / "artifacts/private/compound-name-development/manifest.json",
        ROOT / "artifacts/private/followup-transfer/protocols/known_layout_new_cards.dataset.json",
        ROOT / "artifacts/private/followup-transfer/protocols/unseen_layouts.dataset.json",
        ROOT / "artifacts/private/multiline-address-development/manifest.json",
    ]
    for path in paths:
        manifest = load_dataset(path, require_benchmark_ready=True, check_files=True)
        for original in manifest["samples"]:
            sample = copy.deepcopy(original)
            sample["image_path"] = str(resolve_local_path(path, sample["image_path"]))
            if sample.get("diagnostics", {}).get("oracle_path"):
                sample["diagnostics"]["oracle_path"] = str(
                    resolve_local_path(path, sample["diagnostics"]["oracle_path"])
                )
            address = None
            if sample["id"].startswith("transfer-known-"):
                address = ADDRESS
            elif sample["id"] == "transfer-unseen-1":
                address = {
                    "street_address": "572 IMAGINARY WAY",
                    "city": "EXAMPLE CITY",
                    "state": "AZ",
                    "zip_code": "85001",
                }
            source = (
                "backend/scripts/create_compound_name_fixtures.py"
                if "compound" in str(path)
                else "backend/scripts/create_transfer_fixtures.py"
                if "transfer" in str(path)
                else "backend/scripts/create_multiline_address_fixtures.py"
            )
            samples.append(extend(sample, address=address, source=source))
    value = {
        "schema_version": "1.0",
        "dataset_id": "full-scope-additional-authored-regression-v1",
        "samples": samples,
        "protocol_notes": "Authored render-source annotations frozen before new OCR; old transfer tests reclassified as exposed development. No fresh holdout, real-photo or official-design claim.",
    }
    private_json(output, value)
    load_dataset(output, require_benchmark_ready=True, check_files=True)
    print(
        json.dumps(
            {
                "images": len(samples),
                "manifest_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "output": str(output),
            }
        )
    )


if __name__ == "__main__":
    prepare(ROOT / "artifacts/private/state-audit-additional-v2/manifest.json")
