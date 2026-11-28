"""Run real OCR against a local API, retaining predictions only in the chosen private dataset directory."""

from __future__ import annotations

import argparse
import json
import math
import mimetypes
import os
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from evaluation.evaluate import load_manifest


class LocalOnlyRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        # Do not forward a document or API credential via a server redirect.
        return None


def request_prediction(opener, request: Request, timeout: float) -> dict:
    """Retain one outcome per attempted input, including transport timeouts.

    Error bodies are deliberately not retained: they can contain source values.
    HTTP 408/504 and socket timeouts remain distinguishable from other failures.
    """
    start = time.monotonic()
    try:
        with opener.open(request, timeout=timeout) as response:
            prediction = json.load(response)
        if (
            not isinstance(prediction, dict)
            or not isinstance(prediction.get("processing", {}), dict)
            or not isinstance(prediction.get("fields"), dict)
            or prediction.get("status") not in ("completed", "needs_review")
            or not isinstance(prediction.get("requires_review"), bool)
        ):
            raise ValueError("Invalid OCR response contract.")
    except HTTPError as error:
        prediction = {"status": "error", "requires_review": True, "fields": {}, "error_status": error.code}
    except (URLError, TimeoutError) as error:
        reason = error.reason if isinstance(error, URLError) else error
        code = "timeout" if isinstance(reason, TimeoutError) else "transport_failure"
        prediction = {"status": "error", "requires_review": True, "fields": {}, "error_status": code}
    except (ValueError, OSError):
        prediction = {"status": "error", "requires_review": True, "fields": {}, "error_status": "invalid_response"}
    processing = prediction.setdefault("processing", {})
    processing["client_duration_ms"] = round((time.monotonic() - start) * 1000, 2)
    processing["client_timeout_ms"] = timeout * 1000
    return prediction


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1/ocr/driver-license/front")
    parser.add_argument("--api-key-env", default="OCR_API_KEY")
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    endpoint = urlparse(args.url)
    # This tool deliberately cannot upload identity documents to external services.
    if (
        endpoint.scheme not in ("http", "https")
        or endpoint.hostname not in ("localhost", "127.0.0.1", "::1")
        or endpoint.username
        or endpoint.password
    ):
        parser.exit(2, "Only an explicitly configured loopback OCR endpoint is supported.\n")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.exit(2, "Timeout must be positive.\n")
    key = os.environ.get(args.api_key_env)
    if not key:
        parser.exit(2, "Set the API key in the configured environment variable.\n")
    manifest_path = args.manifest.resolve()
    opener = build_opener(ProxyHandler({}), LocalOnlyRedirectHandler())
    try:
        manifest = load_manifest(manifest_path)
        for sample in manifest["samples"]:
            image_path = (manifest_path.parent / sample["image_path"]).resolve()
            content_type = mimetypes.guess_type(image_path.name)[0]
            if content_type not in ("image/jpeg", "image/png", "image/webp"):
                raise ValueError("Unsupported evaluation image type.")
            if image_path.stat().st_size > 10 * 1024 * 1024:
                raise ValueError("Evaluation image exceeds 10 MiB.")
            boundary = "ocr-evaluation-" + uuid.uuid4().hex
            body = (
                "--"
                + boundary
                + '\r\nContent-Disposition: form-data; name="file"; filename="sample'
                + image_path.suffix.lower()
                + '"\r\nContent-Type: '
                + content_type
                + "\r\n\r\n"
            ).encode()
            body += image_path.read_bytes() + ("\r\n--" + boundary + "--\r\n").encode()
            request = Request(
                args.url,
                data=body,
                headers={"Content-Type": "multipart/form-data; boundary=" + boundary, "X-API-Key": key},
                method="POST",
            )
            prediction = request_prediction(opener, request, args.timeout)
            output = (manifest_path.parent / sample["prediction_path"]).resolve()
            if output in (image_path, manifest_path):
                raise ValueError("Prediction output must not overwrite dataset source files.")
            output.parent.mkdir(parents=True, exist_ok=True)
            # chmod is restrictive when files are created on POSIX; never print PII.
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(prediction, handle, allow_nan=False)
                handle.write("\n")
    except (ValueError, TypeError, OSError, KeyError):
        parser.exit(2, "Inference evaluation stopped. Check local dataset paths, schema, endpoint and permissions.\n")
    print("Inference complete. Predictions contain sensitive data; use the aggregate evaluator before sharing.")


if __name__ == "__main__":
    main()
