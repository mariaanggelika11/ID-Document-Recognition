# Clearline OCR backend

Stateless local OCR service for front-side US driver-license data capture. It does not verify identity, authenticity, or DMV status. The jurisdiction registry contains 51 entries; no state card design is validated.

From project root (Python 3.11 recommended):

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
python3 scripts/configure_local.py
.venv/bin/uvicorn --app-dir backend --env-file backend/.env app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

From `backend/`, run `../.venv/bin/pytest` and `../.venv/bin/ruff check app tests`.

Protected endpoints fail closed if `OCR_API_KEY` is missing; configure the service before scanning. `GET /api/ready` initializes the actual OCR model and returns 503 when unavailable. The first call may download model weights into the engine's user cache. Prepare these weights before production and set `OCR_DETECTION_MODEL_DIR` / `OCR_RECOGNITION_MODEL_DIR` to audited local paths. Restrict runtime egress once models are prepared. Application code sends no uploaded images or recognized text to third-party inference APIs.

The PaddleOCR 3.7.0 / PaddleX 3.7.2 adapter calls `PaddleOCR(...).predict(numpy_bgr_image)` and reads `rec_texts`, `rec_scores`, `rec_polys`. Detection and recognition model names are explicit; mutable default model selections are avoided. The default English recognition model is v4, and detection is v5 mobile. The adapter disables document orientation/unwarping models; only EXIF orientation and conservative contour perspective correction are implemented. A user may rotate before scanning. CPU default; a compatible GPU Paddle wheel and separately verified deployment are required for `OCR_DEVICE=gpu:0`.

Official API references checked during implementation:

- [PaddleOCR 3.7.0 OCR pipeline source](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.7.0/paddleocr/_pipelines/ocr.py)
- [PaddleOCR general pipeline documentation](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/OCR.html)

PaddleX is explicitly pinned and uses only its `ocr-core` dependencies. A single OpenCV distribution, `opencv-contrib-python==4.10.0.84`, satisfies PaddleX; do not also install an OpenCV headless package into the same environment because both write the `cv2` namespace. Linux containers supply `libgl1` even though the application calls no OpenCV GUI functions.

The generic profile intentionally has no invented state-specific coordinates. Field extraction associates visible labels with inline, right, and below text using bounding boxes, avoids borrowing across another label, and escalates conflicting candidates. Unlabeled personal names and concatenated full-name fields are not invented. Dates accept four-digit years only. US_DRIVER_LICENSE establishes the documented MDY input context, so 10/01/2033 becomes 2033-10-01 with raw text and context provenance retained. Unknown documents without date-order context remain unresolved when day/month order is ambiguous. Separator repair is limited to complete numeric date candidates and calendar validation; no global character replacement is applied. Given names are preserved as printed and are not split into first/middle names without evidence. REAL ID visual stars and whole-document orientation inference are not implemented. All generic layouts require human review; confidence of correctness remains null while separate OCR and association scores are explicitly uncalibrated.

The service has a bounded inference executor; a timed-out thread retains its capacity slot until computation ends. Python threads cannot forcibly terminate native OCR; use a supervised process/container with memory/CPU limits for production isolation. Rate limiting is process-local, not a distributed quota. `/api/health` is liveness only, not proof that models can load.

Images and extracted results stay in request memory. The API never writes them to disk. Multipart parsing may spool input to temporary files depending on Starlette thresholds; uploads are closed immediately after reading, so the OS temporary directory must be private, ephemeral, and excluded from backups. Request bodies are capped before multipart decoding. Python memory is reclaimed normally, not cryptographically zeroized. Frontend/reverse-proxy/host retention needs separate review.

See [API contract](CONTRACT.md). Manual review is a stateless revalidation endpoint: callers submit the complete signed result and separate corrections. HMAC authenticates the full prior result using the service key, and rejects tampering with machine evidence or provenance. It preserves evidence and raw values for the current session. Key rotation invalidates old review tokens; development without a service key uses an ephemeral process secret. This is not a durable user-attributed audit record. Authentication is a service-to-service key; user identity and enterprise authorization belong at the gateway/Next server.

Development diagnostics require APP_ENV=development, OCR_DIAGNOSTICS_ENABLED=true, authentication and an explicit multipart diagnostics=true request. Production rejects them. Default responses contain no candidate trace; OCR evidence remains available for normal review. See docs/ocr/OCR_REVISION_REPORT.md at the project root for the tested Maryland correction.
