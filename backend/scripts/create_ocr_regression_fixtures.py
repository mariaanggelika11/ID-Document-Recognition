"""Author clearly fictitious label-layout specimens; these are not official card designs."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size):
    path = next((p for p in FONT_PATHS if Path(p).exists()), None)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)


def maryland(output):
    image = Image.new("RGB", (1600, 1020), "#f2f5f8")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((32, 56, 1568, 982), radius=34, fill="#fffbee", outline="#8996a4", width=3)
    # Abstract background: deliberately not a reproduction of Maryland security art.
    for x in range(50, 1500, 190):
        draw.rectangle((x, 60, x + 80, 975), fill="#faf0ec" if x % 3 else "#ecf5fa")
    draw.text((67, 13), "SYNTHETIC REGRESSION SPECIMEN - NOT VALID FOR IDENTIFICATION", font=font(27), fill="#333333")
    draw.text((70, 103), "MARYLAND", font=font(67), fill="#283850")
    draw.text((70, 180), "Driver's License", font=font(36), fill="#283850")
    draw.text((1120, 170), "DL", font=font(34), fill="#283850")
    draw.rounded_rectangle((70, 300, 435, 690), radius=20, fill="#e3e7ec")
    draw.text((120, 470), "NO PORTRAIT", font=font(31), fill="#697583")
    # A decorative serial and an unlabeled duplicate date must not become the license number.
    draw.text((65, 720), "999999999999", font=font(21), fill="#88929f")
    draw.text((1260, 326), "05/25/1990", font=font(26), fill="#596578")

    def pair(label, value, x, y, size=33):
        draw.text((x, y), label, font=font(25), fill="#873d4c")
        if value:
            draw.text((x, y + 38), value, font=font(size), fill="#172238")

    pair("Customer identifier", "MD-12345678901", 490, 230, 42)
    pair("Family name", "SAMPLE", 490, 355, 39)
    pair("Given names", "JOHN DOE", 490, 450, 39)
    pair("Address", "123 LONG EXAMPLE NAME ST 1000", 490, 545)
    draw.text((490, 625), "ANYTOWN MD 20650", font=font(33), fill="#172238")
    pair("Date of birth", "05/25/1990", 490, 720)
    pair("Sex", "M", 750, 720)
    pair("Height", "5'10\"", 850, 720)
    pair("Weight", "180", 1010, 720)
    pair("Date of exp", "10/01/2033", 1190, 720)
    pair("Restrictions", "T", 490, 845)
    pair("Endorsements", "", 850, 845)
    pair("Date of issue", "10/01/2025", 1190, 845)
    draw.text((70, 931), "NOT VALID FOR IDENTIFICATION - SYNTHETIC DATA ONLY", font=font(26), fill="#283850")
    path = output / "maryland-label-columns.png"
    image.save(path)
    return {
        "id": "maryland-label-columns",
        "image_path": path.name,
        "jurisdiction": "MD",
        "layout_id": "synthetic-label-columns-not-official-design",
        "data_category": "synthetic",
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "MD",
            "fields": {
                "license_number": "MD-12345678901",
                "last_name": "SAMPLE",
                "given_names": "JOHN DOE",
                "first_name": None,
                "middle_name": None,
                "date_of_birth": "1990-05-25",
                "expiration_date": "2033-10-01",
                "issue_date": "2025-10-01",
                "sex": "M",
                "height": "5'10\"",
                "weight": "180",
                "street_address": "123 LONG EXAMPLE NAME ST 1000",
                "city": "ANYTOWN",
                "state": "MD",
                "zip_code": "20650",
                "license_class": None,
                "restrictions": "T",
                "endorsements": None,
            },
        },
    }


def texas(output):
    image = Image.new("RGB", (1300, 1000), "#fffdf5")
    draw = ImageDraw.Draw(image)
    draw.text((45, 20), "SYNTHETIC TEST - NOT VALID FOR IDENTIFICATION", font=font(28), fill="#3e495b")
    draw.text((50, 90), "TEXAS", font=font(65), fill="#2e3b55")
    draw.text((50, 175), "DRIVER LICENSE", font=font(39), fill="#2e3b55")
    # Different reading order and inline labels, with residence outside the issuer state.
    lines = [
        "DLN TX-00098765",
        "Last Name: EXAMPLE",
        "First Name: ALEX",
        "DOB 08/21/1987",
        "Date of Issue: 11/04/2023",
        "Expires: 11/04/2031",
        "Residence Address: 45 SECOND EXAMPLE RD",
        "OTHER CITY WA 98101",
        "Sex F     Height 5'07\"     Weight 145",
        "CLASS C",
    ]
    for index, text in enumerate(lines):
        draw.text((55, 265 + index * 65), text, font=font(34), fill="#172238")
    path = output / "texas-inline-rows.png"
    image.save(path)
    return {
        "id": "texas-inline-rows",
        "image_path": path.name,
        "jurisdiction": "TX",
        "layout_id": "synthetic-inline-rows-not-official-design",
        "data_category": "synthetic",
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "TX",
            "fields": {
                "license_number": "TX-00098765",
                "last_name": "EXAMPLE",
                "first_name": "ALEX",
                "given_names": None,
                "middle_name": None,
                "date_of_birth": "1987-08-21",
                "issue_date": "2023-11-04",
                "expiration_date": "2031-11-04",
                "street_address": "45 SECOND EXAMPLE RD",
                "city": "OTHER CITY",
                "state": "WA",
                "zip_code": "98101",
                "sex": "F",
                "height": "5'7\"",
                "weight": "145",
                "license_class": "C",
            },
        },
    }


def create(output):
    output.mkdir(parents=True, exist_ok=True)
    samples = [maryland(output), texas(output)]
    for sample in samples:
        sample["prediction_path"] = "predictions/" + sample["id"] + ".json"
    manifest = {"schema_version": "1.0", "purpose": "actual_ocr_regression_synthetic_only", "samples": samples}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tests/fixtures/ocr-regression")
    args = parser.parse_args()
    create(args.output)
    print("Created two clearly synthetic image specimens and annotation manifest; no real identity documents used.")
