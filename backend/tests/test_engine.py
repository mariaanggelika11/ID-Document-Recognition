from types import SimpleNamespace

import numpy as np
import pytest

from app.core.errors import ServiceError
from app.ocr.engine import PaddleEngine


def test_paddle3_result_adapter(settings):
    class Pipeline:
        def predict(self, image):
            return [
                {
                    "rec_texts": ["DL 00012345", ""],
                    "rec_scores": np.array([0.98, 0.2]),
                    "rec_polys": np.array(
                        [[[0, 0], [100, 0], [100, 20], [0, 20]], [[0, 30], [100, 30], [100, 50], [0, 50]]]
                    ),
                }
            ]

    engine = PaddleEngine(settings)
    engine._pipeline = Pipeline()
    lines = engine.recognize(np.zeros((60, 100, 3), dtype=np.uint8))
    assert len(lines) == 1 and lines[0].text == "DL 00012345"
    assert lines[0].confidence == pytest.approx(0.98)
    assert lines[0].bbox[2] == [100.0, 20.0]


def test_paddle3_wrapped_json_adapter(settings):
    class Pipeline:
        def predict(self, image):
            return [
                SimpleNamespace(
                    json={
                        "res": {
                            "rec_texts": ["FN SAMPLE"],
                            "rec_scores": [0.9],
                            "rec_polys": [[[0, 0], [100, 0], [100, 20], [0, 20]]],
                        }
                    }
                )
            ]

    engine = PaddleEngine(settings)
    engine._pipeline = Pipeline()
    assert engine.recognize(np.zeros((40, 100, 3), dtype=np.uint8))[0].text == "FN SAMPLE"


def test_engine_failure_does_not_leak_private_text(settings):
    class Pipeline:
        def predict(self, image):
            raise ValueError("private-license-value")

    engine = PaddleEngine(settings)
    engine._pipeline = Pipeline()
    with pytest.raises(ServiceError) as error:
        engine.recognize(np.zeros((40, 100, 3), dtype=np.uint8))
    assert error.value.code == "OCR_INFERENCE_FAILED"
    assert "private-license-value" not in str(error.value)
    assert "private-license-value" not in error.value.message
