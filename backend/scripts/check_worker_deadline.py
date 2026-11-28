"""Actual loopback native-inference deadline/recovery probe; outputs no field values."""

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_service_concurrency import post

ROOT = Path(__file__).resolve().parents[2]


def get(key, route):
    request = urllib.request.Request("http://127.0.0.1:8000" + route, headers={"X-API-Key": key})
    started = time.monotonic()
    try:
        response = urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read()), round((time.monotonic() - started) * 1000, 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    key = dotenv_values(ROOT / "backend/.env")["OCR_API_KEY"]
    capabilities = get(key, "/api/v1/capabilities")[1]
    manifest = json.loads((ROOT / "artifacts/private/official-specimens/ca-2025-specimen.dataset.json").read_text())
    sample = next(item for item in manifest["samples"] if "manual" not in item["id"] and "crop" not in item["id"])
    path = Path(sample["image_path"])
    if not path.is_absolute():
        path = ROOT / "artifacts/private/official-specimens" / path
    assert sample["authorization"]["evaluation_permitted"]
    before_ready = get(key, "/api/ready")
    status, body, elapsed = post("http://127.0.0.1:8000", key, path)
    recovery = []
    until = time.monotonic() + 18
    while time.monotonic() < until:
        ready_status, ready, duration = get(key, "/api/ready")
        recovery.append(
            {
                "status": ready_status,
                "elapsed_ms": duration,
                "error_code": ready.get("error", {}).get("code"),
                "worker_generation": ready.get("worker_generation"),
                "terminated_timeouts": ready.get("terminated_timeouts"),
            }
        )
        if ready_status == 200:
            break
        time.sleep(0.15)
    result = {
        "route_mocks": False,
        "sample_kind": "official_specimen_unverified_annotation",
        "image_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "accuracy_scored": False,
        "pipeline_revision": capabilities["pipeline_revision"],
        "execution_mode": capabilities.get("execution_mode", "legacy_thread"),
        "budget_seconds": capabilities["processing_budget_seconds"],
        "initial_ready_status": before_ready[0],
        "http_status": status,
        "elapsed_ms": elapsed,
        "error_code": body.get("error", {}).get("code"),
        "processing": body.get("processing"),
        "recovery_checks": recovery,
        "post_timeout_busy_count": sum(row["status"] == 429 for row in recovery),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
