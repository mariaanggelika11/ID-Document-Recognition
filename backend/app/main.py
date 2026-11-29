import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.classification.jurisdictions import coverage_registry
from app.core.config import Settings
from app.core.errors import ServiceError
from app.core.version import PIPELINE_REVISION
from app.ocr.engine import PaddleEngine
from app.schemas.models import FIELD_NAMES, OCRResult, ReviewRequest
from app.security.middleware import SecurityMiddleware
from app.security.signatures import ResultSigner
from app.services.diagnostics import refresh_review_diagnostics
from app.services.process_worker import ProcessWorkerPool
from app.services.recognition import RecognitionService
from app.validation.rules import apply_corrections


def create_app(settings=None, engine=None):
    settings = settings or Settings()
    settings.validate()
    isolated = engine is None and settings.execution_mode == "process"
    engine = engine or PaddleEngine(settings)
    executor = ThreadPoolExecutor(max_workers=settings.inference_concurrency, thread_name_prefix="ocr")
    slots = threading.BoundedSemaphore(settings.inference_concurrency)
    service = ProcessWorkerPool(settings) if isolated else RecognitionService(settings, engine)
    signer = ResultSigner(settings.api_key)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if isolated:
                await asyncio.to_thread(service.close)
            executor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(
        title="Clearline Driver License OCR API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.environment != "production" else None,
    )
    app.state.engine = engine
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
    )
    app.add_middleware(SecurityMiddleware, settings=settings)

    def error_response(request, code, message, status):
        return JSONResponse(
            {"error": {"code": code, "message": message, "request_id": request.state.request_id}}, status_code=status
        )

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, error: ServiceError):
        return error_response(request, error.code, error.message, error.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        # Pydantic errors contain submitted field values; never return/log those values.
        return error_response(request, "INVALID_REQUEST", "The request does not match the API contract.", 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        codes = {400: "MALFORMED_REQUEST", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        messages = {
            400: "The request could not be parsed. Check the upload format.",
            404: "This endpoint does not exist.",
            405: "This HTTP method is not supported.",
        }
        return error_response(
            request,
            codes.get(error.status_code, "HTTP_ERROR"),
            messages.get(error.status_code, "The request could not be completed."),
            error.status_code,
        )

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception):
        return error_response(
            request, "INTERNAL_ERROR", "The request could not be completed. Retry or contact the administrator.", 500
        )

    async def run_bounded(function, *args, deadline=None, on_cancel=None):
        deadline = deadline if deadline is not None else time.monotonic() + settings.processing_budget_seconds
        if deadline <= time.monotonic():
            raise ServiceError("OCR_TIMEOUT", "The processing time budget was reached.", 504)
        if not slots.acquire(blocking=False):
            raise ServiceError("OCR_BUSY", "The OCR worker is busy. Try again shortly.", 429)
        try:
            future = executor.submit(function, *args)
        except Exception:
            slots.release()
            raise
        # A timed-out thread cannot be killed safely. Keep its slot until it finishes.
        future.add_done_callback(lambda _: slots.release())
        try:
            return await asyncio.wait_for(
                asyncio.shield(asyncio.wrap_future(future)), timeout=max(0, deadline - time.monotonic())
            )
        except asyncio.TimeoutError:
            if on_cancel:
                on_cancel()
            raise ServiceError(
                "OCR_TIMEOUT", "Recognition took too long. Retry with a smaller, sharper image.", 504
            ) from None
        except asyncio.CancelledError:
            if on_cancel:
                on_cancel()
            raise

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": "0.1.0", "environment": settings.environment}

    @app.get("/api/ready")
    async def ready():
        return await run_bounded(service.ready if isolated else engine.ready)

    @app.get("/api/v1/jurisdictions")
    async def jurisdictions():
        return {"jurisdictions": coverage_registry(), "registry_count": 51, "validated_layout_count": 0}

    @app.get("/api/v1/capabilities")
    async def capabilities():
        return {
            "pipeline_revision": PIPELINE_REVISION,
            "document_types": ["US_DRIVER_LICENSE"],
            "sides": ["FRONT"],
            "media_types": ["image/jpeg", "image/png", "image/webp"],
            "max_upload_bytes": settings.max_upload_bytes,
            "fields": list(FIELD_NAMES),
            "engine": engine.name,
            "recognition_batch_size": settings.recognition_batch_size,
            "alternative_recognition_batch_size": settings.alternative_recognition_batch_size,
            "scores_calibrated": False,
            "validated_jurisdictions": [],
            "registry_count": 51,
            "document_authenticity_verification": False,
            "dmv_record_verification": False,
            "persistence_enabled": False,
            "diagnostics_enabled": settings.can_diagnose,
            "processing_budget_seconds": settings.processing_budget_seconds,
            "execution_mode": "isolated_process" if isolated else "thread",
            "alternative_reading_policy": settings.alternative_reading_policy,
            "automatic_orientation": "EXIF plus bounded OCR-supported 90/180/270-degree retries"
            if settings.robust_retry_enabled
            else "EXIF only; rotate image manually if needed",
            "limitations": [
                "No authorized state-design dataset",
                "Generic label and spatial extraction requires review",
                "No REAL ID star detector",
                "No identity or authenticity verification",
            ],
        }

    @app.post("/api/ocr/front", response_model=OCRResult, include_in_schema=False)
    @app.post("/api/v1/ocr/driver-license/front", response_model=OCRResult)
    async def recognize(request: Request, file: UploadFile = File(...), diagnostics: bool = Form(False)):
        admitted = getattr(request.state, "processing_admitted", None) or time.monotonic()
        deadline = admitted + settings.processing_budget_seconds
        if diagnostics and not settings.can_diagnose:
            await file.close()
            raise ServiceError(
                "DIAGNOSTICS_DISABLED",
                "OCR diagnostics require an explicitly enabled development environment.",
                403,
            )
        try:
            payload = await file.read(settings.max_upload_bytes + 1)
        finally:
            await file.close()
        if len(payload) > settings.max_upload_bytes:
            raise ServiceError("FILE_TOO_LARGE", "The image exceeds the upload size limit.", 413)
        cancel_event = threading.Event() if isolated else None
        arguments = (payload, file.content_type, request.state.request_id, diagnostics, deadline, admitted)
        if isolated:
            arguments += (cancel_event,)
        task = asyncio.create_task(
            run_bounded(
                service.recognize,
                *arguments,
                deadline=deadline,
                on_cancel=cancel_event.set if isolated else None,
            )
        )
        try:
            while isolated and not task.done():
                if await request.is_disconnected():
                    cancel_event.set()
                    task.cancel()
                    raise asyncio.CancelledError
                await asyncio.sleep(0.05)
            return signer.sign(await task)
        except asyncio.CancelledError:
            task.cancel()
            raise

    @app.post("/api/v1/ocr/review", response_model=OCRResult)
    async def review(body: ReviewRequest):
        signer.verify(body.result)
        try:
            return signer.sign(refresh_review_diagnostics(apply_corrections(body.result, body.corrections)))
        except ValueError:
            raise ServiceError(
                "INVALID_CORRECTION", "Use supported field names and values shorter than 201 characters.", 422
            ) from None

    def openapi_schema():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description="Front-side document data extraction. Scores are uncalibrated; this API does not verify identity, authenticity, or DMV records.",
            routes=app.routes,
        )
        schema.setdefault("components", {}).setdefault("securitySchemes", {})["ServiceKey"] = {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": "Service-to-service key. Keep it out of browser bundles.",
        }
        for path, methods in schema["paths"].items():
            if path.startswith("/api/") and path != "/api/health":
                for operation in methods.values():
                    if isinstance(operation, dict):
                        operation["security"] = [{"ServiceKey": []}]
        app.openapi_schema = schema
        return schema

    app.openapi = openapi_schema
    return app


app = create_app()
