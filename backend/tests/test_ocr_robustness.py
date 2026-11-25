"""Image retry invariants: native pixels, source coordinates and bounded work."""

from copy import deepcopy

import cv2
import numpy as np
import pytest
from conftest import line

from app.ocr.robustness import (
    enhancement_attempt,
    needs_robust_reading,
    orientation_attempts,
    rotate_image,
)
from app.schemas.models import FieldResult


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_native_rotation_and_composed_source_boxes_are_consistent(degrees):
    # Each pixel identifies its original (x,y), making coordinate mistakes visible.
    y, x = np.indices((73, 121))
    source = np.dstack((x, y, x + y)).astype(np.uint8)
    original = source.copy()
    attempt = rotate_image(source, degrees)
    assert np.array_equal(source, original)
    assert not np.shares_memory(source, attempt.pixels)
    assert np.allclose(attempt.forward_transform @ attempt.inverse_transform, np.eye(3))
    assert attempt.pixels.shape[:2] == ((73, 121) if degrees == 180 else (121, 73))

    input_points = np.float32([[0, 0], [120, 0], [120, 72], [0, 72], [27, 49]])
    attempted = cv2.perspectiveTransform(input_points.reshape(1, -1, 2), attempt.forward_transform)[0]
    for (old_x, old_y), (new_x, new_y) in zip(input_points.astype(int), attempted.astype(int)):
        assert np.array_equal(source[old_y, old_x], attempt.pixels[new_y, new_x])
    assert np.allclose(
        cv2.perspectiveTransform(attempted.reshape(1, -1, 2), attempt.inverse_transform)[0], input_points
    )

    # Existing perspective/downscale provenance composes outside the rotation.
    processed_to_original = np.array([[1.9, 0.1, 40], [0.02, 2.1, 60], [0.00001, 0.00002, 1]])
    combined = processed_to_original @ attempt.inverse_transform
    direct = cv2.perspectiveTransform(input_points.reshape(1, -1, 2), processed_to_original)[0]
    mapped = cv2.perspectiveTransform(attempted.reshape(1, -1, 2), combined)[0]
    assert np.allclose(mapped, direct, atol=0.001)


def test_orientation_attempt_budget_and_geometry_order_do_not_depend_on_recognized_names():
    image = np.full((200, 320, 3), 200, np.uint8)
    horizontal = [line("arbitrary", y=20 + y * 30, width=150) for y in range(4)]
    evidence_before = deepcopy(horizontal)
    attempts = list(orientation_attempts(image, horizontal, max_candidates=20))
    assert [item.rotation_degrees_clockwise for item in attempts] == [180, 90, 270]
    assert [item.model_dump() for item in horizontal] == [item.model_dump() for item in evidence_before]
    assert [item.rotation_degrees_clockwise for item in orientation_attempts(image, [], max_candidates=2)] == [90, 270]
    assert list(orientation_attempts(image, horizontal, max_candidates=0)) == []


def test_sideways_text_prefers_quarter_turns_even_when_engine_scores_are_high():
    evidence = [line("arbitrary", x=20 + index * 30, width=14, confidence=0.999) for index in range(4)]
    for item in evidence:
        item.bbox[2][1] += 120
        item.bbox[3][1] += 120
    attempts = list(orientation_attempts(np.zeros((220, 320, 3), np.uint8), evidence))
    assert [item.rotation_degrees_clockwise for item in attempts] == [90, 270, 180]


def _complete_fields():
    return {
        key: FieldResult(value=value, status="extracted", ocr_confidence=0.98)
        for key, value in {
            "license_number": "SYN-009876",
            "given_names": "MARIA LUZ",
            "last_name": "DE LA CRUZ",
            "date_of_birth": "04/23/1989",
            "expiration_date": "09/21/2034",
        }.items()
    }


def test_complete_supported_document_skips_extra_work_but_missing_and_uncertain_names_retry():
    fields = _complete_fields()
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is False
    assert needs_robust_reading("UNKNOWN", fields) is True
    fields["last_name"].ocr_confidence = 0.4
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is True
    fields["last_name"].ocr_confidence = 0.99
    fields["given_names"].value = None
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is True
    # A full name does not authorize inventing separate given/family components.
    fields["full_name"] = FieldResult(value="MARIA LUZ DE LA CRUZ", status="extracted")
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is False
    assert fields["given_names"].value is None
    fields["full_name"].ocr_confidence = 0.4
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is True
    fields["full_name"].ocr_confidence = 0.98
    fields["first_name"] = FieldResult(value="MARIA", status="extracted")
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is False
    fields["date_of_birth"].status = "invalid"
    assert needs_robust_reading("US_DRIVER_LICENSE", fields) is True


def test_dark_image_enhancement_retains_pixels_and_source_geometry_without_amplifying_blank_frames():
    source = np.full((180, 280, 3), 62, np.uint8)
    cv2.putText(source, "VISIBLE TEXT", (15, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (7, 7, 7), 2)
    before = source.copy()
    attempt = enhancement_attempt(source)
    assert attempt is not None
    assert np.array_equal(source, before)
    assert attempt.pixels.shape == source.shape
    assert np.mean(attempt.pixels) > np.mean(source)
    assert np.array_equal(attempt.inverse_transform, np.eye(3))
    assert "measured_low_brightness" in attempt.reasons
    assert enhancement_attempt(np.full_like(source, 60)) is None
    normal = np.full((180, 280, 3), 235, np.uint8)
    cv2.rectangle(normal, (20, 20), (260, 140), (30, 30, 30), 6)
    assert enhancement_attempt(normal) is None
    # Full-upload measurements must not brighten an already-normal selected crop.
    unrelated_metrics = {"metrics": {"height": 999, "width": 999, "brightness_mean": 40, "contrast_stddev": 10}}
    assert enhancement_attempt(normal, unrelated_metrics) is None


@pytest.mark.parametrize("degrees", [0, 45, -90, 360])
def test_unsupported_orientation_attempts_are_rejected(degrees):
    with pytest.raises(ValueError):
        rotate_image(np.ones((10, 20), np.uint8), degrees)
