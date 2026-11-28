"""Author synthetic transfer probes before final configuration is frozen.

Six new identities reuse known schematic layouts; three use new schematic
layouts. These are assistant-authored probes, not official designs, independent
human annotations, camera-real images or a representative population holdout.
"""

import argparse
import copy
import hashlib
import json
from pathlib import Path

from create_ocr_regression_fixtures import font
from create_robustness_fixtures import PROFILES, _iso, render_card
from PIL import Image, ImageDraw


def text(draw, x, y, value, size=36):
    draw.text((x, y), value, font=font(size), fill="#142f46")


def pair(draw, x, y, label, value, label_size=26, value_size=40):
    text(draw, x, y, label, label_size)
    text(draw, x, y + 40, value, value_size)


def new_layouts():
    image = Image.new("RGB", (1100, 1550), "#f4f1e7")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((15, 15, 1085, 1535), radius=30, outline="#54708b", width=4)
    text(draw, 55, 45, "SYNTHETIC SPECIMEN - NOT A VALID DOCUMENT", 24)
    text(draw, 55, 110, "NEVADA", 58)
    text(draw, 55, 190, "DRIVER LICENSE", 40)
    pair(draw, 60, 315, "CUSTOMER IDENTIFIER", "N00004827")
    pair(draw, 60, 475, "FAMILY NAME", "D'ANGELO")
    pair(draw, 60, 650, "GIVEN NAMES", "AMÉLIE INÈS")
    pair(draw, 60, 865, "DATE OF BIRTH", "04/18/1990")
    pair(draw, 580, 865, "EXPIRATION DATE", "04/18/2034")
    text(draw, 60, 1125, "ADDRESS: 572 IMAGINARY WAY", 32)
    text(draw, 60, 1190, "EXAMPLE CITY AZ 85001", 32)
    text(draw, 60, 1445, "FICTIONAL VALUES - NO PORTRAIT", 27)
    yield (
        "portrait_grid",
        "NV",
        image,
        {
            "license_number": "N00004827",
            "given_names": "AMÉLIE INÈS",
            "last_name": "D'ANGELO",
            "date_of_birth": "1990-04-18",
            "expiration_date": "2034-04-18",
        },
    )

    image = Image.new("RGB", (1700, 1000), "#edf2f5")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((15, 15, 1685, 985), radius=28, outline="#54708b", width=4)
    text(draw, 50, 35, "SYNTHETIC SPECIMEN - NOT VALID FOR IDENTIFICATION", 26)
    text(draw, 50, 105, "DISTRICT OF COLUMBIA", 55)
    text(draw, 50, 180, "DRIVER LICENSE", 39)
    rows = [
        ("LICENSE NUMBER", "D000003177", 285),
        ("SURNAME", "DE SOUZA-COSTA", 390),
        ("GIVEN NAMES", "SOFIA MARIA", 495),
        ("BIRTH DATE", "09/26/1988", 600),
        ("EXPIRES", "09/26/2036", 705),
    ]
    for label, value, y in rows:
        text(draw, 70, y, label, 33)
        text(draw, 625, y, value, 42)
    text(draw, 70, 875, "ALL VALUES FICTITIOUS - NO PORTRAIT", 28)
    yield (
        "wide_label_value_rows",
        "DC",
        image,
        {
            "license_number": "D000003177",
            "given_names": "SOFIA MARIA",
            "last_name": "DE SOUZA-COSTA",
            "date_of_birth": "1988-09-26",
            "expiration_date": "2036-09-26",
        },
    )

    image = Image.new("RGB", (1400, 900), "#f4f5eb")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((15, 15, 1385, 885), radius=28, outline="#54708b", width=4)
    text(draw, 45, 32, "SYNTHETIC SPECIMEN - NOT A VALID ID", 26)
    text(draw, 45, 100, "MICHIGAN DRIVER'S LICENSE", 46)
    text(draw, 65, 220, "LICENSE NUMBER: M00I1S5B8", 39)
    pair(draw, 65, 345, "FIRST NAME", "ELI-JAMES")
    pair(draw, 730, 345, "LAST NAME", "O'BRIEN")
    text(draw, 65, 535, "DOB: 11/23/1994", 38)
    text(draw, 730, 535, "EXP: 11/23/2034", 38)
    pair(draw, 65, 640, "SUFFIX", "III", value_size=36)
    text(draw, 65, 815, "FICTIONAL VALUES - NO PORTRAIT", 27)
    yield (
        "compact_dual_name_date_rows",
        "MI",
        image,
        {
            "license_number": "M00I1S5B8",
            "first_name": "ELI-JAMES",
            "last_name": "O'BRIEN",
            "name_suffix": "III",
            "date_of_birth": "1994-11-23",
            "expiration_date": "2034-11-23",
        },
    )


def create(output):
    output.mkdir(parents=True, exist_ok=True)
    samples = []

    def add(key, state, layout, protocol, image, fields):
        path = output / (key + ".png")
        image.save(path)
        samples.append(
            {
                "id": key,
                "subject_group": key,
                "image_path": path.name,
                "image_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "source_kind": "synthetic",
                "jurisdiction": state,
                "layout_id": layout,
                "protocol": protocol,
                "condition": "authored_clear",
                "split": "test",
                "annotation_status": "authored",
                "expected": {"document_type": "US_DRIVER_LICENSE", "issuing_jurisdiction": state, "fields": fields},
            }
        )

    replacements = [
        {"license_number": "C00046783", "first_name": "DANIELLE", "last_name": "CAMPBELL"},
        {"license_number": "N00918642", "given_names": "NORA ESTELLE", "last_name": "DE WINTER"},
        {"license_number": "F00731869", "given_names": "THEO JAMES", "last_name": "VAN DIJK", "name_suffix": "II"},
        {"license_number": "T00472168", "first_name": "LEONA", "last_name": "MARTIN-REED"},
        {"license_number": "W00351892", "given_names": "ARI FINN", "last_name": "ST CLAIR"},
        {"license_number": "V00179283", "full_name": "JAMIE WREN FOSTER"},
    ]
    for index, (original, values) in enumerate(zip(PROFILES, replacements)):
        profile = copy.deepcopy(original)
        profile.update(fields=values, dob="02/24/1993", exp="02/24/2035")
        fields = dict(values, date_of_birth=_iso(profile["dob"]), expiration_date=_iso(profile["exp"]))
        add(
            f"transfer-known-{index + 1}",
            profile["state"],
            profile["layout"],
            "known_layout_new_card",
            render_card(profile),
            fields,
        )
    for index, (layout, state, image, fields) in enumerate(new_layouts()):
        add(f"transfer-unseen-{index + 1}", state, layout, "unseen_layout", image, fields)
    manifest = {
        "schema_version": "transfer-probes-1",
        "configuration_tuning_allowed": False,
        "notice": "Nine assistant-authored synthetic transfer probes. No official layout or real identity; not independent human-reviewed ground truth. Test outcomes must not be used to retune the evaluated configuration.",
        "samples": samples,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = create(args.output)
    print(f"Authored {len(result['samples'])} synthetic transfer probes. Do not tune on test outcomes.")
