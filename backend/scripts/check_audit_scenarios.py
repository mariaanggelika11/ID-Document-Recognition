"""Actual local OCR probes on authored images; no official layouts or real IDs.

Annotations and acceptance checks are fixed before inference. These probes are
development regressions, not a holdout, nationwide accuracy, or camera-optics test.
"""

import argparse
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from check_robustness import _source_fingerprint
from create_ocr_regression_fixtures import font
from create_robustness_fixtures import PROFILES, render_card
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[1]


def encode(image, kind="PNG", **options):
    stream = io.BytesIO()
    image.save(stream, format=kind, **options)
    return stream.getvalue()


def scenarios(lighting_only=False):
    base = render_card(PROFILES[0])
    expected = dict(
        PROFILES[0]["fields"],
        date_of_birth="1989-01-17",
        expiration_date="2034-04-30",
        street_address="84 FICTIONAL EXAMPLE RD",
        city="TEST CITY",
        state="OR",
        zip_code="97035",
    )
    if lighting_only:
        yield "bright_readable", encode(ImageEnhance.Brightness(base).enhance(1.8)), "image/png", expected, "readable"
        gradient = np.linspace(0.35, 1, base.width, dtype=np.float32)[None, :, None]
        shadow = Image.fromarray((np.array(base).astype(np.float32) * gradient).astype(np.uint8))
        yield "uneven_shadow_readable", encode(shadow), "image/png", expected, "readable"
        return
    yield "jpeg_compressed", encode(base, "JPEG", quality=35), "image/jpeg", expected, "readable"
    yield "grayscale_webp", encode(base.convert("L"), "WEBP", quality=85), "image/webp", expected, "readable"
    # Rotated stored pixels plus EXIF6 must decode to the original upright card.
    exif = Image.Exif()
    exif[274] = 6
    yield (
        "exif_orientation6",
        encode(base.rotate(90, expand=True), "JPEG", exif=exif, quality=94),
        "image/jpeg",
        expected,
        "readable",
    )
    yield "dark_readable", encode(ImageEnhance.Brightness(base).enhance(0.40)), "image/png", expected, "readable"
    yield "severe_blur", encode(base.filter(ImageFilter.GaussianBlur(14))), "image/png", {}, "unreadable"
    glare = base.copy()
    ImageDraw.Draw(glare).ellipse((720, 390, 1510, 560), fill="white")
    yield "glare_over_given_name", encode(glare), "image/png", {}, "unreadable"
    yield "cropped_given_name", encode(base.crop((0, 0, 780, 1000))), "image/png", {}, "unreadable"
    yield "blank", encode(Image.new("RGB", (1200, 800), "white")), "image/png", {}, "negative"
    passport = Image.new("RGB", (1600, 1000), "#eeeef5")
    draw = ImageDraw.Draw(passport)
    for index, text in enumerate(
        [
            "SYNTHETIC SPECIMEN - NOT A VALID DOCUMENT",
            "UNITED STATES PASSPORT",
            "SURNAME: O'NEILL",
            "GIVEN NAMES: ANNE-MARIE",
            "PASSPORT NUMBER: P00012345",
            "DATE OF BIRTH: 01/17/1989",
            "EXPIRATION DATE: 04/30/2034",
        ]
    ):
        draw.text((90, 60 + index * 112), text, font=font(42), fill="#182b40")
    yield "passport_with_given_names", encode(passport), "image/png", {}, "negative"
    multi = Image.new("RGB", (3300, 1100), "#303a45")
    multi.paste(base, (25, 50))
    multi.paste(render_card(PROFILES[3]), (1675, 50))
    yield "two_credentials", encode(multi), "image/png", {}, "negative"
    yield "corrupt_png", b"this is not a valid image", "image/png", {}, "invalid_input"
    yield "unsupported_gif", encode(base, "GIF"), "image/gif", {}, "invalid_input"


def post_payload(base_url, api_key, payload, media_type, key):
    """Send actual multipart bytes; only explicitly selected loopback services."""
    boundary = "clearline-authored-scenario-probe"
    extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}[media_type]
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{key}.{extension}"\r\n'
            f"Content-Type: {media_type}\r\n\r\n"
        ).encode()
        + payload
        + f"\r\n--{boundary}--\r\n".encode()
    )
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/v1/ocr/driver-license/front",
        data=body,
        headers={"X-API-Key": api_key, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        response = urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--app-root", type=Path, default=ROOT)
    parser.add_argument("--base-url", help="Explicit loopback HTTP API mode; default remains direct service mode")
    parser.add_argument("--inputs-dir", type=Path, help="Stable private byte fixtures; defaults beside the report")
    parser.add_argument(
        "--lighting-only",
        action="store_true",
        help="Two additional readable lighting probes, separate from the matched twelve",
    )
    args = parser.parse_args()
    if args.base_url and (
        urllib.parse.urlsplit(args.base_url).hostname not in {"127.0.0.1", "localhost", "::1"}
        or urllib.parse.urlsplit(args.base_url).scheme not in {"http", "https"}
    ):
        parser.error("--base-url accepts an HTTP(S) loopback service only")
    load_dotenv(ROOT / ".env")
    sys.path.insert(0, str(args.app_root.resolve()))
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.schemas.models import OCRResult

    api_key = os.getenv("OCR_API_KEY", "")
    if args.base_url and not api_key:
        parser.error("Set the existing private backend/.env OCR_API_KEY for API mode")
    service = None
    if not args.base_url:
        from app.ocr.engine import PaddleEngine
        from app.services.recognition import RecognitionService

        service = RecognitionService(Settings(), PaddleEngine(Settings()))
    private = args.inputs_dir or args.report.parent / "audit-scenario-inputs"
    private.mkdir(parents=True, exist_ok=True)
    private.chmod(0o700)
    source_fingerprint = _source_fingerprint(args.app_root.resolve())
    records = []
    for key, payload, media_type, expected, readability in scenarios(args.lighting_only):
        input_path = private / (key + ".input")
        if input_path.exists() and input_path.read_bytes() != payload:
            raise SystemExit("A frozen scenario input differs; use a new explicit --inputs-dir")
        input_path.write_bytes(payload)
        input_path.chmod(0o600)
        started = time.monotonic()
        http_status = None
        try:
            if args.base_url:
                http_status, response = post_payload(args.base_url, api_key, payload, media_type, key)
                if http_status != 200:
                    error = response.get("error", {})
                    raise ServiceError(error.get("code", "HTTP_ERROR"), "Local API returned an error.", http_status)
                result = OCRResult.model_validate(response)
            else:
                result = service.recognize(payload, media_type, key, True)
            elapsed = (time.monotonic() - started) * 1000
            actual = {name: result.fields[name].value for name in expected}
            matches = {name: actual[name] == truth for name, truth in expected.items()}
            if readability == "readable":
                passed = (
                    all(matches.values())
                    and result.issuing_jurisdiction.code == "CA"
                    and result.document_type == "US_DRIVER_LICENSE"
                )
            elif readability == "invalid_input":
                passed = False
            elif readability == "negative":
                passed = result.document_type == "UNKNOWN" and all(
                    field.value is None for field in result.fields.values()
                )
            else:
                passed = result.requires_review and result.status != "completed"
                if key in {"glare_over_given_name", "cropped_given_name"}:
                    passed = passed and result.fields["first_name"].value is None
            record = {
                "id": key,
                "readability": readability,
                "passed": passed,
                "elapsed_ms": round(elapsed, 2),
                "field_matches": matches,
                "obscured_given_name_not_invented": result.fields["first_name"].value is None
                if key in {"glare_over_given_name", "cropped_given_name"}
                else None,
                "status": result.status,
                "requires_review": result.requires_review,
                "document_type": result.document_type,
                "issuing_jurisdiction": result.issuing_jurisdiction.code,
                "populated_fields": [name for name, field in result.fields.items() if field.value is not None],
                "warnings": [warning.code for warning in result.warnings],
                "processing": result.processing,
            }
        except ServiceError as exc:
            record = {
                "id": key,
                "readability": readability,
                "passed": exc.code
                == {"corrupt_png": "INVALID_IMAGE", "unsupported_gif": "UNSUPPORTED_MEDIA_TYPE"}.get(key),
                "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
                "error": exc.code,
            }
        records.append(record)
        record.update(
            input_sha256=hashlib.sha256(payload).hexdigest(),
            input_path=str(input_path),
            input_bytes=len(payload),
            http_status=http_status,
        )
        print(f"{key}: pass={record['passed']}, elapsed_ms={record['elapsed_ms']}", flush=True)
    report = {
        "test_kind": "actual_local_ocr_development_probes",
        "route_mocks": False,
        "execution_boundary": "loopback_http_api" if args.base_url else "direct_recognition_service",
        "source_sha256": source_fingerprint,
        "source_unchanged_during_run": source_fingerprint == _source_fingerprint(args.app_root.resolve()),
        "input_directory": str(private),
        "notice": f"{len(records)} authored synthetic development probes, one primary identity group. No authorized real photos or physical camera tested. Unreadable inputs test review behavior, not text accuracy. "
        + (
            "API timings include multipart HTTP; browser/camera timing is excluded."
            if args.base_url
            else "Direct service timings exclude HTTP/browser and cold imports."
        ),
        "passed": sum(record["passed"] for record in records),
        "total": len(records),
        "cases": records,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    args.report.chmod(0o600)
    print(json.dumps({"passed": report["passed"], "total": report["total"]}))
    if report["passed"] != report["total"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
