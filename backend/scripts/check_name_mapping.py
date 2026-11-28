"""Real local OCR checks for full-name/family-name reconciliation.

Images are authored, portrait-free test specimens. Expected names are consulted
only after inference, never by the production recognition pipeline.
"""

import argparse
import json
import mimetypes
import sys
import tempfile
from pathlib import Path

from create_ocr_regression_fixtures import font
from dotenv import load_dotenv
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("family-at-end", "AMINA NOOR HART", "HART", "AMINA NOOR"),
    ("compound-family-at-start", "DE LA CRUZ, ELENA ROSE", "DE LA CRUZ", "ELENA ROSE"),
    ("full-name-without-component-evidence", "MORGAN ELLIS PARKER", None, None),
    ("family-only-is-not-complete-name", "HART", "HART", None),
]


def create(directory):
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for key, full, family, _ in CASES:
        image = Image.new("RGB", (1300, 820), "#edf2f7")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((15, 15, 1285, 805), radius=24, fill="#fffdf6", outline="#7d8b9c", width=3)
        rows = [
            ("SYNTHETIC SPECIMEN - NOT VALID FOR IDENTIFICATION", 38, 22),
            ("VIRGINIA", 85, 50),
            ("DRIVER LICENSE", 158, 38),
            ("LICENSE NUMBER: V00993344", 245, 38),
            ("FULL NAME: " + full, 330, 38),
            ("LAST NAME: " + family, 415, 38) if family else ("SYNTHETIC DATA ONLY", 415, 24),
            ("DOB: 05/12/1987", 505, 38),
            ("EXP: 05/12/2035", 590, 38),
            ("ALL VALUES FICTITIOUS - NO PORTRAIT", 735, 23),
        ]
        for text, y, size in rows:
            draw.text((55, y), text, font=font(size), fill="#182b40")
        path = directory / (key + ".png")
        image.save(path)
        paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--fixtures", type=Path, default=Path(tempfile.gettempdir()) / "clearline-name-mapping-fixtures"
    )
    parser.add_argument("--app-root", type=Path, default=ROOT)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    sys.path.insert(0, str(args.app_root))
    from app.core.config import Settings
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    settings = Settings()
    service = RecognitionService(settings, PaddleEngine(settings))
    rows = []
    for (key, full, family, given), path in zip(CASES, create(args.fixtures)):
        result = service.recognize(path.read_bytes(), mimetypes.guess_type(path.name)[0], key, True)
        actual = {
            name: result.fields[name].value
            for name in ("full_name", "last_name", "given_names", "first_name", "middle_name")
        }
        matches = actual["full_name"] == full and actual["last_name"] == family and actual["given_names"] == given
        incomplete = key == "family-only-is-not-complete-name"
        missing = result.processing["extraction_assessment"]["missing_critical_fields"]
        if incomplete:
            matches = matches and "first_name" in missing
        row = {
            "case": key,
            "passed": matches,
            "actual_names": actual,
            "given_names_match": actual["given_names"] == given,
            "missing_critical_fields": missing,
            "name_mapping": result.processing.get("name_mapping"),
            "reading_inference_count": result.processing["reading_inference_count"],
        }
        rows.append(row)
        print(f"{key}: given_names_match={row['given_names_match']}; passed={matches}", flush=True)
    report = {
        "status": "passed" if all(row["passed"] for row in rows) else "failed",
        "route_mocks": False,
        "inputs": "Four authored synthetic images; no portraits or real identity documents",
        "cases": rows,
        "limitations": ["These specimens test the reported mapping condition, not nationwide photo accuracy"],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    if report["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
