import io

import cv2
import numpy as np
from app.preprocessing.images import map_bbox_to_original, prepare_image
from app.services.recognition import RecognitionService
from conftest import FixtureEngine
from PIL import Image


def test_perspective_mapping_and_original_are_preserved(settings):
    source = np.full((1200, 2000, 3), 45, dtype=np.uint8)
    corners = np.array([[300, 200], [1700, 120], [1800, 980], [200, 1050]], dtype=np.int32)
    cv2.fillConvexPoly(source, corners, (235, 235, 235))
    cv2.polylines(source, [corners], True, (10, 10, 10), 5)
    buffer = io.BytesIO()
    Image.fromarray(source).save(buffer, "PNG")
    prepared = prepare_image(buffer.getvalue(), "image/png", settings)
    assert prepared.original_pixels.shape == source.shape
    assert prepared.original_pixels is not prepared.pixels
    assert prepared.quality["perspective_corrected"] is True
    metadata = prepared.quality["preprocessing"]
    assert metadata["original_dimensions"] == {"width": 2000, "height": 1200}
    forward = np.asarray(metadata["original_to_processed"])
    inverse = np.asarray(metadata["processed_to_original"])
    assert np.allclose(forward @ inverse, np.eye(3), atol=1e-6)
    height, width = prepared.pixels.shape[:2]
    mapped = map_bbox_to_original([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], prepared)
    assert np.allclose(mapped, metadata["document_boundary_original"], atol=2)
    assert metadata["processed_dimensions"] == {"width": width, "height": height}


def _two_separate_rectangles():
    source = np.full((1100, 3300, 3), 45, dtype=np.uint8)
    cv2.rectangle(source, (25, 50), (1625, 1050), (235, 235, 235), -1)
    cv2.rectangle(source, (1675, 50), (3275, 1050), (235, 235, 235), -1)
    buffer = io.BytesIO()
    Image.fromarray(source).save(buffer, "PNG")
    return buffer.getvalue()


def test_initial_crop_keeps_both_possible_cards_visible(settings):
    prepared = prepare_image(_two_separate_rectangles(), "image/png", settings)
    metadata = prepared.quality["preprocessing"]
    assert metadata["initial_crop_deferred"] is True
    assert len(metadata["candidate_card_regions_original"]) == 2
    assert prepared.pixels.shape[:2] == (600, 1800)
    assert prepared.quality["perspective_corrected"] is False
    assert metadata["document_boundary_original"] is None
    assert np.allclose(prepared.inverse_transform, np.diag([3300 / 1800] * 2 + [1]))
    assert "MULTIPLE_DOCUMENT_REGIONS" not in {item["code"] for item in prepared.quality["warnings"]}


def test_two_rectangles_alone_do_not_establish_two_identities(settings, synthetic_evidence):
    # OCR establishes one credential in the left area; the other rectangle is
    # just an object. Geometry may defer a crop but cannot invent another ID.
    result = RecognitionService(settings, FixtureEngine(synthetic_evidence)).recognize(
        _two_separate_rectangles(), "image/png", "card-next-to-blank-object"
    )
    assert result.quality["preprocessing"]["initial_crop_deferred"] is True
    assert result.document_type == "US_DRIVER_LICENSE"
    assert result.fields["license_number"].value == "00012345"
    assert "MULTIPLE_DOCUMENT_REGIONS" not in {item.code for item in result.warnings}
