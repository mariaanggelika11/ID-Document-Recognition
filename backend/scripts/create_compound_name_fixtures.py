"""Author fixed name-boundary development probes, not official ID designs.

Oracle tokens come from the renderer, so their status is authored, never human
verified. Their parser results must stay separate from actual image OCR results.
"""

import argparse
import hashlib
import json
from pathlib import Path

from create_ocr_regression_fixtures import font
from PIL import Image, ImageDraw

CASES = [
    ("compound-prefix", "inline", "given_names", "MIRA JO", "HEIGHT-SMITH"),
    ("apostrophe-boundary", "stacked", "first_name", "IAN", "O'HAIR"),
    ("attribute-word-prefix", "right", "given_names", "NOA ALIX", "CLASS-MOREAU"),
    ("compound-suffix", "inline", "given_names", "LEO MARIN", "DU-HAIR"),
    ("unicode-boundary", "stacked", "given_names", "LÉA INÈS", "ÉHEIGHT"),
    ("given-compound", "inline", "first_name", "CLASS-JEAN", "VAN VELDEN"),
]


def create(directory):
    directory.mkdir(parents=True, exist_ok=True)
    samples = []
    for index, (sample_id, layout, given_key, given, family) in enumerate(CASES):
        image = Image.new("RGB", (1600, 1000), "#fffdf4")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((15, 15, 1585, 985), radius=25, outline="#465a71", width=3)
        tokens, field_ids = [], {}

        def text(key, x, y, content, size=42, field=None):
            selected_font = font(size)
            draw.text((x, y), content, font=selected_font, fill="#142d43")
            left, top, right, bottom = draw.textbbox((x, y), content, font=selected_font)
            tokens.append(
                {"id": key, "text": content, "bbox": [[left, top], [right, top], [right, bottom], [left, bottom]]}
            )
            if field:
                field_ids.setdefault(field, []).append(key)

        identifier = f"000014{73 + index}"
        text("specimen", 65, 35, "AUTHORED DEVELOPMENT SPECIMEN - NOT VALID FOR IDENTIFICATION", 25)
        text("issuer", 70, 92, "COLORADO", 64)
        text("title", 70, 180, "DRIVER LICENSE", 44)
        text("number", 80, 285, "License number: " + identifier, field="license_number")
        given_label = "First name" if given_key == "first_name" else "Given names"
        if layout == "inline":
            text("family", 80, 410, "Surname: " + family, field="last_name")
            text("given", 80, 535, given_label + ": " + given, field=given_key)
        elif layout == "stacked":
            text("family-label", 80, 390, "Family name", 31)
            text("family", 80, 437, family, 46, "last_name")
            text("given-label", 820, 390, given_label, 31)
            text("given", 820, 437, given, 46, given_key)
        else:
            text("family-label", 80, 410, "Surname", 35)
            text("family", 380, 410, family, 44, "last_name")
            text("given-label", 80, 535, given_label, 35)
            text("given", 380, 535, given, 44, given_key)
        text("dob", 80, 700, "DOB: 04/13/1988", field="date_of_birth")
        text("expiry", 820, 700, "EXP: 05/17/2037", field="expiration_date")
        text("footer", 80, 890, "FICTITIOUS ANNOTATIONS - NO PORTRAIT - SCHEMATIC LAYOUT", 26)
        path = directory / (sample_id + ".png")
        image.save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        oracle_path = directory / (sample_id + ".oracle.json")
        oracle = {
            "annotation_status": "authored",
            "reviewers": [],
            "author": "create_compound_name_fixtures.py",
            "image_sha256": digest,
            "coordinate_space": "original_exif_oriented",
            "tokens": tokens,
            "field_token_ids": field_ids,
        }
        oracle_path.write_text(json.dumps(oracle, indent=2, ensure_ascii=False) + "\n")
        expected = {
            "license_number": identifier,
            given_key: given,
            "last_name": family,
            "date_of_birth": "1988-04-13",
            "expiration_date": "2037-05-17",
            "license_class": None,
            "height": None,
            "hair_color": None,
        }
        samples.append(
            {
                "id": sample_id,
                "card_group": "authored-compound-identity-" + str(index + 1),
                "issuing_state": "CO",
                "layout_id": "authored-name-boundary-" + layout + "-v1",
                "source_kind": "synthetic",
                "capture_mode": "digital_render",
                "conditions": ["clear"],
                "image_path": path.name,
                "image_sha256": digest,
                "split": "development",
                "readability": "readable",
                "annotation": {"status": "authored", "reviewers": [], "author": "create_compound_name_fixtures.py"},
                "authorization": {
                    "status": "approved",
                    "reference": "repo-authored",
                    "source": "backend/scripts/create_compound_name_fixtures.py",
                    "license": "project-authored",
                    "evaluation_permitted": True,
                },
                "expected": {
                    "document_type": "US_DRIVER_LICENSE",
                    "issuing_jurisdiction": "CO",
                    "fields": expected,
                    "field_visibility": {
                        key: "readable" if value is not None else "not_printed" for key, value in expected.items()
                    }
                    | {"issuing_jurisdiction": "readable"},
                    "given_name_field": given_key,
                },
                "diagnostics": {"oracle_path": oracle_path.name, "manual_crop": [15, 15, 1585, 985]},
            }
        )
    manifest = {"schema_version": "1.0", "dataset_id": "authored-name-boundary-development-v1", "samples": samples}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = create(args.output)
    print(
        f"Created {len(manifest['samples'])} authored development cards across three schematic layouts; no actual photos or official designs."
    )
