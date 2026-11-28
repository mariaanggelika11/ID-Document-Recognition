"""Probe actual loopback OCR admission and identity isolation with synthetic cards."""

import argparse
import concurrent.futures
import json
import mimetypes
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def post(base_url, api_key, path, barrier=None):
    boundary = "clearline-authored-load-probe"
    media = mimetypes.guess_type(path.name)[0]
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            f"Content-Type: {media}\r\n\r\n"
        ).encode()
        + path.read_bytes()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/v1/ocr/driver-license/front",
        data=body,
        headers={"X-API-Key": api_key, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    if barrier:
        barrier.wait()
    started = time.monotonic()
    try:
        response = urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read()), round((time.monotonic() - started) * 1000, 2)


def matches(result, sample):
    return (
        result.get("document_type") == sample["expected"]["document_type"]
        and result.get("issuing_jurisdiction", {}).get("code") == sample["expected"]["issuing_jurisdiction"]
        and all(
            result.get("fields", {}).get(key, {}).get("value") == truth
            for key, truth in sample["expected"]["fields"].items()
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if urllib.parse.urlsplit(args.base_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("This probe accepts loopback services only.")
    api_key = dotenv_values(ROOT / ".env").get("OCR_API_KEY")
    if not api_key:
        raise SystemExit("Set the existing private backend/.env OCR_API_KEY first.")
    directory = ROOT / "tests/fixtures/robustness"
    manifest = json.loads((directory / "manifest.json").read_text())
    ids = ("california-separated-name-labels-clean", "texas-inline-hyphenated-family-clean")
    samples = [next(sample for sample in manifest["samples"] if sample["id"] == key) for key in ids]
    barrier = threading.Barrier(2)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(post, args.base_url, api_key, directory / sample["image_path"], barrier)
            for sample in samples
        ]
        concurrent_results = [future.result() for future in futures]
    rows = []
    accepted_ids = set()
    for sample, (status, result, duration) in zip(samples, concurrent_results):
        if status == 200:
            accepted_ids.add(result["request_id"])
        rows.append(
            {
                "id": sample["id"],
                "phase": "concurrent",
                "http_status": status,
                "elapsed_ms": duration,
                "correct_identity": matches(result, sample) if status == 200 else None,
                "error_code": result.get("error", {}).get("code"),
            }
        )
    # Reprocess each different identity serially after overload to prove capacity
    # recovers and another request's response never becomes this sample's result.
    for sample in samples:
        status, result, duration = post(args.base_url, api_key, directory / sample["image_path"])
        correct = status == 200 and matches(result, sample) and result["request_id"] not in accepted_ids
        if status == 200:
            accepted_ids.add(result["request_id"])
        rows.append(
            {
                "id": sample["id"],
                "phase": "recovery",
                "http_status": status,
                "elapsed_ms": duration,
                "correct_identity": correct,
            }
        )
    statuses = sorted(record["http_status"] for record in rows if record["phase"] == "concurrent")
    passed = statuses == [200, 429] and all(record["correct_identity"] is not False for record in rows)
    report = {
        "passed": passed,
        "route_mocks": False,
        "concurrent_requests": 2,
        "configured_worker_capacity": 1,
        "notice": "Actual loopback API, two authored identities; one concurrent admission and one explicit OCR_BUSY expected. Not a production load or scale claim.",
        "cases": rows,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
