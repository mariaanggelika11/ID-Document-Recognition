"""Pixel/crop contract tests using authored shapes, never real identities."""

import base64

import cv2
import numpy as np
import pytest
from app.core.errors import ServiceError
from app.preprocessing.images import PreparedImage
from app.schemas.models import OCRResult
from app.security.signatures import ResultSigner
from app.services import image_extraction
from app.services.recognition import RecognitionService
from app.validation.rules import apply_corrections
from conftest import FixtureEngine, line


def preparation():
    pixels = np.full((600, 1000, 3), 245, np.uint8)
    return PreparedImage(pixels, 1000, 600, np.eye(3), {"document_detected": True}, pixels.copy())


def decode(image):
    data = base64.b64decode(image.data_url.split(",", 1)[1])
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def test_blank_image_has_document_only_without_invented_portraits_or_signature():
    result = image_extraction.extract_images(preparation(), [], document_type="US_DRIVER_LICENSE")
    assert [item.kind for item in result] == ["document"]
    assert decode(result[0]).shape[:2] == (result[0].height, result[0].width)
    assert max(result[0].width, result[0].height) == 900


def test_native_pixels_and_original_coordinates_survive_scaled_translated_crop():
    prepared = preparation()
    prepared.original_pixels = np.full((1300, 2200, 3), (30, 140, 220), np.uint8)
    prepared.pixels[:] = 0  # Low-resolution processing pixels must not be exported.
    prepared.width, prepared.height = 2200, 1300
    prepared.inverse_transform = np.array([[2, 0, 100], [0, 2, 50], [0, 0, 1]], dtype=float)
    image = image_extraction._crop(prepared, [10, 20, 110, 170], "portrait", "test")
    assert image.bbox == [[120.0, 90.0], [318.0, 90.0], [318.0, 388.0], [120.0, 388.0]]
    assert image.coordinate_space == "original"
    np.testing.assert_allclose(decode(image)[image.height // 2, image.width // 2], [30, 140, 220], atol=3)
    assert abs(image.width / image.height - 199 / 299) < 0.01


def test_detected_portraits_are_sorted_and_signature_requires_visible_connected_ink(monkeypatch):
    prepared = preparation()
    # Detector output contract; rectangles contain authored colors, no faces.
    monkeypatch.setattr(image_extraction, "_detect_faces", lambda pixels: [[120, 200, 300, 380], [800, 100, 870, 170]])
    prepared.pixels[140:420, 80:335] = (190, 130, 90)
    prepared.pixels[70:190, 785:885] = (90, 170, 200)
    curve = np.int32([[95, 470], [150, 435], [180, 480], [220, 440], [270, 475], [315, 450]])
    cv2.polylines(prepared.pixels, [curve], False, (20, 20, 20), 3)
    prepared.original_pixels = prepared.pixels.copy()
    result = image_extraction.extract_images(prepared, [], document_type="US_DRIVER_LICENSE")
    assert [item.kind for item in result] == ["document", "ghost_portrait", "portrait", "signature"]
    assert all(item.requires_review for item in result[1:])
    signature = result[-1]
    assert signature.method == "portrait_adjacent_ink"
    assert (decode(signature) < 80).any()
    assert all(0 <= x < 1000 and 0 <= y < 600 for item in result for x, y in item.bbox)


def test_printed_signature_label_alone_is_not_exported_as_a_signature(monkeypatch):
    prepared = preparation()
    monkeypatch.setattr(image_extraction, "_detect_faces", lambda pixels: [])
    cv2.putText(prepared.pixels, "SIGNATURE", (50, 450), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
    evidence = [line("SIGNATURE", x=48, y=432, width=95)]
    result = image_extraction.extract_images(prepared, evidence, document_type="US_DRIVER_LICENSE")
    assert [item.kind for item in result] == ["document"]


@pytest.mark.parametrize("document_type,ambiguous", [("UNKNOWN", False), ("US_DRIVER_LICENSE", True)])
def test_unknown_or_multiple_documents_do_not_attribute_portraits(monkeypatch, document_type, ambiguous):
    def should_not_run(pixels):
        raise AssertionError("Face attribution must be skipped")

    monkeypatch.setattr(image_extraction, "_detect_faces", should_not_run)
    result = image_extraction.extract_images(preparation(), [], document_type=document_type, ambiguous=ambiguous)
    assert [item.kind for item in result] == ["document"]


def test_two_similar_faces_do_not_invent_a_ghost_portrait(monkeypatch):
    monkeypatch.setattr(image_extraction, "_detect_faces", lambda pixels: [[80, 180, 250, 350], [650, 180, 820, 350]])
    assert image_extraction._portraits(preparation().pixels, []) == []


def test_optional_detector_failure_preserves_text_result(settings, synthetic_evidence, image_bytes, monkeypatch):
    def unavailable(pixels):
        raise cv2.error("detector unavailable")

    monkeypatch.setattr(image_extraction, "_detect_faces", unavailable)
    result = RecognitionService(settings, FixtureEngine(synthetic_evidence)).recognize(
        image_bytes, "image/png", "crop-test"
    )
    assert result.fields["first_name"].value == "SAMPLE"
    assert [item.kind for item in result.extracted_images] == ["document"]


def test_crops_roundtrip_signed_review_and_tampering_is_rejected():
    signer = ResultSigner("image-crop-test-key")
    result = signer.sign(
        OCRResult(
            request_id="crop-contract",
            image={"width": 1000, "height": 600},
            extracted_images=image_extraction.extract_images(preparation(), [], document_type="UNKNOWN"),
        )
    )
    roundtrip = OCRResult.model_validate_json(result.model_dump_json())
    signer.verify(roundtrip)
    reviewed = apply_corrections(roundtrip, {"first_name": "SYNTHETIC"})
    assert reviewed.extracted_images == result.extracted_images
    result.extracted_images[0].data_url += "altered"
    with pytest.raises(ServiceError) as error:
        signer.verify(result)
    assert error.value.code == "RESULT_PROVENANCE_INVALID"
