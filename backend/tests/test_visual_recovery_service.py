"""Visual recovery integration uses authored source pixels and sequenced OCR.

These tests verify selection/geometry safeguards; real model accuracy is measured
separately by the image regression runner, never by this fixture engine.
"""

from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np
import pytest
from conftest import line

from app.core.errors import ServiceError
from app.preprocessing.images import PreparedImage
from app.preprocessing.regions import DocumentRegion
from app.services.document_reading import read_evidence
from app.services.recognition import RecognitionService
from app.services.robust_recognition import ReadingBudget
from app.services.visual_recovery import recover_visual_region


def _rectangle(width, height):
    return np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])


def _prepared(*, bad_initial_crop=False):
    height, width = 1600, 2400
    original = np.empty((height, width, 3), np.uint8)
    original[:, :, 0] = np.arange(width, dtype=np.uint16) % 251
    original[:, :, 1] = (np.arange(height, dtype=np.uint16) % 239)[:, None]
    original[:, :, 2] = 110
    if bad_initial_crop:
        pixels = original[0:500, 1700:2300].copy()
        inverse = np.float64([[1, 0, 1700], [0, 1, 0], [0, 0, 1]])
    else:
        pixels = cv2.resize(original, (1200, 800))
        inverse = np.diag([2.0, 2.0, 1.0])
    return PreparedImage(
        pixels=pixels,
        width=width,
        height=height,
        inverse_transform=inverse,
        original_pixels=original,
        quality={
            "warnings": [],
            "document_detected": True,
            "perspective_corrected": True,
            "preprocessing": {
                "original_dimensions": {"width": width, "height": height},
                "processed_dimensions": {"width": pixels.shape[1], "height": pixels.shape[0]},
                "original_frame": "EXIF-oriented upload",
                "processed_frame": "processed_document",
                "original_to_processed": np.linalg.inv(inverse).tolist(),
                "processed_to_original": inverse.tolist(),
                "document_boundary_original": None,
                "applied_operations": ["initial_preprocessing"],
            },
        },
    )


def _region(polygon=None):
    # Visual proposals use the source_frame's bounded 1800x1200 pixel frame.
    native = np.float32(polygon if polygon is not None else [[210, 320], [1300, 260], [1340, 990], [170, 1040]])
    polygon = native * 0.75
    width = round(max(np.linalg.norm(polygon[1] - polygon[0]), np.linalg.norm(polygon[2] - polygon[3])))
    height = round(max(np.linalg.norm(polygon[3] - polygon[0]), np.linalg.norm(polygon[2] - polygon[1])))
    forward = cv2.getPerspectiveTransform(polygon, _rectangle(width, height))
    return DocumentRegion(
        polygon=polygon.astype(float).tolist(),
        original_to_region=forward,
        region_to_original=np.linalg.inv(forward),
        width=width,
        height=height,
        score=0.8,
        source="visual_contour",
        reasons=("visual_boundary_unverified", "whole_contour_with_margin"),
        evidence_ids=(),
    )


def _mapped(evidence, matrix):
    result = deepcopy(evidence)
    for item in result:
        item.bbox = cv2.perspectiveTransform(np.float32(item.bbox).reshape(1, 4, 2), matrix)[0].astype(float).tolist()
    return result


def _crop_read(evidence):
    def response(pixels):
        height, width = pixels.shape[:2]
        return _mapped(evidence, cv2.getPerspectiveTransform(_rectangle(900, 600), _rectangle(width, height)))

    return response


class SequenceEngine:
    name = "authored-visual-recovery-fixture"
    model_version = "sequenced-ocr-v1"

    def __init__(self, *responses):
        self.responses = list(responses)
        self.images = []

    def recognize(self, pixels):
        assert self.responses, "Extra OCR exceeded the intended fixture sequence"
        self.images.append(pixels.copy())
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return deepcopy(response(pixels) if callable(response) else response)

    recognize_detailed = recognize


def _search(monkeypatch, regions):
    seen = []

    def find(pixels, *, max_candidates):
        seen.append(pixels.copy())
        return regions[:max_candidates]

    monkeypatch.setattr("app.services.visual_recovery.find_visual_document_regions", find)
    return seen


def _unknown(prepared):
    return read_evidence([line("NEWS ARTICLE", id="outside")], prepared.pixels, True)


def test_missing_header_recovery_reads_original_pixels_after_a_bad_initial_crop_and_returns_source_boxes(
    monkeypatch, settings, synthetic_evidence
):
    prepared, region = _prepared(bad_initial_crop=True), _region()
    original = prepared.original_pixels.copy()
    seen = _search(monkeypatch, [region])
    monkeypatch.setattr("app.services.recognition.prepare_image", lambda *_: prepared)
    monkeypatch.setattr("app.services.document_reading.find_document_regions", lambda *_args, **_kwargs: [])
    engine = SequenceEngine([line("NEWS ARTICLE", id="outside")], _crop_read(synthetic_evidence))
    configured = replace(settings, robust_retry_enabled=True, attribute_retry_enabled=False, max_reading_attempts=3)
    result = RecognitionService(configured, engine).recognize(
        b"injected decoded photo", "image/png", "visual-source", True
    )

    assert len(engine.images) == 2
    assert len(seen) == 1 and seen[0].shape[:2] == (1200, 1800)
    assert np.array_equal(seen[0], cv2.resize(original, (1800, 1200)))
    assert np.array_equal(prepared.original_pixels, original)
    assert result.fields["first_name"].value == "SAMPLE"
    assert result.fields["last_name"].value == "PERSON"
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert result.fields["expiration_date"].value == "2030-01-01"
    assert result.issuing_jurisdiction.code == "CA"
    assert result.image == {"width": 2400, "height": 1600}
    assert "outside" not in {item.id for item in result.evidence}
    recovery = result.processing["visual_region_recovery"]
    assert recovery["attempted"] == 1 and recovery["selected"] is True

    native_boundary = np.float32(region.polygon) / 0.75
    crop_height, crop_width = engine.images[1].shape[:2]
    forward = cv2.getPerspectiveTransform(native_boundary, _rectangle(crop_width, crop_height))
    assert np.array_equal(engine.images[1], cv2.warpPerspective(original, forward, (crop_width, crop_height)))
    inverse = np.linalg.inv(forward)
    crop_evidence = {item.id: item for item in _crop_read(synthetic_evidence)(engine.images[1])}
    for item in result.evidence:
        expected = cv2.perspectiveTransform(np.float32(crop_evidence[item.id].bbox).reshape(1, 4, 2), inverse)[0]
        assert np.allclose(item.bbox, expected, atol=0.003)
        assert item.coordinate_space == "original"
    by_id = {item.id: item for item in result.evidence}
    for field in result.fields.values():
        assert field.bounding_boxes == [by_id[key].bbox for key in field.evidence_ids]
    assert result.quality["document_detected"] is False
    assert "DOCUMENT_REGION_UNCONFIRMED" in {item.code for item in result.warnings}
    assert result.quality["preprocessing"]["applied_operations"][-1] == "visual_card_region_reread"


@pytest.mark.parametrize("partial_kind", ["generic_rectangle", "no_typed_date", "no_person_name"])
def test_visual_rectangle_is_not_adopted_without_new_structured_license_support(
    monkeypatch, synthetic_evidence, partial_kind
):
    prepared = _prepared()
    region = _region()
    _search(monkeypatch, [region])
    if partial_kind == "generic_rectangle":
        evidence = [line("RESTAURANT RECEIPT", id="receipt"), line("TOTAL 12345", id="total")]
    elif partial_kind == "no_typed_date":
        evidence = [item for item in synthetic_evidence if item.id in {"state", "title", "dl", "fn", "ln"}]
    else:
        evidence = [item for item in synthetic_evidence if item.id in {"state", "title", "dl", "dob", "exp"}]
    engine = SequenceEngine(_crop_read(evidence))
    budget = ReadingBudget(engine, 3)
    initial = _unknown(prepared)
    original_pixels, inverse = prepared.pixels.copy(), prepared.inverse_transform.copy()
    reading, details = recover_visual_region(budget, prepared, initial, include_diagnostics=True, reserve_calls=1)
    assert len(engine.images) == 1
    assert details["selected"] is False
    assert details["candidates"][0]["reason"] == "no_supported_license_reading"
    assert reading is initial and all(not field.value for field in reading.fields.values())
    assert np.array_equal(prepared.pixels, original_pixels)
    assert np.array_equal(prepared.inverse_transform, inverse)


@pytest.mark.parametrize(
    "field,label,expected",
    [
        ("issue_date", "ISS 01/01/2024", "01/01/2024"),
        ("license_class", "CLASS B", "B"),
        ("sex", "SEX M", "M"),
        ("height", "HEIGHT 5'10\"", "5'10\""),
        ("weight", "WEIGHT 180", "180"),
    ],
)
def test_visual_crop_cannot_remove_a_strong_previously_observed_field(
    monkeypatch, synthetic_evidence, field, label, expected
):
    prepared, region = _prepared(), _region()
    _search(monkeypatch, [region])
    initial_evidence = [
        line("California", x=150, y=180, id="issuer"),
        line("DRIVER LICENSE", x=150, y=215, id="title"),
        line("DL 00012345", x=150, y=260, id="number"),
        # This already-read detail lies below the proposed native boundary.
        line(label, x=150, y=650, id="existing-detail"),
    ]
    initial = read_evidence(initial_evidence, prepared.pixels, True)
    assert initial.fields[field].value == expected
    crop_evidence = [item for item in synthetic_evidence if item.id != "iss"]
    budget = ReadingBudget(SequenceEngine(_crop_read(crop_evidence)), 3)
    reading, details = recover_visual_region(budget, prepared, initial, include_diagnostics=True, reserve_calls=1)
    assert details["selected"] is False
    assert details["candidates"][0]["reason"] == "crop_would_exclude_supported_fields"
    assert field in details["candidates"][0]["excluded_fields"]
    assert reading.fields[field].value == expected
    assert reading.fields["date_of_birth"].value is None


@pytest.mark.parametrize("second_is_license", [False, True])
def test_only_two_disjoint_ocr_verified_cards_clear_identity_not_two_visual_rectangles(
    monkeypatch, settings, synthetic_evidence, second_is_license
):
    prepared = _prepared()
    regions = [
        _region([[100, 300], [1150, 300], [1150, 950], [100, 950]]),
        _region([[1250, 300], [2300, 300], [2300, 950], [1250, 950]]),
    ]
    _search(monkeypatch, regions)
    monkeypatch.setattr("app.services.recognition.prepare_image", lambda *_: prepared)
    monkeypatch.setattr("app.services.document_reading.find_document_regions", lambda *_args, **_kwargs: [])
    second = synthetic_evidence if second_is_license else [line("A BLANK RECTANGULAR OBJECT", id="object")]

    class NoIdentityAfterAmbiguity(SequenceEngine):
        def recognize_alternative(self, _pixels):
            if second_is_license:
                raise AssertionError("No second model may repopulate an ambiguous identity")
            return None

    engine = NoIdentityAfterAmbiguity(
        [line("NEWS ARTICLE", id="outside")], _crop_read(synthetic_evidence), _crop_read(second)
    )
    configured = replace(settings, robust_retry_enabled=True, attribute_retry_enabled=False, max_reading_attempts=4)
    result = RecognitionService(configured, engine).recognize(b"injected source", "image/png", "two-rectangles", True)
    details = result.processing["visual_region_recovery"]
    assert details["attempted"] == 2
    assert details["ambiguous"] is second_is_license
    if second_is_license:
        assert details["selected"] is False
        assert all(not event["accepted"] for event in details["candidates"])
        assert all(field.value is None and field.bounding_boxes == [] for field in result.fields.values())
        assert result.issuing_jurisdiction.code is None
        assert "MULTIPLE_DOCUMENT_REGIONS" in {item.code for item in result.warnings}
        assert result.processing["model_consensus"] == []
        assert result.processing["robust_reading"]["attempted"] == 0
        assert result.requires_review is True
    else:
        assert details["selected"] is True
        assert result.fields["license_number"].value == "00012345"
        assert result.fields["first_name"].value == "SAMPLE"
        assert "MULTIPLE_DOCUMENT_REGIONS" not in {item.code for item in result.warnings}


def test_visual_recovery_leaves_the_reserved_alternate_reading_budget_available(monkeypatch, synthetic_evidence):
    prepared = _prepared()
    _search(monkeypatch, [_region(), _region([[1250, 300], [2300, 300], [2300, 950], [1250, 950]])])

    class ReservedEngine(SequenceEngine):
        def recognize_alternative(self, _pixels):
            return []

    engine = ReservedEngine([line("NEWS ARTICLE", id="outside")], _crop_read(synthetic_evidence))
    budget = ReadingBudget(engine, 3)
    initial = read_evidence(budget.recognize(prepared.pixels), prepared.pixels, True)
    _reading, details = recover_visual_region(budget, prepared, initial, include_diagnostics=True, reserve_calls=1)
    assert details["attempted"] == 1 and details["selected"] is True
    assert budget.calls == 2 and budget.remaining == 1
    assert budget.recognize_alternative(prepared.pixels) == []
    assert budget.calls == 3 and budget.remaining == 0


def test_failed_visual_reading_preserves_initial_evidence_and_geometry(monkeypatch):
    prepared = _prepared()
    _search(monkeypatch, [_region()])
    engine = SequenceEngine(ServiceError("OCR_INFERENCE_FAILED", "Injected visual reread failure"))
    budget = ReadingBudget(engine, 3)
    initial = _unknown(prepared)
    inverse, original_pixels = prepared.inverse_transform.copy(), prepared.pixels.copy()
    reading, details = recover_visual_region(budget, prepared, initial, include_diagnostics=True, reserve_calls=1)
    assert reading is initial
    assert details["selected"] is False and details["attempted"] == 1
    assert details["candidates"][0]["reason"] == "recognition_failed"
    assert np.array_equal(prepared.inverse_transform, inverse)
    assert np.array_equal(prepared.pixels, original_pixels)
