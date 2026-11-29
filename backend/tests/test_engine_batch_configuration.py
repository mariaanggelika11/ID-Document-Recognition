"""Batch configuration reaches real engine boundaries without loading OCR models."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from app.main import create_app
from app.ocr import engine as engine_module
from app.ocr.engine import PaddleEngine
from conftest import FixtureEngine
from fastapi.testclient import TestClient


@pytest.fixture
def pipeline_factory(monkeypatch):
    constructed = []

    class Pipeline:
        def __init__(self, options):
            self.options = options
            self.primary = len(constructed) == 1

        def predict(self, _image, **_options):
            return [
                {
                    "rec_texts": ["AUTHORED PRIMARY" if self.primary else "AUTHORED ALTERNATE"],
                    "rec_scores": [0.99],
                    "rec_polys": [[[0, 0], [120, 0], [120, 24], [0, 24]]],
                }
            ]

    def factory(**options):
        constructed.append(options)
        return Pipeline(options)

    monkeypatch.setitem(sys.modules, "paddleocr", SimpleNamespace(PaddleOCR=factory))
    monkeypatch.setattr(engine_module, "version", lambda _name: "test-package-version")
    return constructed


@pytest.mark.parametrize("batch_size", [1, 6, 32])
def test_batch_configuration_reaches_native_constructor_and_ready_without_reloading(
    settings, pipeline_factory, batch_size
):
    configured = replace(settings, recognition_batch_size=batch_size)
    engine = PaddleEngine(configured)
    first = engine.ready()
    second = engine.ready()
    assert first == second
    assert first["recognition_batch_size"] == batch_size and first["ready"] is True
    assert first["alternative_recognition_batch_size"] == configured.alternative_recognition_batch_size
    assert engine.load_count == len(pipeline_factory) == 1
    options = pipeline_factory[0]
    assert options["text_recognition_batch_size"] == batch_size
    assert options["text_detection_model_name"] == configured.detection_model
    assert options["text_recognition_model_name"] == configured.recognition_model
    assert options["enable_mkldnn"] is False
    assert "text_det_limit_side_len" not in options
    assert "text_det_thresh" not in options and "text_rec_score_thresh" not in options
    evidence = engine.recognize(np.zeros((40, 120, 3), np.uint8))
    assert evidence[0].text == "AUTHORED PRIMARY" and len(pipeline_factory) == 1


@pytest.mark.parametrize("batch_size", [1, 32])
@pytest.mark.parametrize("alternative_batch_size", [6, 7])
def test_alternative_recognizer_uses_its_independent_batch_configuration(
    settings, pipeline_factory, batch_size, alternative_batch_size
):
    configured = replace(
        settings,
        recognition_batch_size=batch_size,
        alternative_recognition_batch_size=alternative_batch_size,
    )
    assert configured.alternative_recognition_model != configured.recognition_model
    engine = PaddleEngine(configured)
    image = np.zeros((40, 120, 3), np.uint8)
    assert engine.recognize(image)[0].text == "AUTHORED PRIMARY"
    assert engine.recognize_alternative(image)[0].text == "AUTHORED ALTERNATE"
    assert engine.recognize_alternative(image)[0].text == "AUTHORED ALTERNATE"
    assert engine.recognize(image)[0].text == "AUTHORED PRIMARY"
    assert len(pipeline_factory) == 2
    primary, alternate = pipeline_factory
    assert primary["text_recognition_batch_size"] == batch_size
    assert alternate["text_recognition_batch_size"] == alternative_batch_size
    assert engine.ready()["recognition_batch_size"] == batch_size
    assert primary["text_recognition_model_name"] == configured.recognition_model
    assert alternate["text_recognition_model_name"] == configured.alternative_recognition_model
    assert primary["text_detection_model_name"] == alternate["text_detection_model_name"]


@pytest.mark.parametrize("batch_size", [-1, 0, 33, 100])
@pytest.mark.parametrize(
    "setting, environment_name",
    [
        ("recognition_batch_size", "OCR_RECOGNITION_BATCH_SIZE"),
        ("alternative_recognition_batch_size", "OCR_ALTERNATIVE_RECOGNITION_BATCH_SIZE"),
    ],
)
def test_out_of_bounds_recognition_batches_fail_configuration_validation(
    settings, batch_size, setting, environment_name
):
    with pytest.raises(RuntimeError, match=environment_name):
        replace(settings, **{setting: batch_size}).validate()


@pytest.mark.parametrize("batch_size", [1, 32])
@pytest.mark.parametrize("setting", ["recognition_batch_size", "alternative_recognition_batch_size"])
def test_supported_batch_boundaries_validate(settings, batch_size, setting):
    replace(settings, **{setting: batch_size}).validate()


@pytest.mark.parametrize(
    "primary_value, alternative_value, expected",
    [(None, None, [1, 6]), ("7", None, [7, 6]), (None, "7", [1, 7]), ("32", "7", [32, 7])],
)
def test_defaults_and_independent_environment_overrides_load_before_engine_creation(
    primary_value, alternative_value, expected
):
    # Settings defaults are read at import; a fresh interpreter tests actual
    # configuration behavior without reloading the shared API modules in pytest.
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    environment.pop("OCR_RECOGNITION_BATCH_SIZE", None)
    environment.pop("OCR_ALTERNATIVE_RECOGNITION_BATCH_SIZE", None)
    if primary_value is not None:
        environment["OCR_RECOGNITION_BATCH_SIZE"] = primary_value
    if alternative_value is not None:
        environment["OCR_ALTERNATIVE_RECOGNITION_BATCH_SIZE"] = alternative_value
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from app.core.config import Settings; s=Settings(); "
            "print(json.dumps([s.recognition_batch_size,s.alternative_recognition_batch_size]))",
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == expected


@pytest.mark.parametrize("batch_size, alternative_batch_size", [(1, 6), (32, 7)])
def test_capabilities_and_recognition_expose_both_effective_batches(
    settings, synthetic_evidence, image_bytes, auth, batch_size, alternative_batch_size
):
    configured = replace(
        settings, recognition_batch_size=batch_size, alternative_recognition_batch_size=alternative_batch_size
    )
    with TestClient(create_app(configured, FixtureEngine(synthetic_evidence))) as client:
        capabilities = client.get("/api/v1/capabilities", headers=auth)
        assert capabilities.status_code == 200
        assert capabilities.json()["recognition_batch_size"] == batch_size
        assert capabilities.json()["alternative_recognition_batch_size"] == alternative_batch_size
        response = client.post(
            "/api/v1/ocr/driver-license/front",
            headers=auth,
            files={"file": ("authored.png", image_bytes, "image/png")},
        )
    assert response.status_code == 200
    result = response.json()
    assert result["processing"]["recognition_batch_size"] == batch_size
    assert result["processing"]["alternative_recognition_batch_size"] == alternative_batch_size
    assert result["fields"]["license_number"]["value"] == "00012345"
    assert result["fields"]["date_of_birth"]["value"] == "1995-06-15"
