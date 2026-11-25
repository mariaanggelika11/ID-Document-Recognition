"""Generate an obviously synthetic image and run ACTUAL OCR (never a fake engine)."""

import argparse
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.ocr.engine import PaddleEngine
from app.services.recognition import RecognitionService


def generate(path):
    image = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(image)
    font_paths = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    font_path = next((p for p in font_paths if Path(p).exists()), None)
    font = ImageFont.truetype(font_path, 38) if font_path else ImageFont.load_default(size=38)
    title_font = ImageFont.truetype(font_path, 44) if font_path else font
    lines = [
        "SYNTHETIC TEST - NOT VALID FOR IDENTIFICATION",
        "California",
        "DRIVER LICENSE",
        "DL 00012345",
        "FN SAMPLE",
        "LN PERSON",
        "DOB 06/15/1995",
        "ISS 01/01/2024",
        "EXP 01/01/2030",
        "123 EXAMPLE ST",
        "EXAMPLE CITY, CA 90210",
    ]
    for index, text in enumerate(lines):
        draw.text((60, 30 + index * 73), text, fill="black", font=title_font if index == 0 else font)
    image.save(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, default=Path("/tmp/clearline-synthetic-smoke.png"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    generate(args.image)
    service = RecognitionService(Settings(), PaddleEngine(Settings()))
    result = service.recognize(args.image.read_bytes(), "image/png", str(uuid.uuid4()))
    summary = {
        "test_kind": "actual_ocr_synthetic_only",
        "image": str(args.image),
        "engine": result.processing,
        "recognized_line_count": len(result.evidence),
        "issuing_jurisdiction": result.issuing_jurisdiction.model_dump(),
        "extracted_fields": {k: v.value for k, v in result.fields.items() if v.value},
        "requires_review": result.requires_review,
        "warnings": [w.code for w in result.warnings],
        "disclaimer": "One artificial label sheet is not evidence of state-design coverage or real-world accuracy.",
    }
    serialized = json.dumps(summary, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(serialized + "\n")
    print(serialized)
    if not result.evidence:
        raise SystemExit("Actual OCR produced no text")


if __name__ == "__main__":
    main()
