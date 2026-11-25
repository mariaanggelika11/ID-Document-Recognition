"""Weak short attributes are reread from pixels; lookalikes are never substituted by rule."""

import numpy as np

from app.ocr.refinement import refine_short_attributes
from app.schemas.models import Evidence, FieldResult


def specimen(score=0.28, association=0.93):
    line = Evidence(id="weak", text="1", confidence=score, bbox=[[100, 120], [120, 120], [120, 150], [100, 150]])
    fields = {
        "restrictions": FieldResult(
            value="1",
            raw_value="1",
            ocr_confidence=score,
            association_confidence=association,
            evidence_ids=["weak"],
            extraction_method="label_below",
            status="needs_review",
        )
    }
    return [line], fields


class CropReader:
    def __init__(self, text="T", score=0.99, bbox=None):
        self.calls = 0
        self.text, self.score = text, score
        self.bbox = bbox or [[24, 24], [44, 24], [44, 54], [24, 54]]

    def recognize(self, image):
        self.calls += 1
        assert image.shape[0] > 30 and image.shape[1] > 20
        return [Evidence(id="crop-token", text=self.text, confidence=self.score, bbox=self.bbox)]


def test_stronger_image_reading_preserves_initial_evidence_and_coordinates():
    evidence, fields = specimen()
    engine = CropReader()
    result, events = refine_short_attributes(engine, np.zeros((500, 500, 3), dtype=np.uint8), evidence, fields)
    assert engine.calls == 1
    assert evidence[0].text == "1" and result[0].text == "1"
    assert result[-1].text == "T" and result[-1].id != "weak"
    assert result[-1].bbox == [[100, 120], [120, 120], [120, 150], [100, 150]]
    assert events[0]["original_raw_value"] == "1" and events[0]["new_raw_value"] == "T"
    assert events[0]["accepted"]


def test_high_confidence_or_weakly_associated_attributes_do_not_trigger_retry():
    for confidence, association in ((0.98, 0.93), (0.28, 0.6)):
        evidence, fields = specimen(confidence, association)
        engine = CropReader()
        result, events = refine_short_attributes(engine, np.zeros((500, 500, 3), dtype=np.uint8), evidence, fields)
        assert engine.calls == 0 and result == evidence and events == []


def test_low_confidence_retry_does_not_translate_one_into_letter_t():
    evidence, fields = specimen()
    result, events = refine_short_attributes(
        CropReader("T", 0.65), np.zeros((500, 500, 3), dtype=np.uint8), evidence, fields
    )
    assert len(result) == 1 and result[0].text == "1"
    assert events[0]["accepted"] is False


def test_confident_text_outside_original_token_does_not_replace_it():
    evidence, fields = specimen()
    reader = CropReader(bbox=[[0, 0], [7, 0], [7, 7], [0, 7]])
    result, events = refine_short_attributes(reader, np.zeros((500, 500, 3), dtype=np.uint8), evidence, fields)
    assert len(result) == 1 and events[0]["accepted"] is False
