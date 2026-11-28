import asyncio
import hmac
import time
import uuid
from collections import defaultdict, deque

from starlette.datastructures import Headers
from starlette.responses import JSONResponse


class SecurityMiddleware:
    """Single-process limiter and streaming body cap; production needs an edge/global limiter."""

    def __init__(self, app, settings):
        self.app = app
        self.settings = settings
        self.requests = defaultdict(deque)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        headers = Headers(scope=scope)
        path = scope["path"]
        is_ocr = scope["method"] == "POST" and path in {"/api/ocr/front", "/api/v1/ocr/driver-license/front"}
        if is_ocr:
            scope["state"]["processing_admitted"] = time.monotonic()

        async def response_error(code, message, status):
            response = JSONResponse(
                {"error": {"code": code, "message": message, "request_id": request_id}},
                status_code=status,
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Request-ID": request_id},
            )
            return await response(scope, receive, send)

        preflight = (
            scope["method"] == "OPTIONS" and headers.get("origin") and headers.get("access-control-request-method")
        )
        protected = path.startswith("/api/") and path not in ("/api/health",) and not preflight
        if protected and not self.settings.api_key:
            return await response_error(
                "SERVICE_NOT_CONFIGURED",
                "The OCR service key is not configured. Run local configuration before using protected APIs.",
                503,
            )
        if (
            protected
            and self.settings.api_key
            and not hmac.compare_digest(headers.get("x-api-key", ""), self.settings.api_key)
        ):
            return await response_error("UNAUTHORIZED", "A valid service API key is required.", 401)
        if protected:
            now = time.monotonic()
            client = scope.get("client")
            key = client[0] if client else "unknown"
            # Evict stale entries and bound cardinality; never trust forwarded-for without a trusted proxy.
            if len(self.requests) > 10000:
                self.requests = defaultdict(deque, {k: v for k, v in self.requests.items() if v and v[-1] > now - 60})
            bucket = self.requests[key]
            while bucket and bucket[0] < now - 60:
                bucket.popleft()
            if len(bucket) >= self.settings.requests_per_minute:
                return await response_error("RATE_LIMITED", "Too many requests. Wait a minute and try again.", 429)
            bucket.append(now)
        body = None
        if scope["method"] in ("POST", "PUT", "PATCH"):
            limit = 2 * 1024 * 1024 if path.endswith("/review") else self.settings.max_upload_bytes + 65536
            try:
                length = int(headers.get("content-length", "0"))
            except ValueError:
                return await response_error("INVALID_CONTENT_LENGTH", "Invalid request size.", 400)
            if length < 0:
                return await response_error("INVALID_CONTENT_LENGTH", "Invalid request size.", 400)
            if length > limit:
                return await response_error("PAYLOAD_TOO_LARGE", "The request exceeds the upload size limit.", 413)
            buffer = bytearray()
            deadline = time.monotonic() + self.settings.upload_timeout
            if is_ocr:
                deadline = min(
                    deadline, scope["state"]["processing_admitted"] + self.settings.processing_budget_seconds
                )
            while True:
                try:
                    event = await asyncio.wait_for(receive(), timeout=max(0.001, deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    return await response_error(
                        "UPLOAD_TIMEOUT", "Upload timed out. Check your connection and retry.", 408
                    )
                if event["type"] == "http.disconnect":
                    return
                buffer.extend(event.get("body", b""))
                if len(buffer) > limit:
                    return await response_error("PAYLOAD_TOO_LARGE", "The request exceeds the upload size limit.", 413)
                if not event.get("more_body", False):
                    break
            body = bytes(buffer)
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if body is None:
                return await receive()
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def safe_send(event):
            if event["type"] == "http.response.start":
                event["headers"] = list(event.get("headers", [])) + [
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-request-id", request_id.encode()),
                    (b"referrer-policy", b"no-referrer"),
                ]
            await send(event)

        await self.app(scope, bounded_receive, safe_send)
