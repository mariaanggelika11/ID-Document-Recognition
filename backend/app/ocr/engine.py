import json
import logging
import threading
import time
from dataclasses import replace
from importlib.metadata import version

import numpy as np
from app.core.errors import ServiceError
from app.schemas.models import Evidence


class PaddleEngine:
    """PaddleOCR 3.x predict adapter. No fake fallback or external inference API."""

    name = "paddleocr"

    def __init__(self, settings):
        self.settings = settings
        self._pipeline = None
        self._lock = threading.Lock()
        self.model_version = None
        self._alternative = None
        self.load_duration_ms = None
        self.load_count = 0

    @property
    def loaded(self):
        return self._pipeline is not None

    def _load(self):
        if self._pipeline is not None:
            return
        started = time.monotonic()
        try:
            # Avoid library logging of recognized personal data.
            for name in ("paddleocr", "paddlex", "ppocr"):
                logging.getLogger(name).setLevel(logging.ERROR)
            from paddleocr import PaddleOCR

            options = dict(
                device=self.settings.device,
                text_detection_model_name=self.settings.detection_model,
                text_recognition_model_name=self.settings.recognition_model,
                text_recognition_batch_size=self.settings.recognition_batch_size,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                enable_mkldnn=False,
            )
            if self.settings.detection_model_dir:
                options["text_detection_model_dir"] = self.settings.detection_model_dir
            if self.settings.recognition_model_dir:
                options["text_recognition_model_dir"] = self.settings.recognition_model_dir
            self._pipeline = PaddleOCR(**options)
            self.model_version = (
                f"paddleocr-{version('paddleocr')}:{self.settings.detection_model}+{self.settings.recognition_model}"
            )
            self.load_duration_ms = round((time.monotonic() - started) * 1000, 2)
            self.load_count += 1
        except Exception:
            self._pipeline = None
            raise ServiceError(
                "OCR_ENGINE_UNAVAILABLE",
                "The OCR model is unavailable. Ask the administrator to install dependencies and prepare the model cache.",
                503,
            ) from None

    def ready(self):
        with self._lock:
            self._load()
            return {
                "ready": True,
                "engine": self.name,
                "model_version": self.model_version,
                "recognition_batch_size": self.settings.recognition_batch_size,
                "alternative_recognition_batch_size": self.settings.alternative_recognition_batch_size,
            }

    def recognize(self, image):
        return self._recognize(image)

    def recognize_detailed(self, image):
        # Bounded high-resolution detection keeps small labels available on
        # difficult photos. Recognition characters still come from the model.
        return self._recognize(image, text_det_limit_side_len=1600, text_det_limit_type="max")

    def recognize_attribute(self, image):
        # Tiny one-character values can disappear in whole-card detection.
        # Lower detection thresholds only on bounded label-anchored crops;
        # callers still require an exact reread label and a typed, strong value.
        return self._recognize(image, text_det_box_thresh=0.3, text_det_thresh=0.2, text_rec_score_thresh=0.0)

    def recognize_alternative(self, image):
        model = self.settings.alternative_recognition_model
        if not model or model == self.settings.recognition_model:
            return None
        with self._lock:
            if self._alternative is None:
                self._alternative = PaddleEngine(
                    replace(
                        self.settings,
                        recognition_model=model,
                        recognition_batch_size=self.settings.alternative_recognition_batch_size,
                        recognition_model_dir="",
                        alternative_recognition_model="",
                    )
                )
        return self._alternative.recognize(image)

    @property
    def alternative_model_version(self):
        return self._alternative.model_version if self._alternative is not None else None

    def _recognize(self, image, **options):
        with self._lock:
            self._load()
            try:
                results = list(self._pipeline.predict(image, **options))
                evidence = []
                for result in results:
                    # OCRResult inherits dict in PaddleX3; JSON supports alternate result wrappers.
                    data = result if isinstance(result, dict) else result.json
                    if isinstance(data, str):
                        data = json.loads(data)
                    data = data.get("res", data)
                    texts = data.get("rec_texts", [])
                    scores = data.get("rec_scores", [])
                    polygons = data.get("rec_polys", data.get("dt_polys", []))
                    for index, text in enumerate(texts):
                        if not str(text).strip() or index >= len(polygons):
                            continue
                        polygon = np.asarray(polygons[index], dtype=float).reshape(-1, 2)
                        if len(polygon) != 4:
                            continue
                        confidence = float(scores[index]) if index < len(scores) else None
                        evidence.append(
                            Evidence(
                                id=f"text-{len(evidence)}",
                                text=str(text).strip(),
                                confidence=max(0.0, min(1.0, confidence)) if confidence is not None else None,
                                bbox=polygon.tolist(),
                            )
                        )
                return evidence
            except ServiceError:
                raise
            except Exception:
                raise ServiceError(
                    "OCR_INFERENCE_FAILED", "Text recognition failed. Try a sharper image or retry the scan.", 503
                ) from None
