"""Serial local OCR latency diagnostic; authored fixtures are not a production SLA."""

import argparse
import hashlib
import json
import mimetypes
import os
import platform
import sys
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    "california-separated-name-labels-clean",
    "virginia-preserved-full-name-clean",
    "new-york-numbered-given-names-rotated",
    "florida-stacked-family-suffix-camera_light",
]


def percentiles(values):
    ordered = sorted(values)

    def at(fraction):
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        return round(
            ordered[lower] + (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower]) * (position - lower), 2
        )

    return (
        {
            "n": len(ordered),
            **{name: at(fraction) for name, fraction in [("p50_ms", 0.5), ("p95_ms", 0.95), ("p99_ms", 0.99)]},
        }
        if ordered
        else {"n": 0}
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--app-root", type=Path, default=ROOT)
    parser.add_argument("--warm-repetitions", type=int, default=2)
    parser.add_argument("--case", action="append")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    sys.path.insert(0, str(args.app_root.resolve()))
    import psutil
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    manifest = json.loads((ROOT / "tests/fixtures/robustness/manifest.json").read_text())
    by_id = {sample["id"]: sample for sample in manifest["samples"]}
    selected = [by_id[key] for key in (args.case or CASES)]
    settings = Settings()
    engine = PaddleEngine(settings)
    service = RecognitionService(settings, engine)
    process = psutil.Process()
    config = asdict(settings)
    for key in ["api_key", "allowed_origins", "detection_model_dir", "recognition_model_dir"]:
        config.pop(key, None)
    report = {
        "notice": "Small serial synthetic diagnostic. Repeated pixels are reprocessed without response caching. Percentiles use linear interpolation; not representative production SLA evidence.",
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "logical_cpus": os.cpu_count(),
            "memory_bytes": psutil.virtual_memory().total,
        },
        "versions": {key: version(key) for key in ["paddleocr", "paddlepaddle", "opencv-contrib-python", "numpy"]},
        "configuration": config,
        "effective_processing_budget_seconds": getattr(
            settings, "processing_budget_seconds", settings.inference_timeout
        ),
        "source_sha256": {
            str(path.relative_to(args.app_root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted((args.app_root / "app").rglob("*.py"))
        },
        "cases": [],
    }
    schedule = [("cold", selected[0])] + [("warm", sample) for _ in range(args.warm_repetitions) for sample in selected]
    for phase, sample in schedule:
        path = ROOT / "tests/fixtures/robustness" / sample["image_path"]
        payload = path.read_bytes()
        started, cpu = time.perf_counter(), time.process_time()
        case = {
            "id": sample["id"],
            "condition": sample["condition"],
            "phase": phase,
            "image_sha256": hashlib.sha256(payload).hexdigest(),
        }
        try:
            result = service.recognize(payload, mimetypes.guess_type(path.name)[0], "local-performance-check")
            expected = sample["expected"]
            case.update(
                status=result.status,
                processing=result.processing,
                field_matches={key: result.fields[key].value == value for key, value in expected["fields"].items()},
                issuer_matches=result.issuing_jurisdiction.code == expected["issuing_jurisdiction"],
                error=None,
            )
        except ServiceError as error:
            case.update(status="error", error=error.code)
        case.update(
            wall_ms=round((time.perf_counter() - started) * 1000, 2),
            cpu_ms=round((time.process_time() - cpu) * 1000, 2),
            rss_bytes=process.memory_info().rss,
        )
        report["cases"].append(case)
        report["latency_by_phase"] = {
            key: percentiles([item["wall_ms"] for item in report["cases"] if item["phase"] == key])
            for key in ["cold", "warm"]
        }
        report["latency_by_condition"] = {
            key: percentiles(
                [item["wall_ms"] for item in report["cases"] if item["phase"] == "warm" and item["condition"] == key]
            )
            for key in sorted({item["condition"] for item in report["cases"]})
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
        print(json.dumps({key: case[key] for key in ["id", "phase", "wall_ms", "status", "error"]}), flush=True)
    print(json.dumps(report["latency_by_phase"]), flush=True)


if __name__ == "__main__":
    main()
