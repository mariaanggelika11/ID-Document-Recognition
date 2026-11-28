"""Author address development cards; no real identity data or official artwork.

Text and coordinates are fixed before OCR. These are authored annotations, not
human-verified ground truth and not independent evaluation holdouts.
"""

import argparse
import hashlib
import json
from pathlib import Path

from create_ocr_regression_fixtures import font
from PIL import Image, ImageDraw

CASES = [
    (
        "leading-zero-unit",
        ["001 NORTH EXAMPLE RD", "APT 4B", "NEW YORK NY 00123"],
        {
            "street_address": "001 NORTH EXAMPLE RD",
            "address_line_2": "APT 4B",
            "city": "NEW YORK",
            "state": "NY",
            "zip_code": "00123",
        },
    ),
    (
        "wrapped-street-suite",
        ["123 LONG", "EXAMPLE ROAD", "SUITE 005", "LOS ALTOS CA 94022-0042"],
        {
            "street_address": "123 LONG EXAMPLE ROAD",
            "address_line_2": "SUITE 005",
            "city": "LOS ALTOS",
            "state": "CA",
            "zip_code": "94022-0042",
        },
    ),
    (
        "po-box",
        ["P.O. BOX 00127", "AGAWAM MA 01001"],
        {
            "street_address": "P.O. BOX 00127",
            "address_line_2": None,
            "city": "AGAWAM",
            "state": "MA",
            "zip_code": "01001",
        },
    ),
    (
        "fused-po-box",
        ["POBOX 00128", "AGAWAM MA 01001-0003"],
        {
            "street_address": "POBOX 00128",
            "address_line_2": None,
            "city": "AGAWAM",
            "state": "MA",
            "zip_code": "01001-0003",
        },
    ),
    (
        "missing-state",
        ["123 EXAMPLE RD", "UNIT 04", "BOSTON 02108"],
        {
            "street_address": "123 EXAMPLE RD",
            "address_line_2": "UNIT 04",
            "city": "BOSTON",
            "state": None,
            "zip_code": "02108",
        },
    ),
    (
        "inline-unit",
        ["123 EXAMPLE ROAD APT 6C", "PORTLAND OR 97204"],
        {
            "street_address": "123 EXAMPLE ROAD",
            "address_line_2": "APT 6C",
            "city": "PORTLAND",
            "state": "OR",
            "zip_code": "97204",
        },
    ),
]


def create(directory):
    directory.mkdir(parents=True, exist_ok=True)
    samples = []
    for index, (sample_id, address_rows, address_expected) in enumerate(CASES):
        image = Image.new("RGB", (1600, 1100), "#fffdf4")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((15, 15, 1585, 1085), radius=25, outline="#465a71", width=3)
        tokens, field_ids = [], {}

        def text(key, x, y, content, size=40, fields=()):
            selected = font(size)
            draw.text((x, y), content, font=selected, fill="#142d43")
            left, top, right, bottom = draw.textbbox((x, y), content, font=selected)
            tokens.append(
                {"id": key, "text": content, "bbox": [[left, top], [right, top], [right, bottom], [left, bottom]]}
            )
            for field in fields:
                field_ids.setdefault(field, []).append(key)

        identifier = f"000028{31 + index}"
        text("specimen", 65, 35, "AUTHORED DEVELOPMENT SPECIMEN - NOT VALID FOR IDENTIFICATION", 25)
        text("issuer", 70, 95, "COLORADO", 60)
        text("title", 70, 175, "DRIVER LICENSE", 42)
        text("number", 80, 275, "License number: " + identifier, fields=("license_number",))
        text("family", 80, 365, "Surname: EXAMPLE", fields=("last_name",))
        text("given", 820, 365, "Given names: ALEX JO", fields=("given_names",))
        text("address-label", 80, 470, "Address", 33)
        for row, content in enumerate(address_rows):
            fields = [
                key for key, value in address_expected.items() if value and (content in value or value in content)
            ]
            text("address-" + str(row), 80, 520 + row * 54, content, 40, fields)
        text("dob", 80, 850, "DOB: 04/13/1988", fields=("date_of_birth",))
        text("expiry", 820, 850, "EXP: 05/17/2037", fields=("expiration_date",))
        text("footer", 80, 1000, "FICTITIOUS ANNOTATIONS - NO PORTRAIT - SCHEMATIC LAYOUT", 25)
        path = directory / (sample_id + ".png")
        image.save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        oracle_path = directory / (sample_id + ".oracle.json")
        oracle = {
            "annotation_status": "authored",
            "reviewers": [],
            "author": Path(__file__).name,
            "image_sha256": digest,
            "coordinate_space": "original_exif_oriented",
            "tokens": tokens,
            "field_token_ids": field_ids,
        }
        oracle_path.write_text(json.dumps(oracle, indent=2) + "\n")
        expected = {
            "license_number": identifier,
            "last_name": "EXAMPLE",
            "given_names": "ALEX JO",
            "date_of_birth": "1988-04-13",
            "expiration_date": "2037-05-17",
            **address_expected,
        }
        samples.append(
            {
                "id": sample_id,
                "card_group": "authored-address-identity-" + str(index + 1),
                "issuing_state": "CO",
                "layout_id": "authored-address-block-v1",
                "source_kind": "synthetic",
                "capture_mode": "digital_render",
                "conditions": ["clear"],
                "image_path": path.name,
                "image_sha256": digest,
                "split": "development",
                "readability": "readable",
                "annotation": {"status": "authored", "reviewers": [], "author": Path(__file__).name},
                "authorization": {
                    "status": "approved",
                    "reference": "repo-authored",
                    "source": "backend/scripts/" + Path(__file__).name,
                    "license": "project-authored",
                    "evaluation_permitted": True,
                },
                "expected": {
                    "document_type": "US_DRIVER_LICENSE",
                    "issuing_jurisdiction": "CO",
                    "fields": expected,
                    "field_visibility": {key: "readable" if value else "not_printed" for key, value in expected.items()}
                    | {"issuing_jurisdiction": "readable"},
                    "given_name_field": "given_names",
                },
                "diagnostics": {"oracle_path": oracle_path.name, "manual_crop": [15, 15, 1585, 1085]},
            }
        )
    manifest = {"schema_version": "1.0", "dataset_id": "authored-multiline-address-development-v1", "samples": samples}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(
        f"Created {len(create(args.output)['samples'])} authored address development cards; no official designs or real photos."
    )
