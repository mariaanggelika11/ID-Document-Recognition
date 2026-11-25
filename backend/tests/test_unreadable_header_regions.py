"""Visual crop proposals recover geometry even when OCR missed every title.

All shapes and text here are authored and contain no identification photograph.
A visual proposal never establishes a license or authorizes field extraction.
"""

import cv2
import numpy as np
import pytest

from app.preprocessing.regions import (
    find_document_regions,
    find_visual_document_regions,
    warp_document_region,
)


def _authored_card(width=620, height=380):
    pixels = np.full((height, width, 3), (215, 224, 243), np.uint8)
    cv2.rectangle(pixels, (2, 2), (width - 3, height - 3), (100, 110, 130), 2)
    for index, text in enumerate(
        ("AUTHORED GEOMETRY", "NO VALID IDENTITY", "FIELD LABEL", "000000123", "TEXT EXAMPLE")
    ):
        cv2.putText(pixels, text, (35, 55 + 55 * index), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (45, 50, 65), 2)
    return pixels


def _best_near(candidates, expected):
    expected = np.asarray(expected)
    return min(candidates, key=lambda item: np.linalg.norm(np.asarray(item.bbox) - expected))


def _screen_scene():
    pixels = np.full((1200, 1800, 3), (90, 100, 115), np.uint8)
    # A large table/page edge and a portrait phone must not hide a smaller card.
    cv2.rectangle(pixels, (100, 100), (1710, 1110), (140, 150, 160), -1)
    cv2.rectangle(pixels, (490, 35), (1190, 1170), (20, 25, 30), -1)
    cv2.rectangle(pixels, (510, 65), (1170, 1135), (245, 245, 245), -1)
    cv2.putText(pixels, "NEWS ARTICLE", (540, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (50, 50, 50), 2)
    card = _authored_card(600, 360)
    pixels[400:760, 540:1140] = card
    cv2.putText(pixels, "Photo caption below the example", (530, 900), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (50, 50, 50), 2)
    return pixels, [540, 400, 1139, 759]


def test_small_screen_card_is_proposed_when_initial_ocr_cannot_supply_a_title():
    pixels, expected = _screen_scene()
    before = pixels.copy()
    assert find_document_regions(pixels, []) == []
    candidates = find_visual_document_regions(pixels, max_candidates=3)
    assert candidates
    card = _best_near(candidates, expected)
    assert np.allclose(card.bbox, expected, atol=18)
    assert card.width > card.height
    assert 0.08 < abs(cv2.contourArea(np.float32(card.polygon))) / (1200 * 1800) < 0.12
    assert card.source == "visual_contour"
    assert card.evidence_ids == ()
    assert "visual_boundary_unverified" in card.reasons
    assert not card.ambiguous
    assert np.array_equal(pixels, before)


def test_portrait_phone_boundary_is_not_a_landscape_card_proposal():
    pixels = np.full((1200, 1800, 3), 70, np.uint8)
    cv2.rectangle(pixels, (520, 50), (1150, 1160), (240, 240, 240), -1)
    assert find_visual_document_regions(pixels) == []


def test_perspective_proposal_retains_the_whole_visible_quad_and_round_trips_source_coordinates():
    pixels = np.full((1050, 1600, 3), 60, np.uint8)
    card = _authored_card()
    actual = np.float32([[270, 240], [1055, 175], [1100, 670], [190, 760]])
    source = np.float32([[0, 0], [619, 0], [619, 379], [0, 379]])
    transform = cv2.getPerspectiveTransform(source, actual)
    warped = cv2.warpPerspective(card, transform, (1600, 1050))
    mask = cv2.warpPerspective(np.full(card.shape[:2], 255, np.uint8), transform, (1600, 1050))
    pixels[mask > 0] = warped[mask > 0]
    candidates = find_visual_document_regions(pixels)
    assert candidates
    expected = [actual[:, 0].min(), actual[:, 1].min(), actual[:, 0].max(), actual[:, 1].max()]
    region = _best_near(candidates, expected)
    polygon = np.float32(region.polygon)
    assert all(cv2.pointPolygonTest(polygon, tuple(map(float, point)), False) >= 0 for point in actual)
    landmarks = np.float32([[[310, 270], [950, 255], [985, 620], [240, 705]]])
    crop = cv2.perspectiveTransform(landmarks, region.original_to_region)
    restored = cv2.perspectiveTransform(crop, region.region_to_original)
    assert np.allclose(restored, landmarks, atol=0.001)
    assert np.allclose(region.original_to_region @ region.region_to_original, np.eye(3), atol=1e-6)
    assert warp_document_region(pixels, region).shape[:2] == (region.height, region.width)


def test_rounded_corner_approximation_keeps_all_visible_boundary_points():
    pixels = np.full((900, 1400, 3), 65, np.uint8)
    polygon = np.int32(
        [[325, 220], [995, 220], [1030, 255], [1030, 600], [995, 635], [325, 635], [290, 600], [290, 255]]
    )
    cv2.fillConvexPoly(pixels, polygon, (235, 225, 215))
    cv2.putText(pixels, "EDGE TEXT STAYS VISIBLE", (310, 290), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 40, 40), 2)
    candidates = find_visual_document_regions(pixels)
    assert candidates
    region = _best_near(candidates, [290, 220, 1030, 635])
    assert all(
        cv2.pointPolygonTest(np.float32(region.polygon), tuple(map(float, point)), False) >= 0 for point in polygon
    )


def test_blank_rectangle_remains_an_unverified_proposal_without_identity_evidence():
    pixels = np.full((900, 1400, 3), 55, np.uint8)
    cv2.rectangle(pixels, (260, 210), (1060, 690), (230, 230, 230), -1)
    candidates = find_visual_document_regions(pixels)
    assert candidates
    for proposal in candidates:
        assert proposal.evidence_ids == ()
        assert proposal.metadata()["score_is_calibrated"] is False
        assert "visual_boundary_unverified" in proposal.reasons
        assert "low_visible_texture" in proposal.reasons


def test_similar_nested_borders_keep_the_outer_boundary_instead_of_trimming_edge_fields():
    pixels = np.full((900, 1400, 3), 60, np.uint8)
    cv2.rectangle(pixels, (290, 220), (1030, 650), (235, 225, 215), -1)
    cv2.rectangle(pixels, (310, 240), (1010, 630), (205, 210, 225), 3)
    cv2.putText(pixels, "VISIBLE EDGE VALUES", (320, 290), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (35, 40, 45), 2)
    candidates = find_visual_document_regions(pixels)
    assert candidates
    region = _best_near(candidates, [290, 220, 1030, 650])
    assert np.allclose(region.bbox, [290, 220, 1030, 650], atol=14)
    assert region.bbox[0] < 290 and region.bbox[1] < 220
    assert region.bbox[2] > 1030 and region.bbox[3] > 650


def test_separate_visual_rectangles_do_not_claim_multiple_identities():
    pixels = np.full((900, 1800, 3), 60, np.uint8)
    pixels[220:600, 100:720] = _authored_card()
    pixels[260:640, 1000:1620] = _authored_card()
    candidates = find_visual_document_regions(pixels, max_candidates=2)
    assert len(candidates) == 2
    assert all(item.source == "visual_contour" and not item.ambiguous and not item.evidence_ids for item in candidates)
    assert len(find_visual_document_regions(pixels, max_candidates=1)) == 1


@pytest.mark.parametrize("limit", [0, -1, None, float("nan")])
def test_invalid_or_empty_candidate_budget_is_safe(limit):
    assert find_visual_document_regions(np.full((300, 500, 3), 100, np.uint8), max_candidates=limit) == []


def test_empty_and_featureless_inputs_offer_no_visual_crop():
    assert find_visual_document_regions(None) == []
    assert find_visual_document_regions(np.empty((0, 200, 3), np.uint8)) == []
    assert find_visual_document_regions(np.full((500, 800, 3), 100, np.uint8)) == []
