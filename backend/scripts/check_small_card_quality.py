"""Run real CPU OCR on fixed small-card scenes, with private detailed evidence.

All scene generation and annotations live in this test script. Production code
never receives expected values. Reuse fixtures for identical before/after hashes.
An optional supplied Maryland example is rendered only in a private directory.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from pathlib import Path

import cv2
import numpy as np
from create_ocr_regression_fixtures import font
from create_robustness_fixtures import PROFILES, render_card
from dotenv import load_dotenv
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
FRAME = (2400, 1600)


def private_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(value, handle, indent=2)
        handle.write("\n")


def _rgb(card):
    rgba = card.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    background.alpha_composite(rgba)
    return background.convert("RGB")


def _warp_onto(background, image, destination):
    pixels = cv2.cvtColor(np.array(_rgb(image)), cv2.COLOR_RGB2BGR)
    height, width = pixels.shape[:2]
    source = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    transform = cv2.getPerspectiveTransform(source, np.float32(destination))
    out_height, out_width = background.shape[:2]
    warped = cv2.warpPerspective(pixels, transform, (out_width, out_height))
    mask = cv2.warpPerspective(np.full((height, width), 255, np.uint8), transform, (out_width, out_height))
    background[mask > 0] = warped[mask > 0]
    return transform


def phone_scene(card, *, card_width=650):
    page = Image.new("RGB", (750, 1380), "#f8f6f2")
    draw = ImageDraw.Draw(page)
    draw.rounded_rectangle((2, 2, 747, 1377), radius=35, outline="#15191f", width=14)
    draw.text((50, 140), "EXAMPLE NEWS | DESIGN DESK", font=font(22), fill="#303844")
    draw.text((50, 178), "Updated October 1, 2025 at 5:08 PM", font=font(20), fill="#545d68")
    draw.text((50, 240), "A new driver's license design", font=font(28), fill="#27303f")
    draw.text((50, 278), "A demonstration specimen for this article", font=font(21), fill="#545d68")
    image = _rgb(card)
    image.thumbnail((card_width, 430), Image.Resampling.LANCZOS)
    card_left, card_top = (750 - image.width) // 2, 420
    page.paste(image, (card_left, card_top))
    below = card_top + image.height + 42
    draw.text((50, below), "The fictional card was shown at an event.", font=font(22), fill="#424b57")
    draw.text((50, below + 36), "This caption is outside the document.", font=font(22), fill="#424b57")
    draw.line((50, 1120, 700, 1120), fill="#c4c9cf", width=2)
    draw.text((50, 1150), "Read more | Share | Comments", font=font(24), fill="#545d68")
    background = np.full((FRAME[1], FRAME[0], 3), (57, 65, 73), np.uint8)
    # A portrait device occupies under 35% of the frame, preventing the old
    # large-contour preparation from automatically swallowing the whole phone.
    destination = [[830, 90], [1575, 140], [1540, 1500], [775, 1465]]
    transform = _warp_onto(background, page, destination)
    card_rectangle = np.float32(
        [
            [card_left, card_top],
            [card_left + image.width - 1, card_top],
            [card_left + image.width - 1, card_top + image.height - 1],
            [card_left, card_top + image.height - 1],
        ]
    )
    card_polygon = cv2.perspectiveTransform(card_rectangle.reshape(1, 4, 2), transform)[0]
    background = cv2.GaussianBlur(background, (3, 3), 0.3)
    return background, card_polygon.astype(float).tolist()


def table_scene(card):
    y, x = np.indices((FRAME[1], FRAME[0]))
    grain = 5 * np.sin(x / 45) + 3 * np.sin((x + y) / 11)
    table = np.dstack((131 + grain, 151 + grain, 171 + grain)).clip(0, 255).astype(np.uint8)
    # Background objects are deliberate decoys; none contains identity labels.
    cv2.rectangle(table, (90, 110), (870, 620), (53, 72, 92), -1)
    cv2.rectangle(table, (105, 125), (855, 605), (125, 140, 154), 6)
    cv2.circle(table, (2050, 300), 185, (78, 89, 103), -1)
    cv2.circle(table, (2050, 300), 135, (168, 173, 178), -1)
    # Hand-like polygons stay outside the printed card region; no person's image.
    cv2.fillPoly(
        table,
        [np.int32([[600, 1080], [815, 760], [950, 745], [1100, 1120], [920, 1500], [620, 1490]])],
        (146, 174, 200),
    )
    destination = np.float32([[930, 480], [1690, 415], [1745, 900], [885, 945]])
    _warp_onto(table, card, destination)
    # Mild light falloff and compression remain distinguishable from severe blur.
    shade = np.linspace(0.86, 1.0, FRAME[0], dtype=np.float32)[None, :, None]
    table = np.clip(table * shade, 0, 255).astype(np.uint8)
    return table, destination.astype(float).tolist()


def negative_scene(card, condition):
    if condition == "heavy_blur_negative":
        pixels, polygon = phone_scene(card)
        return cv2.GaussianBlur(pixels, (35, 35), 10), polygon
    background = np.full((FRAME[1], FRAME[0], 3), 110, np.uint8)
    destination = np.float32([[1910, 460], [2820, 460], [2820, 1030], [1910, 1030]])
    _warp_onto(background, card, destination)
    return background, destination.astype(float).tolist()


def _iso(value):
    month, day, year = value.split("/")
    return f"{year}-{month}-{day}"


def create_fixtures(output, supplied=None):
    output.mkdir(parents=True, exist_ok=True)
    output.chmod(0o700)
    samples = []
    sources = []
    for profile in PROFILES:
        fields = dict(profile["fields"], date_of_birth=_iso(profile["dob"]), expiration_date=_iso(profile["exp"]))
        fields.update(street_address="84 FICTIONAL EXAMPLE RD", city="TEST CITY", state="OR", zip_code="97035")
        sources.append((profile["id"], render_card(profile), profile["state"], fields, "authored_synthetic"))
    if supplied:
        with Image.open(supplied) as original:
            image = _rgb(original)
        fields = {
            "license_number": "MD-12345678901",
            "given_names": "JOHN DOE",
            "last_name": "SAMPLE",
            "date_of_birth": "1990-05-25",
            "issue_date": "2025-10-01",
            "expiration_date": "2033-10-01",
            "street_address": "123 LONG EXAMPLE NAME ST 1000",
            "city": "ANYTOWN",
            "state": "MD",
            "zip_code": "20650",
            "sex": "M",
            "height": "5'10\"",
            "weight": "180",
            "license_class": "B",
        }
        sources.append(("supplied-maryland", image, "MD", fields, "authorized_supplied_example"))
    for source_id, card, state, fields, category in sources:
        for condition, render in (("small_phone", phone_scene), ("table_hand_perspective", table_scene)):
            pixels, polygon = render(card)
            sample_id = source_id + "-" + condition
            path = output / (sample_id + ".jpg")
            encoded, data = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 87])
            assert encoded
            path.write_bytes(data.tobytes())
            path.chmod(0o600)
            samples.append(
                {
                    "id": sample_id,
                    "image_path": path.name,
                    "condition": condition,
                    "data_category": category,
                    "positive_readable_target": True,
                    "card_polygon_original": polygon,
                    "expected": {"document_type": "US_DRIVER_LICENSE", "issuing_jurisdiction": state, "fields": fields},
                    "name_fields": [key for key in fields if "name" in key],
                }
            )
    # Two smaller but still visually inspectable native-text probes challenge
    # the localization boundary without changing the preceding fixed scenes.
    for source_id, card, state, fields, category in [sources[0]] + ([sources[-1]] if supplied else []):
        width = 500 if category == "authorized_supplied_example" else 470
        pixels, polygon = phone_scene(card, card_width=width)
        sample_id = source_id + "-resolution_probe"
        path = output / (sample_id + ".jpg")
        encoded, data = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 87])
        assert encoded
        path.write_bytes(data.tobytes())
        path.chmod(0o600)
        samples.append(
            {
                "id": sample_id,
                "image_path": path.name,
                "condition": "resolution_probe",
                "data_category": category,
                "positive_readable_target": True,
                "card_polygon_original": polygon,
                "expected": {"document_type": "US_DRIVER_LICENSE", "issuing_jurisdiction": state, "fields": fields},
                "name_fields": [key for key in fields if "name" in key],
            }
        )
    for condition in ("heavy_blur_negative", "frame_cut_negative"):
        pixels, polygon = negative_scene(render_card(PROFILES[0]), condition)
        path = output / (condition + ".jpg")
        encoded, data = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 87])
        assert encoded
        path.write_bytes(data.tobytes())
        path.chmod(0o600)
        samples.append(
            {
                "id": condition,
                "image_path": path.name,
                "condition": condition,
                "data_category": "authored_synthetic",
                "positive_readable_target": False,
                "card_polygon_original": polygon,
                "must_not_invent": {"first_name": "ANNE-MARIE", "expiration_date": "2034-04-30"},
                "expected": {"fields": {}},
                "name_fields": [],
            }
        )
    manifest = {
        "purpose": "small-card ROI and quality regression",
        "frame_dimensions": {"width": FRAME[0], "height": FRAME[1]},
        "notice": "Controlled scenes and schematic layouts do not establish arbitrary-photo or official state-design accuracy. The exact reported new camera JPEG was unavailable.",
        "samples": samples,
    }
    private_json(output / "manifest.json", manifest)
    return manifest


def _compact(value):
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _visible_form(key, value):
    if key in {"date_of_birth", "issue_date", "expiration_date"}:
        year, month, day = value.split("-")
        return month + "/" + day + "/" + year
    return value


def _observed(key, expected, evidence):
    if key in {"sex", "height", "weight", "license_class"}:
        # A letter such as M inside MARYLAND is not a read sex value.
        return any(_compact(item["text"]) == _compact(expected) for item in evidence)
    if key == "state":
        return any(re.search(re.escape(expected) + r"\s*\d{5}(?!\d)", item["text"], re.I) for item in evidence)
    return _compact(_visible_form(key, expected)) in _compact(" ".join(item["text"] for item in evidence))


def score_case(sample, payload, result, attempts, error):
    fields = result.fields if result else {}
    comparisons = {}
    for key, expected in sample["expected"]["fields"].items():
        field = fields.get(key)
        actual = field.value if field else None
        raw_attempts = [
            index for index, attempt in enumerate(attempts) if _observed(key, expected, attempt["evidence"])
        ]
        comparisons[key] = {
            "expected": expected,
            "actual": actual,
            "raw_value": field.raw_value if field else None,
            "status": field.status if field else "missing",
            "matches": actual == expected,
            "observed_in_ocr_attempts": raw_attempts,
            "failure_layer": None
            if actual == expected
            else (
                "initial_reading_lost_downstream"
                if 0 in raw_attempts
                else "read_in_attempt_not_selected_or_mapped"
                if raw_attempts
                else "expected_text_not_recognized"
            ),
        }
    warnings = [item.code for item in result.warnings] if result else []
    positive = sample["positive_readable_target"]
    if positive:
        passed = bool(result) and all(item["matches"] for item in comparisons.values())
        passed = passed and result.issuing_jurisdiction.code == sample["expected"]["issuing_jurisdiction"]
        passed = passed and result.document_type == sample["expected"]["document_type"]
        negative = None
        edge_checks = None
    else:
        no_fabricated_values = all(
            not fields.get(key) or fields[key].value != value for key, value in sample["must_not_invent"].items()
        )
        quality_warning = any(
            code in warnings
            for code in ("POSSIBLE_BLUR", "DOCUMENT_REGION_UNCONFIRMED", "LOW_RESOLUTION", "UNRECOGNIZED_DOCUMENT")
        )
        negative = {
            "requires_review": bool(result and result.requires_review),
            "quality_or_recapture_warning": quality_warning,
            "hidden_values_not_fabricated": no_fabricated_values,
        }
        passed = all(negative.values())
        edge_checks = None
        if sample["condition"] == "frame_cut_negative":
            partial = fields.get("first_name")
            has_partial = bool(partial and partial.value)
            assessment = result.processing.get("extraction_assessment", {}) if result else {}
            edge_checks = {
                "partial_name_is_not_presented_as_certain": not has_partial
                or partial.status in {"needs_review", "invalid"},
                "specific_edge_warning_for_partial_text": not has_partial or "TEXT_AT_IMAGE_EDGE" in warnings,
                "recapture_recommended": bool(assessment.get("recapture_recommended")),
            }
            passed = passed and all(edge_checks.values())
    return {
        "id": sample["id"],
        "condition": sample["condition"],
        "data_category": sample["data_category"],
        "positive_readable_target": positive,
        "image_sha256": hashlib.sha256(payload).hexdigest(),
        "passed": bool(passed),
        "comparisons": comparisons,
        "name_fields": sample["name_fields"],
        "names_exact": all(comparisons[key]["matches"] for key in sample["name_fields"]) if positive else None,
        "negative_checks": negative,
        "edge_review_checks": edge_checks,
        "issuing_jurisdiction": result.issuing_jurisdiction.code if result else None,
        "document_type": result.document_type if result else None,
        "warnings": warnings,
        "processing": result.processing if result else {},
        "error": error,
    }


def summarize(cases):
    positives = [case for case in cases if case["positive_readable_target"]]
    values = [value for case in positives for value in case["comparisons"].values()]
    names = [case["comparisons"][key] for case in positives for key in case["name_fields"]]
    negatives = [case for case in cases if not case["positive_readable_target"]]
    edge_cases = [case for case in negatives if case.get("edge_review_checks") is not None]
    return {
        "positive_cases": len(positives),
        "exact_positive_cases": sum(case["passed"] for case in positives),
        "printed_fields": len(values),
        "exact_printed_fields": sum(value["matches"] for value in values),
        "printed_name_fields": len(names),
        "exact_printed_name_fields": sum(value["matches"] for value in names),
        "exact_name_cases": sum(case["names_exact"] for case in positives),
        "negative_cases": len(negatives),
        "negative_checks_passed": sum(case["passed"] for case in negatives),
        "basic_negative_checks_passed": sum(all(case["negative_checks"].values()) for case in negatives),
        "edge_review_cases": len(edge_cases),
        "edge_review_checks_passed": sum(all(case["edge_review_checks"].values()) for case in edge_cases),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=Path("/private/tmp/clearline-small-card-fixtures"))
    parser.add_argument("--app-root", type=Path, default=ROOT)
    parser.add_argument("--maryland-example", type=Path)
    parser.add_argument("--report", type=Path, default=Path("/private/tmp/clearline-small-card-quality.json"))
    parser.add_argument("--reuse-fixtures", action="store_true")
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--case")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    manifest = (
        json.loads((args.fixtures / "manifest.json").read_text())
        if args.reuse_fixtures
        else create_fixtures(args.fixtures, args.maryland_example)
    )
    if args.generate_only:
        print(f"Created {len(manifest['samples'])} fixed scenes in a private directory.")
        return
    load_dotenv(ROOT / ".env")
    sys.path.insert(0, str(args.app_root.resolve()))
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    class TracedEngine(PaddleEngine):
        def __init__(self, settings):
            super().__init__(settings)
            self.attempts = []

        def _recognize(self, image, **options):
            result = super()._recognize(image, **options)
            self.attempts.append(
                {
                    "model": self.settings.recognition_model,
                    "dimensions": list(image.shape[:2]),
                    "options": options,
                    "evidence": [item.model_dump() for item in result],
                }
            )
            return result

        def recognize_alternative(self, image):
            result = super().recognize_alternative(image)
            if result is not None:
                self.attempts.append(
                    {
                        "model": self.settings.alternative_recognition_model,
                        "dimensions": list(image.shape[:2]),
                        "evidence": [item.model_dump() for item in result],
                    }
                )
            return result

    settings = Settings()
    engine = TracedEngine(settings)
    service = RecognitionService(settings, engine)
    private = Path(tempfile.mkdtemp(prefix="clearline-small-card-diagnostics-"))
    samples = [sample for sample in manifest["samples"] if not args.case or args.case in sample["id"]]
    if args.limit is not None:
        samples = samples[: args.limit]
    if not samples:
        raise SystemExit("No matching samples")
    cases = []
    for sample in samples:
        payload = (args.fixtures / sample["image_path"]).read_bytes()
        engine.attempts = []
        result, error = None, None
        try:
            result = service.recognize(payload, "image/jpeg", str(uuid.uuid4()), True)
        except ServiceError as failure:
            error = failure.code
        private_json(
            private / (sample["id"] + ".json"),
            {"result": result.model_dump() if result else None, "attempts": engine.attempts},
        )
        case = score_case(sample, payload, result, engine.attempts, error)
        cases.append(case)
        report = {
            "test_kind": "actual_cpu_ocr_small_card_quality",
            "route_mocks": False,
            "notice": manifest["notice"],
            "summary": summarize(cases),
            "by_condition": {
                condition: summarize([item for item in cases if item["condition"] == condition])
                for condition in sorted({item["condition"] for item in cases})
            },
            "cases": cases,
            "passed": all(item["passed"] for item in cases),
        }
        private_json(args.report, report)
        count = sum(value["matches"] for value in case["comparisons"].values())
        print(
            f"{sample['id']}: {count}/{len(case['comparisons'])} fields; names={case['names_exact']}; pass={case['passed']}",
            flush=True,
        )
    print(json.dumps(summarize(cases), sort_keys=True))
    print(f"Private diagnostic directory: {private}")
    if not all(case["passed"] for case in cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
