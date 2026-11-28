"""Deadline/admission regressions use injected OCR, not accuracy benchmarks."""

import asyncio
import time
from dataclasses import replace

import pytest
from app.core.errors import ServiceError
from app.security.middleware import SecurityMiddleware
from app.services.recognition import RecognitionService
from app.services.robust_recognition import ReadingBudget
from conftest import FixtureEngine


def test_legacy_timeout_cannot_expand_processing_budget(settings):
    assert replace(settings, inference_timeout=90).processing_budget_seconds == 10
    assert replace(settings, inference_timeout=2).processing_budget_seconds == 2


def test_retry_is_not_launched_when_observed_cost_will_not_fit():
    now = [0.0]

    class TimedEngine:
        calls = 0

        def recognize(self, _pixels):
            self.calls += 1
            now[0] += 3
            return []

    engine = TimedEngine()
    budget = ReadingBudget(engine, 7, deadline=5, clock=lambda: now[0])
    assert budget.recognize(None) == []
    assert budget.remaining == 0
    with pytest.raises(ServiceError) as error:
        budget.recognize(None)
    assert error.value.code == "OCR_TIMEOUT"
    assert engine.calls == 1
    assert budget.deadline_exceeded is False
    assert budget.deadline_stop_reason == "insufficient_time_for_retry"
    assert budget.inference_timings == [{"method": "recognize", "duration_ms": 3000.0}]


def test_expired_admission_does_not_decode_or_call_engine(monkeypatch, settings):
    def unexpected_decode(*_):
        raise AssertionError("Expired requests must not decode another image")

    monkeypatch.setattr("app.services.recognition.prepare_image", unexpected_decode)
    with pytest.raises(ServiceError) as error:
        RecognitionService(settings, FixtureEngine([])).recognize(
            b"unprocessed", "image/png", "expired-admission", deadline=time.monotonic() - 1
        )
    assert error.value.code == "OCR_TIMEOUT"


def test_slow_preprocessing_spends_the_same_budget(monkeypatch, settings, image_bytes):
    from app.services import recognition

    real_prepare = recognition.prepare_image
    now = [0.0]

    def prepare(*args):
        result = real_prepare(*args)
        now[0] = 11.0
        return result

    class NeverEngine(FixtureEngine):
        def recognize(self, _pixels):
            raise AssertionError("Preprocessing consumed the deadline; no OCR may start")

    monkeypatch.setattr(recognition.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(recognition, "prepare_image", prepare)
    with pytest.raises(ServiceError) as error:
        RecognitionService(settings, NeverEngine([])).recognize(image_bytes, "image/png", "slow-decode")
    assert error.value.code == "OCR_TIMEOUT"


def test_time_limited_retry_preserves_partial_fields_and_honest_timings(
    monkeypatch, settings, image_bytes, synthetic_evidence
):
    from app.services import recognition

    now = [0.0]

    class SlowPrimary(FixtureEngine):
        calls = 0

        def recognize(self, pixels):
            self.calls += 1
            if self.calls != 1:
                raise AssertionError("A second inference will not fit")
            now[0] = 3.0
            return super().recognize(pixels)

    engine = SlowPrimary([item for item in synthetic_evidence if item.id != "fn"])
    monkeypatch.setattr(recognition.time, "monotonic", lambda: now[0])
    result = RecognitionService(replace(settings, robust_retry_enabled=True), engine).recognize(
        image_bytes, "image/png", "partial-budget", deadline=5
    )
    assert engine.calls == 1
    assert result.fields["license_number"].value == "00012345"
    assert result.fields["first_name"].value is None
    assert result.requires_review is True
    assert result.processing["budget_exhausted"] is True
    assert result.processing["deadline_exceeded"] is False
    assert result.processing["duration_ms"] == 3000
    assert result.processing["stage_timings_ms"]["primary_ocr"] == 3000
    assert result.processing["ocr_inference_count"] == 1
    assert "PROCESSING_BUDGET_EXHAUSTED" in {item.code for item in result.warnings}
    assert all(value.confidence is None for value in result.fields.values())


def test_slow_upload_uses_admission_budget_before_endpoint(settings):
    called = []
    sent = []

    async def endpoint(*_):
        called.append(True)

    async def receive():
        await asyncio.sleep(0.06)
        return {"type": "http.request", "body": b"image", "more_body": False}

    async def send(event):
        sent.append(event)

    middleware = SecurityMiddleware(endpoint, replace(settings, upload_timeout=15, inference_timeout=0.02))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/ocr/driver-license/front",
        "headers": [(b"x-api-key", settings.api_key.encode())],
        "client": ("local-test", 1),
    }
    asyncio.run(middleware(scope, receive, send))
    assert called == []
    assert scope["state"]["processing_admitted"] > 0
    assert sent[0]["status"] == 408
    assert b"UPLOAD_TIMEOUT" in sent[1]["body"]
