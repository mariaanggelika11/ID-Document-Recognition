"""Camera crop integration uses authored pixels and sequenced OCR, without Paddle."""

from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np
import pytest
from app.core.errors import ServiceError
from app.preprocessing.images import PreparedImage
from app.preprocessing.regions import DocumentRegion
from app.services.recognition import RecognitionService
from conftest import line


def _rectangle(width, height):
    return np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])


def _region(polygon=None, *, source="contour", ambiguous=False):
    polygon = np.float32(polygon if polygon is not None else [[220, 110], [690, 130], [680, 425], [210, 410]])
    width = round(max(np.linalg.norm(polygon[1] - polygon[0]), np.linalg.norm(polygon[2] - polygon[3])))
    height = round(max(np.linalg.norm(polygon[3] - polygon[0]), np.linalg.norm(polygon[2] - polygon[1])))
    transform = cv2.getPerspectiveTransform(polygon, _rectangle(width, height))
    return DocumentRegion(
        polygon=polygon.astype(float).tolist(),
        original_to_region=transform,
        region_to_original=np.linalg.inv(transform),
        width=width,
        height=height,
        score=0.9,
        source=source,
        reasons=("license_title_inside_region", "credential_field_cluster"),
        evidence_ids=("title", "dl", "dob", "exp"),
        ambiguous=ambiguous,
    )


def _prepared():
    height, width = 1000, 1600
    y, x = np.indices((height, width))
    original = np.dstack((x % 251, y % 239, (x // 7 + y // 5) % 241)).astype(np.uint8)
    cv2.putText(original, "AUTHORED CAMERA GEOMETRY", (450, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    forward = np.array([[0.5, 0.01, -10], [0.005, 0.49, -6], [0.00001, -0.000005, 1]], dtype=np.float64)
    inverse = np.linalg.inv(forward)
    processed = cv2.warpPerspective(original, forward, (800, 500))
    return PreparedImage(
        pixels=processed,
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
                "processed_dimensions": {"width": 800, "height": 500},
                "original_frame": "EXIF-oriented upload",
                "processed_frame": "processed_document",
                "original_to_processed": forward.tolist(),
                "processed_to_original": inverse.tolist(),
                "document_boundary_original": None,
                "applied_operations": ["downscale", "perspective"],
            },
        },
    )


def _transformed(evidence, transform):
    result = []
    for item in evidence:
        copy = item.model_copy(deep=True)
        copy.bbox = (
            cv2.perspectiveTransform(np.float32(item.bbox).reshape(1, 4, 2), transform)[0].astype(float).tolist()
        )
        result.append(copy)
    return result


def _in_region(evidence, region):
    transform = cv2.getPerspectiveTransform(_rectangle(900, 600), np.float32(region.polygon))
    return _transformed(evidence, transform)


def _crop_read(evidence):
    def response(pixels):
        height, width = pixels.shape[:2]
        transform = cv2.getPerspectiveTransform(_rectangle(900, 600), _rectangle(width, height))
        return _transformed(evidence, transform)

    return response


class SequenceEngine:
    name = "authored-camera-fixture"
    model_version = "sequenced-evidence-v1"

    def __init__(self, *responses):
        self.responses = list(responses)
        self.images = []

    def recognize(self, pixels):
        assert self.responses, "Recognition unexpectedly exceeded the bounded sequence"
        self.images.append(pixels.copy())
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        evidence = response(pixels) if callable(response) else response
        return [item.model_copy(deep=True) for item in evidence]


def _recognize(monkeypatch, settings, prepared, regions, engine, *, diagnostics=True):
    monkeypatch.setattr("app.services.recognition.prepare_image", lambda *_: prepared)
    searches = []

    def find(pixels, evidence, *, max_candidates):
        searches.append({"dimensions": pixels.shape[:2], "evidence_count": len(evidence), "limit": max_candidates})
        return regions[:max_candidates]

    monkeypatch.setattr("app.services.document_reading.find_document_regions", find)
    service = RecognitionService(replace(settings, attribute_retry_enabled=False), engine)
    result = service.recognize(b"decoded by injected preparation", "image/png", "camera-integration", diagnostics)
    assert searches == [
        {"dimensions": (500, 800), "evidence_count": result.processing["initial_ocr_line_count"], "limit": 2}
    ]
    return result


@pytest.mark.parametrize("source", ["contour", "ocr_cluster"])
def test_adopted_crop_uses_native_pixels_and_maps_evidence_back_to_camera(
    monkeypatch, settings, synthetic_evidence, source
):
    prepared, region = _prepared(), _region(source=source)
    initial_inverse = prepared.inverse_transform.copy()
    initial_metadata = deepcopy(prepared.quality["preprocessing"])
    initial = _in_region([item for item in synthetic_evidence if item.id not in {"dob", "exp"}], region)
    initial.append(line("EXAMPLE NEWS | published 2026", x=10, y=10, id="article"))
    engine = SequenceEngine(initial, _crop_read(synthetic_evidence))
    result = _recognize(monkeypatch, settings, prepared, [region], engine)

    assert len(engine.images) == 2
    assert result.processing["document_region_reread"]["selected"] is True
    assert result.processing["document_region_reread"]["attempted"] == 1
    assert result.processing["attribute_retry_count"] == 0
    assert result.fields["license_number"].value == "00012345"
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert result.fields["expiration_date"].value == "2030-01-01"
    assert result.issuing_jurisdiction.code == "CA"
    assert result.image == {"width": 1600, "height": 1000}
    assert "article" not in {item.id for item in result.evidence}

    native_polygon = cv2.perspectiveTransform(np.float32(region.polygon).reshape(1, 4, 2), initial_inverse)[0]
    crop_height, crop_width = engine.images[1].shape[:2]
    native_to_crop = cv2.getPerspectiveTransform(native_polygon, _rectangle(crop_width, crop_height))
    expected_pixels = cv2.warpPerspective(prepared.original_pixels, native_to_crop, (crop_width, crop_height))
    assert np.array_equal(engine.images[1], expected_pixels)
    # Reading a second interpolation of the first pass loses source detail.
    resampled_first_pass = cv2.warpPerspective(
        engine.images[0], native_to_crop @ initial_inverse, (crop_width, crop_height)
    )
    assert not np.array_equal(engine.images[1], resampled_first_pass)

    crop_to_native = np.linalg.inv(native_to_crop)
    crop_tokens = {item.id: item for item in _crop_read(synthetic_evidence)(engine.images[1])}
    for token in result.evidence:
        expected_box = cv2.perspectiveTransform(
            np.float32(crop_tokens[token.id].bbox).reshape(1, 4, 2), crop_to_native
        )[0]
        assert np.allclose(token.bbox, expected_box, atol=0.001)
        assert token.coordinate_space == "original"
        assert np.allclose(token.processed_bbox, crop_tokens[token.id].bbox)
        assert np.allclose(token.normalized_bbox, np.asarray(token.processed_bbox) / [crop_width, crop_height])
    by_id = {item.id: item for item in result.evidence}
    for field in result.fields.values():
        assert field.bounding_boxes == [by_id[key].bbox for key in field.evidence_ids]

    metadata = result.quality["preprocessing"]
    assert metadata["initial_pass"] == initial_metadata
    assert np.allclose(metadata["document_boundary_original"], native_polygon)
    assert np.allclose(metadata["processed_to_original"], crop_to_native)
    assert metadata["processed_dimensions"] == {"width": crop_width, "height": crop_height}
    assert metadata["applied_operations"][-1] == "credential_region_reread"
    assert result.diagnostics["preprocessing"] == metadata
    assert result.quality["document_detected"] is (source == "contour")
    warnings = {item.code for item in result.warnings}
    assert ("DOCUMENT_REGION_UNCONFIRMED" in warnings) is (source == "ocr_cluster")


def test_two_rereads_cannot_trade_away_critical_fields_for_more_optional_values(
    monkeypatch, settings, synthetic_evidence
):
    prepared, region = _prepared(), _region()
    initial_inverse = prepared.inverse_transform.copy()
    critical_ids = {"state", "title", "dl", "fn", "ln", "dob", "exp"}
    initial = _in_region([item for item in synthetic_evidence if item.id in critical_ids], region)
    next(item for item in initial if item.id == "fn").confidence = 0.7  # A weak name justifies rereading.
    lower_critical_a = [item for item in synthetic_evidence if item.id != "dob"]
    lower_critical_b = [item for item in synthetic_evidence if item.id != "ln"]
    engine = SequenceEngine(initial, _crop_read(lower_critical_a), _crop_read(lower_critical_b))
    result = _recognize(monkeypatch, settings, prepared, [region, region], engine)

    assert len(engine.images) == 3
    reread = result.processing["document_region_reread"]
    assert reread["attempted"] == 2 and reread["selected"] is False
    assert all(not candidate["accepted"] for candidate in reread["candidates"])
    assert all(candidate["critical_fields"] == 4 for candidate in reread["candidates"])
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert result.fields["last_name"].value == "PERSON"
    assert result.fields["issue_date"].value is None
    assert {item.id for item in result.evidence} == critical_ids
    assert np.array_equal(prepared.inverse_transform, initial_inverse)
    assert prepared.pixels.shape[:2] == (500, 800)


def test_crop_inference_failure_preserves_the_initial_reading(monkeypatch, settings, synthetic_evidence):
    prepared, region = _prepared(), _region()
    initial_inverse = prepared.inverse_transform.copy()
    initial = _in_region(synthetic_evidence, region)
    next(item for item in initial if item.id == "fn").confidence = 0.7  # A weak name justifies rereading.
    engine = SequenceEngine(initial, ServiceError("OCR_INFERENCE_FAILED", "Injected crop failure"))
    result = _recognize(monkeypatch, settings, prepared, [region], engine)

    assert len(engine.images) == 2
    reread = result.processing["document_region_reread"]
    assert reread["selected"] is False
    assert reread["candidates"][0]["reason"] == "recognition_failed"
    assert result.fields["license_number"].value == "00012345"
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert {item.id for item in result.evidence} == {item.id for item in synthetic_evidence}
    assert np.array_equal(prepared.inverse_transform, initial_inverse)
    assert "DOCUMENT_REREAD_FAILED" in {item.code for item in result.warnings}


def test_full_card_with_all_critical_values_skips_redundant_inference(monkeypatch, settings, synthetic_evidence):
    prepared = _prepared()
    region = _region(_rectangle(800, 500))
    engine = SequenceEngine(_in_region(synthetic_evidence, region))
    result = _recognize(monkeypatch, settings, prepared, [region], engine)
    assert len(engine.images) == 1
    assert result.processing["document_region_reread"]["attempted"] == 0
    assert result.fields["date_of_birth"].value == "1995-06-15"


def test_ambiguous_cards_clear_identity_fields_and_do_not_pick_a_crop(monkeypatch, settings, synthetic_evidence):
    prepared, region = _prepared(), _region(ambiguous=True)
    initial = _in_region(synthetic_evidence, region)
    initial.extend(
        [
            line("DL 99887766", x=30, y=420, id="second-dl"),
            line("FN ANOTHER", x=30, y=450, id="second-name"),
        ]
    )
    engine = SequenceEngine(initial)
    result = _recognize(monkeypatch, settings, prepared, [region, replace(region)], engine)

    assert len(engine.images) == 1
    assert result.processing["document_region_reread"]["ambiguous"] is True
    assert result.processing["document_region_reread"]["selected"] is False
    assert result.processing["attribute_retry_count"] == 0
    assert all(field.value is None and not field.bounding_boxes for field in result.fields.values())
    assert result.issuing_jurisdiction.code is None
    assert result.requires_review and result.status == "needs_review"
    assert "MULTIPLE_DOCUMENT_REGIONS" in {item.code for item in result.warnings}
    assert result.diagnostics["selected"] == {}
    assert result.diagnostics["candidates"] == []
