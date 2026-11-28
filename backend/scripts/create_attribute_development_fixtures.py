"""Author three new generic attribute cards; no OCR/model imports or official art.

These fictitious development inputs supplement attribute coverage separately
from the frozen 45-image paired cohort. They are not an independent holdout.
"""

import argparse
import hashlib
import json
from pathlib import Path

from create_ocr_regression_fixtures import font
from PIL import Image, ImageDraw

CASES = (
    {
        "first_name": "NORA",
        "middle_name": "JO",
        "last_name": "EXAMPLE",
        "sex": "F",
        "license_class": "C",
        "eye_color": "BRO",
        "hair_color": "BRN",
        "height": "5'6\"",
        "weight": "140",
        "restrictions": "A",
        "endorsements": "N",
    },
    {
        "first_name": "ELIAN",
        "last_name": "FICTIVE",
        "sex": "M",
        "license_class": "B",
        "eye_color": "BLU",
        "hair_color": "BLK",
        "height": "6'1\"",
        "weight": "185",
        "restrictions": "B",
        "endorsements": "S",
    },
    {
        "first_name": "RIVER",
        "last_name": "TESTCASE",
        "sex": "X",
        "license_class": "D",
        "eye_color": "GRN",
        "hair_color": "GRY",
        "height": "5'9\"",
        "weight": "160",
        "restrictions": "NONE",
        "endorsements": "H",
    },
)


def _save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    path.chmod(0o600)


def create(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    samples = []
    for index, attributes in enumerate(CASES, 1):
        sample_id = f"synthetic-attribute-development-{index}"
        fields = {
            "license_number": f"CO0000610{index}",
            **attributes,
            "date_of_birth": f"198{index}-04-13",
            "issue_date": "2024-06-18",
            "expiration_date": "2034-06-18",
            "street_address": f"00{index} FICTIONAL EXAMPLE RD",
            "city": "TEST VILLAGE",
            "state": "CO",
            "zip_code": "80015",
            "document_discriminator": f"0090000010{index}",
        }
        raw = {
            **fields,
            "date_of_birth": f"04/13/198{index}",
            "issue_date": "06/18/2024",
            "expiration_date": "06/18/2034",
            "issuing_jurisdiction": "COLORADO",
        }
        image = Image.new("RGB", (2000, 1350), "#f8fbff")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((20, 20, 1980, 1330), radius=28, outline="#6f8299", width=3)
        tokens, field_ids = [], {}

        def text(key, x, y, content, size=43, names=()):
            selected = font(size)
            draw.text((x, y), content, font=selected, fill="#172c43")
            left, top, right, bottom = draw.textbbox((x, y), content, font=selected)
            tokens.append(
                {"id": key, "text": content, "bbox": [[left, top], [right, top], [right, bottom], [left, bottom]]}
            )
            for field in names:
                field_ids.setdefault(field, []).append(key)

        text("notice", 75, 45, "SYNTHETIC DEVELOPMENT SPECIMEN - NOT VALID FOR IDENTIFICATION", 31)
        text("issuer", 75, 105, "COLORADO", 66, ("issuing_jurisdiction",))
        text("document", 75, 185, "DRIVER LICENSE", 43)
        left_rows = [("License number", "license_number"), ("Last name", "last_name"), ("First name", "first_name")]
        if "middle_name" in fields:
            left_rows.append(("Middle name", "middle_name"))
        left_rows += [
            ("Address", "street_address"),
            (None, "locality"),
            ("Date of birth", "date_of_birth"),
            ("Date of issue", "issue_date"),
            ("Date of exp", "expiration_date"),
        ]
        for row, (label, key) in enumerate(left_rows):
            if key == "locality":
                text(key, 75, 285 + row * 100, "TEST VILLAGE CO 80015", 43, ("city", "state", "zip_code"))
            else:
                text(key, 75, 285 + row * 100, f"{label}: {raw[key]}", 43, (key,))
        right_rows = [
            ("Sex", "sex"),
            ("Class", "license_class"),
            ("Eyes", "eye_color"),
            ("Hair", "hair_color"),
            ("Height", "height"),
            ("Weight", "weight"),
            ("Restrictions", "restrictions"),
            ("Endorsements", "endorsements"),
            ("DD", "document_discriminator"),
        ]
        for row, (label, key) in enumerate(right_rows):
            text(key, 1160, 285 + row * 100, f"{label}: {raw[key]}", 43, (key,))
        text("footer", 75, 1250, "FICTITIOUS VALUES - NO PORTRAIT - NO OFFICIAL SECURITY ART - DEVELOPMENT ONLY", 29)
        image_path = directory / (sample_id + ".png")
        image.save(image_path)
        image_path.chmod(0o600)
        digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
        oracle_path = directory / (sample_id + ".oracle.json")
        _save_json(
            oracle_path,
            {
                "annotation_status": "authored",
                "author": Path(__file__).name,
                "reviewers": [],
                "image_sha256": digest,
                "coordinate_space": "original_exif_oriented",
                "tokens": tokens,
                "field_token_ids": field_ids,
            },
        )
        visibility = {key: "readable" for key in fields} | {"issuing_jurisdiction": "readable"}
        reasons = {}
        for key in ("given_names", "full_name"):
            fields[key] = None
            visibility[key] = "out_of_scope"
            reasons[key] = (
                "Renderer supplies separately labeled first/family components; composed name slots are not independent printed annotations."
            )
        for key in ("middle_name", "name_suffix", "address_line_2"):
            if key not in fields:
                fields[key] = None
                visibility[key] = "not_printed"
                reasons[key] = "This optional field is absent from this authored card."
        samples.append(
            {
                "id": sample_id,
                "card_group": sample_id + "-identity",
                "issuing_state": "CO",
                "layout_id": "authored-generic-attributes-two-columns-v1",
                "layout_provenance": "authored_schematic_not_official_state_design",
                "source_kind": "synthetic",
                "capture_mode": "digital_render",
                "conditions": ["clear"],
                "image_path": image_path.name,
                "image_sha256": digest,
                "split": "development",
                "readability": "readable",
                "annotation": {"status": "authored", "author": Path(__file__).name, "reviewers": []},
                "authorization": {
                    "status": "approved",
                    "reference": "project-authored-fictitious-development",
                    "source": "backend/scripts/" + Path(__file__).name,
                    "license": "Project-authored schematic test assets",
                    "evaluation_permitted": True,
                    "training_permitted": False,
                    "redistribution_permitted": True,
                },
                "expected": {
                    "document_type": "US_DRIVER_LICENSE",
                    "issuing_jurisdiction": "CO",
                    "given_name_field": "first_name",
                    "fields": fields,
                    "field_visibility": visibility,
                    "visibility_reasons": reasons,
                    "transcriptions": raw,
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
                            "issue_date",
                            "expiration_date",
                        ],
                        "evaluation_mode": "FRONT_ONLY",
                        "all_readable_fields_required": True,
                        "forbid_unprinted_values": True,
                    },
                },
                "diagnostics": {"oracle_path": oracle_path.name},
            }
        )
    manifest = {
        "schema_version": "1.0",
        "dataset_id": "supplemental-authored-attribute-development-v1",
        "purpose": "New supplemental attribute development inputs; separate from 45-image paired regression; not a holdout or official state-design benchmark.",
        "evaluation_protocol": {
            "kind": "development",
            "holdout_use": {"role": "development", "prior_evaluation_count": 0, "results_used_for_tuning": False},
        },
        "annotation_provenance": {
            "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "reference_method": "Fixed renderer values and token coordinates written before any OCR; no machine or human verification claim.",
            "real_id_and_under_21": "Excluded: no corresponding supported visual detectors.",
        },
        "samples": samples,
    }
    path = directory / "manifest.json"
    _save_json(path, manifest)
    return path, manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    path, manifest = create(args.output.resolve())
    print(
        json.dumps(
            {
                "manifest": str(path),
                "images": len(manifest["samples"]),
                "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "printed_field_annotations": sum(
                    value == "readable"
                    for sample in manifest["samples"]
                    for key, value in sample["expected"]["field_visibility"].items()
                    if key != "issuing_jurisdiction"
                ),
            }
        )
    )
