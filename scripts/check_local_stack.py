"""Exercise Next -> FastAPI -> real OCR with an explicitly synthetic local image."""

import argparse
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3000")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password:
        parser.error("Only a local stack may be exercised.")
    base = args.url.rstrip("/")
    opener = build_opener(ProxyHandler({}))

    def call(path, body=None, content_type=None):
        headers = {"Origin": base}
        if content_type:
            headers["Content-Type"] = content_type
        request = Request(base + path, data=body, headers=headers)
        with opener.open(request, timeout=180) as response:
            assert response.headers.get("Cache-Control") == "no-store"
            return json.load(response)

    image = args.image.read_bytes()
    if len(image) > 10 * 1024 * 1024:
        parser.error("Image exceeds the test upload limit.")
    boundary = "clearline-smoke-" + uuid.uuid4().hex
    body = (
        "--"
        + boundary
        + '\r\nContent-Disposition: form-data; name="file"; filename="synthetic.png"\r\nContent-Type: image/png\r\n\r\n'
    ).encode()
    body += image + ("\r\n--" + boundary + "--\r\n").encode()
    started = time.monotonic()
    capabilities = call("/api/capabilities")
    assert capabilities["validated_jurisdictions"] == []
    result = call("/api/ocr", body, "multipart/form-data; boundary=" + boundary)
    assert result["processing"]["engine"] == "paddleocr", "Must use the actual engine"
    assert len(result["evidence"]) > 0, "Real engine returned no text"
    assert result["requires_review"] is True
    assert result["validation"]["document_authenticity_verified"] is False
    assert result["validation"]["dmv_record_verified"] is False
    assert result["review_token"]
    original = result["fields"]["license_number"]["value"]
    payload = json.dumps({"result": result, "corrections": {"license_number": "00000001"}}).encode()
    reviewed = call("/api/review", payload, "application/json")
    field = reviewed["fields"]["license_number"]
    assert field["value"] == "00000001" and field["source"] == "user"
    assert field["original_value"] == original
    report = {
        "test_kind": "actual_local_next_fastapi_paddleocr_synthetic_only",
        "passed": True,
        "recognized_lines": len(result["evidence"]),
        "engine": result["processing"],
        "license_number_exact_match": original == "00012345",
        "manual_correction_provenance_preserved": True,
        "total_client_duration_ms": round((time.monotonic() - started) * 1000, 1),
        "coverage_claim": "No authorized real-state/card-design benchmark; this is an artificial label sheet.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
