"""Missing single-letter attributes are reread from label-anchored pixels."""

import numpy as np
import pytest
from conftest import line

from app.core.errors import ServiceError
from app.extraction.labels import match_labels
from app.extraction.spatial import extract_fields
from app.extraction.tokens import build_tokens
from app.ocr.attribute_recovery import _crop, recover_missing_attributes
from app.preprocessing.images import PreparedImage
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, FieldResult, Jurisdiction
from app.services.robust_recognition import ReadingBudget


def specimen(label="Set"):
    pixels = np.full((400, 600, 3), 220, np.uint8)
    prepared = PreparedImage(pixels, 600, 400, np.eye(3), {}, pixels.copy())
    evidence = [line(label, x=100, y=100, width=40, id="label")]
    profile = select_profile(Jurisdiction(), evidence, 600, 400)
    return prepared, evidence, profile


class Reader:
    def __init__(self, value="F", label="Sex", score=.95):
        self.calls, self.value, self.label, self.score = 0, value, label, score

    def recognize_attribute(self, pixels):
        self.calls += 1
        assert 40 < pixels.shape[0] < 250 and 40 < pixels.shape[1] < 250
        return [Evidence(id="crop-label", text=self.label, confidence=.85,
                         bbox=[[40, 35], [120, 35], [120, 75], [40, 75]]),
                Evidence(id="crop-value", text=self.value, confidence=self.score,
                         bbox=[[50, 85], [75, 85], [75, 120], [50, 120]])]

    recognize = recognize_attribute


@pytest.mark.parametrize("value", ["M", "F", "X", "U"])
def test_missing_value_is_recovered_only_from_reread_exact_label_and_typed_value(value):
    prepared, evidence, profile = specimen()
    reader = Reader(value)
    recovered, events = recover_missing_attributes(reader, prepared, evidence, {"sex": FieldResult()}, profile,
                                                   document_type="US_DRIVER_LICENSE")
    assert reader.calls == 1 and events[0]["accepted"]
    assert evidence[0].text == "Set" and evidence[0].id == "label"
    field = extract_fields(recovered, profile)["sex"]
    assert field.value == value
    assert field.extraction_method == "label_below"
    assert any(key.startswith("attribute-sex-") for key in field.evidence_ids)
    assert all(0 <= x < 600 and 0 <= y < 400 for item in recovered for x, y in item.bbox)


@pytest.mark.parametrize("label,value,score", [("Set", "F", .99), ("Sex", "1", .99), ("Sex", "F", .6), ("Sex", "", .99)])
def test_uncertain_or_untyped_reading_does_not_fabricate_sex(label, value, score):
    prepared, evidence, profile = specimen()
    recovered, events = recover_missing_attributes(Reader(value, label, score), prepared, evidence, {"sex": FieldResult()},
                                                   profile, document_type="US_DRIVER_LICENSE")
    assert recovered == evidence and not events[0]["accepted"]


def test_an_existing_value_and_a_missing_label_do_not_trigger_rereading():
    prepared, evidence, profile = specimen()
    reader = Reader()
    for source, field in [(evidence, FieldResult(value="M")), ([line("HEIGHT", x=100, y=100)], FieldResult())]:
        recovered, events = recover_missing_attributes(reader, prepared, source, {"sex": field}, profile,
                                                       document_type="US_DRIVER_LICENSE")
        assert recovered == source and not events
    assert reader.calls == 0


def test_unknown_document_and_reserved_inference_budget_skip_rereading():
    prepared, evidence, profile = specimen()
    reader = Reader()
    budget = ReadingBudget(reader, 1)
    for engine, kind, reserve in [(reader, "UNKNOWN", 0), (budget, "US_DRIVER_LICENSE", 1)]:
        recovered, events = recover_missing_attributes(engine, prepared, evidence, {"sex": FieldResult()}, profile,
                                                       document_type=kind, reserve_calls=reserve)
        assert recovered == evidence and not events
    assert reader.calls == 0


def test_retry_failure_preserves_original_evidence():
    prepared, evidence, profile = specimen()
    class Unavailable(Reader):
        def recognize_attribute(self, pixels):
            raise ServiceError("OCR_INFERENCE_FAILED", "Retry unavailable")
    recovered, events = recover_missing_attributes(Unavailable(), prepared, evidence, {"sex": FieldResult()}, profile,
                                                   document_type="US_DRIVER_LICENSE")
    assert recovered == evidence and events[0]["reason"] == "retry_failed"


def test_crops_use_native_source_pixels_and_do_not_enter_the_next_label_column():
    prepared, evidence, profile = specimen()
    prepared.pixels[:] = 0
    prepared.original_pixels[:] = (30, 140, 220)
    evidence.append(line("HEIGHT", x=145, y=100, width=60, id="neighbor"))
    class NativeReader(Reader):
        def recognize_attribute(self, pixels):
            np.testing.assert_allclose(pixels[pixels.shape[0] // 2, pixels.shape[1] // 2], [30, 140, 220], atol=1)
            return super().recognize_attribute(pixels)
    _, events = recover_missing_attributes(NativeReader(), prepared, evidence, {"sex": FieldResult()}, profile,
                                           document_type="US_DRIVER_LICENSE")
    assert events[0]["crop_bbox_processed"][1][0] == 145


def test_crop_coordinates_outside_the_reread_image_are_rejected():
    prepared, evidence, profile = specimen()
    class OutsideReader(Reader):
        def recognize_attribute(self, pixels):
            items = super().recognize_attribute(pixels)
            for item in items:
                item.bbox = [[x + 500, y] for x, y in item.bbox]
            return items
    recovered, events = recover_missing_attributes(OutsideReader(), prepared, evidence, {"sex": FieldResult()}, profile,
                                                   document_type="US_DRIVER_LICENSE")
    assert recovered == evidence and events[0]["reason"] == "reading_outside_crop"


def test_a_name_word_resembling_the_label_is_not_used_as_sex_evidence():
    prepared, evidence, profile = specimen()
    reader = Reader()
    fields = {"sex": FieldResult(), "given_names": FieldResult(value="SET", evidence_ids=["label"])}
    recovered, events = recover_missing_attributes(reader, prepared, evidence, fields, profile,
                                                   document_type="US_DRIVER_LICENSE")
    assert recovered == evidence and events == [] and reader.calls == 0


def test_conflicting_typed_values_in_the_crop_remain_unresolved():
    prepared, evidence, profile = specimen()
    class ConflictingReader(Reader):
        def recognize_attribute(self, pixels):
            return super().recognize_attribute(pixels) + [Evidence(id="conflict", text="M", confidence=.95,
                  bbox=[[90, 85], [115, 85], [115, 120], [90, 120]])]
    recovered, events = recover_missing_attributes(ConflictingReader(), prepared, evidence, {"sex": FieldResult()},
                                                   profile, document_type="US_DRIVER_LICENSE")
    assert recovered == evidence and events[0]["reason"] == "conflicting_crop_readings"


def test_native_identity_crop_preserves_same_edge_pixels_as_the_processed_crop():
    prepared, evidence, profile = specimen()
    prepared.pixels = np.random.default_rng(13).integers(0, 255, size=(400, 600, 3), dtype=np.uint8)
    prepared.original_pixels = prepared.pixels.copy()
    tokens, spans = build_tokens(evidence)
    labels = match_labels(spans, profile["labels"])
    native, inverse, _ = _crop(prepared, tokens[0], labels)
    prepared.original_pixels = None
    processed, fallback_inverse, _ = _crop(prepared, tokens[0], labels)
    np.testing.assert_array_equal(native, processed)
    np.testing.assert_allclose(inverse, fallback_inverse, atol=1e-8)
