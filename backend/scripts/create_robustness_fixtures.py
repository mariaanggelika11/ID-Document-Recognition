"""Author varied, clearly synthetic credentials for repeatable OCR stress checks.

These are schematic test layouts, never reproductions of official card designs.
All values are fictitious annotations. They are never imported by production code.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from create_ocr_regression_fixtures import font
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PROFILES = [
    {
        "id": "california-separated-name-labels",
        "state": "CA",
        "state_name": "CALIFORNIA",
        "layout": "abbreviated_columns",
        "fields": {"license_number": "C00912233", "first_name": "ANNE-MARIE", "last_name": "O'NEILL"},
        "dob": "01/17/1989",
        "exp": "04/30/2034",
        "tint": "#f4f6ec",
    },
    {
        "id": "new-york-numbered-given-names",
        "state": "NY",
        "state_name": "NEW YORK",
        "layout": "numbered_rows",
        "fields": {"license_number": "N00124567", "given_names": "LUCIA MARIA", "last_name": "DE LA CRUZ"},
        "dob": "09/23/1992",
        "exp": "02/28/2035",
        "tint": "#f3eef5",
    },
    {
        "id": "florida-stacked-family-suffix",
        "state": "FL",
        "state_name": "FLORIDA",
        "layout": "stacked_columns",
        "fields": {
            "license_number": "F00455781",
            "given_names": "ELENA ROSE",
            "last_name": "VAN DER MEER",
            "name_suffix": "JR",
        },
        "dob": "03/11/1986",
        "exp": "07/20/2033",
        "tint": "#f4f0e7",
    },
    {
        "id": "texas-inline-hyphenated-family",
        "state": "TX",
        "state_name": "TEXAS",
        "layout": "inline_rows",
        "fields": {"license_number": "T00887561", "first_name": "AVERY", "last_name": "SMITH-JONES"},
        "dob": "12/05/1995",
        "exp": "08/19/2034",
        "tint": "#edf5f4",
    },
    {
        "id": "washington-two-columns-givens",
        "state": "WA",
        "state_name": "WASHINGTON",
        "layout": "separated_columns",
        "fields": {"license_number": "W00781244", "given_names": "KAI LI", "last_name": "ST JOHN"},
        "dob": "06/14/1991",
        "exp": "11/16/2032",
        "tint": "#edf0f7",
    },
    {
        "id": "virginia-preserved-full-name",
        "state": "VA",
        "state_name": "VIRGINIA",
        "layout": "full_name_rows",
        "fields": {"license_number": "V00345678", "full_name": "MORGAN ELLIS PARKER"},
        "dob": "10/26/1988",
        "exp": "09/17/2036",
        "tint": "#f5eded",
    },
]


def _text(draw, x, y, text, size=40, color="#182b40"):
    draw.text((x, y), text, font=font(size), fill=color)


def _pair(draw, x, y, label, value, *, value_size=43):
    _text(draw, x, y, label, 30, "#665368")
    _text(draw, x, y + 43, value, value_size)


def render_card(profile):
    image = Image.new("RGB", (1600, 1000), "#dfe5e9")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, 1580, 980), radius=35, fill=profile["tint"], outline="#5d6d7b", width=4)
    _text(draw, 60, 37, "SYNTHETIC TEST SPECIMEN - NOT VALID FOR IDENTIFICATION", 27, "#485768")
    _text(draw, 70, 102, profile["state_name"], 65)
    _text(draw, 70, 187, "DRIVER LICENSE", 40)
    draw.line((70, 249, 1515, 249), fill="#a8b3bf", width=2)
    layout, fields = profile["layout"], profile["fields"]
    if layout == "abbreviated_columns":
        _pair(draw, 85, 290, "DL NUMBER", fields["license_number"])
        _pair(draw, 85, 410, "LN", fields["last_name"], value_size=49)
        _pair(draw, 800, 410, "FN", fields["first_name"], value_size=49)
        _pair(draw, 85, 570, "DOB", profile["dob"])
        _pair(draw, 800, 570, "EXP", profile["exp"])
    elif layout == "numbered_rows":
        rows = [
            ("4d. LICENSE NUMBER", fields["license_number"]),
            ("1. SURNAME", fields["last_name"]),
            ("2. GIVEN NAMES", fields["given_names"]),
            ("3. DATE OF BIRTH", profile["dob"]),
            ("4b. EXPIRATION DATE", profile["exp"]),
        ]
        for index, (label, value) in enumerate(rows):
            _text(draw, 85, 292 + index * 94, label + ": " + value, 41)
    elif layout == "stacked_columns":
        _pair(draw, 85, 286, "Customer identifier", fields["license_number"])
        _pair(draw, 85, 408, "Family name", fields["last_name"])
        _pair(draw, 85, 530, "Given names", fields["given_names"])
        _pair(draw, 950, 408, "Suffix", fields["name_suffix"])
        _pair(draw, 950, 530, "Date of birth", profile["dob"])
        _pair(draw, 950, 652, "Date of exp", profile["exp"])
    elif layout == "inline_rows":
        for index, (label, value) in enumerate(
            [
                ("DLN", fields["license_number"]),
                ("Last name", fields["last_name"]),
                ("First name", fields["first_name"]),
                ("DOB", profile["dob"]),
                ("Expires", profile["exp"]),
            ]
        ):
            _text(draw, 90, 295 + index * 93, label + ": " + value, 43)
    elif layout == "separated_columns":
        _pair(draw, 85, 288, "License number", fields["license_number"])
        _pair(draw, 85, 420, "Surname", fields["last_name"], value_size=49)
        _pair(draw, 800, 420, "Given names", fields["given_names"], value_size=49)
        _pair(draw, 85, 590, "Birth date", profile["dob"])
        _pair(draw, 800, 590, "Expiration date", profile["exp"])
    else:
        _pair(draw, 85, 290, "License no", fields["license_number"])
        _pair(draw, 85, 420, "Full name", fields["full_name"], value_size=48)
        _pair(draw, 85, 590, "DOB", profile["dob"])
        _pair(draw, 800, 590, "EXP", profile["exp"])
    _text(draw, 90, 820, "ADDRESS: 84 FICTIONAL EXAMPLE RD", 32)
    _text(draw, 90, 870, "TEST CITY OR 97035", 32)
    _text(draw, 90, 935, "ALL VALUES ARE FICTITIOUS - NO PORTRAIT - NO SECURITY FEATURES", 25, "#5d6875")
    return image


def framed_perspective(image):
    canvas = np.full((1400, 2000, 3), (61, 69, 75), dtype=np.uint8)
    source = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    points = np.float32([[0, 0], [1599, 0], [1599, 999], [0, 999]])
    destination = np.float32([[370, 250], [1630, 300], [1580, 1110], [330, 1040]])
    matrix = cv2.getPerspectiveTransform(points, destination)
    warped = cv2.warpPerspective(source, matrix, (2000, 1400))
    mask = cv2.warpPerspective(np.full((1000, 1600), 255, np.uint8), matrix, (2000, 1400))
    canvas[mask > 0] = warped[mask > 0]
    image = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    _text(draw, 450, 100, "EXAMPLE NEWS | A credential design demonstration", 32, "#ffffff")
    _text(draw, 450, 1190, "A fictional sample was photographed for this article.", 30, "#ffffff")
    return image


def create(output, *, conditions=None):
    output.mkdir(parents=True, exist_ok=True)
    requested = set(conditions or ("clean", "camera_light", "framed_perspective", "rotated"))
    samples = []
    for index, profile in enumerate(PROFILES):
        card = render_card(profile)
        for condition in ("clean", "camera_light", "framed_perspective", "rotated"):
            if condition not in requested:
                continue
            rotation = (90, 180, 270)[index % 3] if condition == "rotated" else 0
            if condition == "camera_light":
                image = ImageEnhance.Brightness(card).enhance(0.78)
                image = image.filter(ImageFilter.GaussianBlur(0.45)).rotate(3.0, expand=True, fillcolor="#dce2e6")
            elif condition == "framed_perspective":
                image = framed_perspective(card)
            elif condition == "rotated":
                image = card.rotate(rotation, expand=True)
            else:
                image = card
            sample_id = profile["id"] + "-" + condition
            path = output / (sample_id + (".png" if condition == "clean" else ".jpg"))
            image.save(path, quality=80 if condition == "camera_light" else 94)
            expected = dict(profile["fields"])
            expected["date_of_birth"] = _iso(profile["dob"])
            expected["expiration_date"] = _iso(profile["exp"])
            samples.append(
                {
                    "id": sample_id,
                    "image_path": path.name,
                    "layout": profile["layout"],
                    "condition": condition,
                    "rotation_degrees_counterclockwise": rotation,
                    "data_category": "authored_synthetic",
                    "expected": {
                        "issuing_jurisdiction": profile["state"],
                        "document_type": "US_DRIVER_LICENSE",
                        "fields": expected,
                    },
                    "name_fields": [key for key in profile["fields"] if "name" in key],
                    "expected_absent_name_fields": [
                        key
                        for key in ("first_name", "middle_name", "given_names", "last_name")
                        if key not in profile["fields"]
                    ],
                }
            )
    manifest = {
        "schema_version": "1.0",
        "purpose": "general_ocr_robustness_synthetic_only",
        "notice": "Authored layouts and simulated conditions do not validate real state-design coverage or arbitrary photos.",
        "samples": samples,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def _iso(value):
    month, day, year = value.split("/")
    return f"{year}-{month}-{day}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tests/fixtures/robustness")
    parser.add_argument("--conditions", nargs="+", choices=["clean", "camera_light", "framed_perspective", "rotated"])
    args = parser.parse_args()
    manifest = create(args.output, conditions=args.conditions)
    print(f"Created {len(manifest['samples'])} synthetic variants across six schematic layouts; no portraits.")
