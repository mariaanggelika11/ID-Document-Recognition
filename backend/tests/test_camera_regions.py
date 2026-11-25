"""Authored camera/page geometry with observed OCR from a fictional sample.

The fixture stores no camera photograph, portrait, or real person's identity.
"""

import json
from pathlib import Path

import cv2
import numpy as np

from app.preprocessing.regions import find_document_regions, warp_document_region


def _token(key, text, x, y, width=180, height=20):
    return {"id": key, "text": text, "bbox": [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]}


def _embedded_card(canvas, left, top, width=830, *, suffix=""):
    observed = json.loads((Path(__file__).parent / "fixtures/maryland_observed_tokens.json").read_text())
    scale = width / observed["image"]["width"]
    height = round(observed["image"]["height"] * scale)
    # A rounded card boundary inside the larger phone/page outline.
    radius = 18
    color = (215, 210, 242)
    cv2.rectangle(canvas, (left + radius, top), (left + width - radius, top + height), color, -1)
    cv2.rectangle(canvas, (left, top + radius), (left + width, top + height - radius), color, -1)
    for x in (left + radius, left + width - radius):
        for y in (top + radius, top + height - radius):
            cv2.circle(canvas, (x, y), radius, color, -1)
    result = []
    for item in observed["evidence"]:
        box = np.asarray(item["bbox"]) * scale + [left, top]
        result.append({**item, "id": item["id"] + suffix, "bbox": box.tolist()})
        cv2.putText(canvas, item["text"], tuple(box[0].astype(int)), cv2.FONT_HERSHEY_SIMPLEX, 0.25, (40, 40, 40), 1)
    return result, (left, top, left + width, top + height)


def _camera_page():
    pixels = np.full((1000, 1400, 3), 65, dtype=np.uint8)
    cv2.rectangle(pixels, (300, 45), (1330, 975), (250, 250, 250), -1)
    evidence, bounds = _embedded_card(pixels, 420, 280)
    evidence.extend(
        [
            _token("byline", "by REPORTER | LOCAL NEWS", 405, 125, 390),
            _token("publication", "Wed, October 1, 2025 at 5:08 PM", 405, 160, 470),
            _token("caption", "MVA unveiled Maryland's new driver's license and ID card design", 390, 805, 870),
            _token("caption-2", "2025, featuring an optional symbol", 390, 835, 690),
        ]
    )
    return pixels, evidence, bounds


def test_card_in_thirty_percent_of_camera_frame_excludes_article():
    pixels, evidence, bounds = _camera_page()
    candidates = find_document_regions(pixels, evidence)
    assert len(candidates) == 1
    region = candidates[0]
    assert region.source == "contour"
    assert not region.ambiguous
    assert np.allclose(region.bbox, bounds, atol=20)
    assert 0.24 < cv2.contourArea(np.asarray(region.polygon, dtype=np.float32)) / (1400 * 1000) < 0.32
    assert not {"byline", "publication", "caption", "caption-2"} & set(region.evidence_ids)
    assert "text-0" in region.evidence_ids  # Issuer heading belongs to the card.
    assert warp_document_region(pixels, region).shape[:2] == (region.height, region.width)


def test_region_homographies_keep_the_input_frame_and_allow_composition():
    pixels, evidence, _ = _camera_page()
    region = find_document_regions(pixels, evidence)[0]
    source = np.asarray(evidence[0]["bbox"], dtype=np.float32).reshape(1, 4, 2)
    cropped = cv2.perspectiveTransform(source, region.original_to_region)
    restored = cv2.perspectiveTransform(cropped, region.region_to_original)
    assert np.allclose(source, restored, atol=0.001)
    initial_inverse = np.array([[1.4, 0.03, 100], [0.02, 1.6, 70], [0.00001, 0.00002, 1]])
    direct = cv2.perspectiveTransform(source, initial_inverse)
    composed = cv2.perspectiveTransform(cropped, initial_inverse @ region.region_to_original)
    assert np.allclose(direct, composed, atol=0.001)
    assert region.metadata()["score_is_calibrated"] is False


def test_ocr_cluster_fallback_does_not_claim_a_detected_boundary():
    pixels, evidence, _ = _camera_page()
    pixels[:] = 240
    candidates = find_document_regions(pixels, evidence)
    assert len(candidates) == 1
    region = candidates[0]
    assert region.source == "ocr_cluster"
    assert "ocr_extent_boundary_unconfirmed" in region.reasons
    assert not {"byline", "publication", "caption", "caption-2"} & set(region.evidence_ids)
    assert region.height < pixels.shape[0] * 0.65


def test_article_mentions_and_dates_are_not_a_document_region():
    pixels = np.full((900, 1300, 3), 240, dtype=np.uint8)
    evidence = [
        _token("headline", "Maryland introduces a new driver's license", 150, 150, 760, 36),
        _token("date", "10/01/2025", 160, 250),
        _token("date-2", "10/01/2033", 440, 350),
        _token("identifier", "MD-9988776655", 200, 430),
        _token("caption", "The new driver's license features an optional symbol", 150, 540, 820),
    ]
    assert find_document_regions(pixels, evidence) == []


def test_two_supported_cards_are_ambiguous_instead_of_silently_selected():
    pixels = np.full((900, 1800, 3), 240, dtype=np.uint8)
    first, _ = _embedded_card(pixels, 70, 190, 700, suffix="-a")
    second, _ = _embedded_card(pixels, 1030, 190, 700, suffix="-b")
    candidates = find_document_regions(pixels, first + second)
    assert len(candidates) == 2
    assert all(candidate.ambiguous for candidate in candidates)
    limited = find_document_regions(pixels, first + second, max_candidates=1)
    assert len(limited) == 1
    assert limited[0].ambiguous


def test_split_title_and_values_can_locate_a_card_without_faint_labels():
    pixels, evidence, _ = _camera_page()
    # Reproduce the first camera pass losing the small colored field labels.
    values = [
        token
        for token in evidence
        if token["text"] in {"MARYLAND", "MD-12345678901", "05/25/1990", "10/01/2033", "10/01/2025"}
    ]
    values += [_token("driver", "Driver's", 573, 355, 70, 17), _token("license", "License", 648, 355, 65, 17)]
    candidates = find_document_regions(pixels, values)
    assert candidates
    assert candidates[0].source == "contour"


def test_narrow_text_column_expands_into_available_frame_width_after_clamping():
    pixels = np.full((1216, 918, 3), 240, dtype=np.uint8)
    evidence = [
        _token("issuer", "CALIFORNIA", 110, 250, 180, 35),
        _token("title", "DRIVER LICENSE", 110, 296, 193, 27),
        _token("number", "DLN CA-00998877", 113, 345, 172, 27),
        _token("surname", "Last Name:EXAMPLE", 115, 385, 201, 21),
        _token("given", "First Name:ALEX", 114, 420, 162, 24),
        _token("birth", "DOB08/21/1987", 114, 456, 150, 24),
        _token("issue", "Date of Issue:11/04/2023", 114, 493, 227, 24),
        _token("expiry", "Expires:11/04/2031", 113, 530, 180, 27),
        _token("address", "Residence Address:45 SECOND EXAMPLE RD", 115, 567, 426, 24),
        _token("city", "EXAMPLE CITY WA 98101", 114, 603, 219, 24),
        _token("weight", "Weight 145", 319, 637, 109, 31),
        _token("class", "CLASS C", 112, 674, 93, 28),
        _token("caption", "A new driver's license design was shown today.", 35, 778, 448, 29),
    ]
    candidates = find_document_regions(pixels, evidence)
    assert len(candidates) == 1
    region = candidates[0]
    assert region.source == "ocr_cluster"
    assert region.bbox[0] == 0
    assert region.width / region.height >= 1.25
    assert region.bbox[2] > 541  # The wider street-address line stays in the crop.
    assert "address" in region.evidence_ids and "issuer" in region.evidence_ids
    assert "caption" not in region.evidence_ids
