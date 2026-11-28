"""Measure real local OCR on varied authored names/layouts and simulated captures.

Expected annotations are read only after inference. Null preservation checks are
reported separately and never count as correctly recognized printed fields.
"""

import argparse
import hashlib
import json
import mimetypes
import os
import sys
import tempfile
import uuid
from pathlib import Path

from create_robustness_fixtures import create
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def _distance(left, right):
    previous = list(range(len(right) + 1))
    for row, char in enumerate(left, 1):
        current = [row]
        for column, other in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[column] + 1, previous[column - 1] + (char != other)))
        previous = current
    return previous[-1]


def _private_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(value, handle, indent=2)
        handle.write("\n")


def _summary(cases):
    fields = [item for case in cases for item in case["comparisons"].values()]
    names = [case["comparisons"][key] for case in cases for key in case["name_fields"]]
    return {
        "case_count": len(cases),
        "exact_cases": sum(case["passed"] for case in cases),
        "printed_field_count": len(fields),
        "matching_printed_fields": sum(item["matches"] for item in fields),
        "printed_name_field_count": len(names),
        "matching_printed_name_fields": sum(item["matches"] for item in names),
        "exact_name_cases": sum(case["names_exact"] for case in cases),
        "name_character_errors": sum(item["character_errors"] for item in names),
        "name_reference_characters": sum(len(item["expected"]) for item in names),
        "absent_name_preservation_cases": sum(case["absent_names_preserved"] for case in cases),
    }


def _source_fingerprint(app_root):
    digest = hashlib.sha256()
    paths = sorted((app_root / "app").rglob("*.py"))
    paths += sorted(path for path in (app_root / "profiles").rglob("*") if path.is_file())
    for path in paths:
        digest.update(str(path.relative_to(app_root)).encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "tests/fixtures/robustness")
    parser.add_argument("--report", type=Path, default=Path("/private/tmp/clearline-robustness.json"))
    parser.add_argument(
        "--predictions-dir",
        type=Path,
        help="Persist synthetic machine results privately for the strict evaluation adapter",
    )
    parser.add_argument(
        "--app-root", type=Path, default=ROOT, help="Frozen source directory containing app/ and profiles/"
    )
    parser.add_argument("--recognition-model", help="Explicit model override for a controlled model comparison")
    parser.add_argument(
        "--condition", action="append", choices=["clean", "camera_light", "framed_perspective", "rotated"]
    )
    parser.add_argument("--case", help="Only include sample IDs containing this text")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--reuse-fixtures", action="store_true", help="Use existing manifest/images unchanged")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if args.recognition_model:
        os.environ["OCR_RECOGNITION_MODEL"] = args.recognition_model
        # A caller selecting a named model must not silently reuse a different local model directory.
        os.environ.pop("OCR_RECOGNITION_MODEL_DIR", None)
    sys.path.insert(0, str(args.app_root.resolve()))
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    manifest = (
        json.loads((args.fixtures / "manifest.json").read_text()) if args.reuse_fixtures else create(args.fixtures)
    )
    samples = [
        sample
        for sample in manifest["samples"]
        if (not args.condition or sample["condition"] in args.condition)
        and (not args.case or args.case in sample["id"])
    ]
    if args.limit is not None:
        samples = samples[: args.limit]
    if not samples:
        raise SystemExit("No matching authored samples")
    settings = Settings()
    source_fingerprint = _source_fingerprint(args.app_root.resolve())
    engine = PaddleEngine(settings)
    service = RecognitionService(settings, engine)
    private = args.predictions_dir or Path(tempfile.mkdtemp(prefix="clearline-robustness-"))
    cases = []
    for sample in samples:
        path = args.fixtures / sample["image_path"]
        payload = path.read_bytes()
        error = None
        try:
            result = service.recognize(payload, mimetypes.guess_type(path.name)[0], str(uuid.uuid4()), True)
            _private_json(private / (sample["id"] + ".json"), result.model_dump())
            fields, issuer, kind = result.fields, result.issuing_jurisdiction.code, result.document_type
            processing = result.processing
        except ServiceError as failure:
            error = failure.code
            fields, issuer, kind, processing = {}, None, None, {}
            _private_json(
                private / (sample["id"] + ".json"),
                {
                    "status": "error",
                    "requires_review": True,
                    "fields": {},
                    "issuing_jurisdiction": {"code": None},
                    "document_type": "UNKNOWN",
                    "error": {"code": failure.code},
                },
            )
        # The expected values are consulted only for scoring the completed response.
        expected = sample["expected"]
        comparisons = {}
        for key, truth in expected["fields"].items():
            field = fields.get(key)
            actual = field.value if field else None
            comparisons[key] = {
                "expected": truth,
                "actual": actual,
                "matches": actual == truth,
                "raw_value": field.raw_value if field else None,
                "status": field.status if field else "missing",
                "character_errors": _distance(truth, actual or ""),
            }
        preserved = all(
            not fields.get(key) or fields[key].value is None for key in sample["expected_absent_name_fields"]
        )
        names_exact = all(comparisons[key]["matches"] for key in sample["name_fields"])
        passed = (
            all(item["matches"] for item in comparisons.values())
            and preserved
            and issuer == expected["issuing_jurisdiction"]
            and kind == expected["document_type"]
        )
        case = {
            "id": sample["id"],
            "layout": sample["layout"],
            "condition": sample["condition"],
            "image_sha256": hashlib.sha256(payload).hexdigest(),
            "passed": passed,
            "name_fields": sample["name_fields"],
            "names_exact": names_exact,
            "absent_names_preserved": preserved,
            "comparisons": comparisons,
            "issuing_jurisdiction": issuer,
            "document_type": kind,
            "processing": processing,
            "error": error,
        }
        cases.append(case)
        print(
            f"{sample['id']}: names={names_exact}; printed={sum(item['matches'] for item in comparisons.values())}/{len(comparisons)}; pass={passed}",
            flush=True,
        )
    report = {
        "test_kind": "actual_cpu_ocr_general_robustness",
        "route_mocks": False,
        "recognition_model": settings.recognition_model,
        "source_sha256": source_fingerprint,
        "source_unchanged_during_run": source_fingerprint == _source_fingerprint(args.app_root.resolve()),
        "configuration": {
            "detection_model": settings.detection_model,
            "recognition_model": settings.recognition_model,
            "alternative_recognition_model": settings.alternative_recognition_model,
            "alternative_reading_policy": getattr(settings, "alternative_reading_policy", "always"),
            "max_reading_attempts": settings.max_reading_attempts,
            "processing_budget_seconds": getattr(settings, "processing_budget_seconds", settings.inference_timeout),
            "device": settings.device,
        },
        "notice": manifest["notice"],
        "null_preservation_checks_excluded_from_accuracy_counts": True,
        "summary": _summary(cases),
        "by_condition": {
            condition: _summary([case for case in cases if case["condition"] == condition])
            for condition in sorted({case["condition"] for case in cases})
        },
        "cases": cases,
        "passed": all(case["passed"] for case in cases),
    }
    _private_json(args.report, report)
    print(json.dumps(report["summary"], sort_keys=True))
    print(
        "Full OCR diagnostics remain in a private temporary directory. All inputs are authored, portrait-free test images."
    )
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
