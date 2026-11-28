"""An overlapping OCR label box still separates two stacked field values."""

import pytest
from app.extraction.labels import match_labels
from app.extraction.spatial import _blocked, extract_fields
from app.extraction.tokens import build_tokens
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, Jurisdiction


def box(text, identifier, left, top, right, bottom, confidence=0.98):
    return Evidence(
        id=identifier,
        text=text,
        bbox=[[left, top], [right, top], [right, bottom], [left, bottom]],
        confidence=confidence,
    )


@pytest.mark.parametrize("scale,dx,dy", [(1.0, 0, 0), (0.5, 10, 20), (1.5, 30, 10)])
def test_high_confidence_value_cannot_cross_intervening_restrictions_label(scale, dx, dy):
    evidence = [
        box("DRIVER LICENSE", "title", 80, 10, 450, 40),
        box("DL T00001234", "identifier", 80, 60, 400, 90),
        box("9a.End", "end-label", 598, 505, 667, 531, 0.853),
        box("S", "end-value", 624, 528, 650, 555, 0.833),
        box("Restrictions", "rest-label", 619, 560, 732, 586, 0.989),
        box("NONE", "rest-value", 627, 582, 713, 610, 0.999),
    ]
    for item in evidence:
        item.bbox = [[x * scale + dx, y * scale + dy] for x, y in item.bbox]
    result = extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))
    assert result["endorsements"].value == "S"
    assert set(result["endorsements"].evidence_ids) == {"end-label", "end-value"}
    assert result["restrictions"].value == "NONE"


def test_neighboring_column_label_does_not_block_correct_endorsement():
    evidence = [
        box("ENDORSEMENTS", "label", 80, 100, 220, 125),
        box("RESTRICTIONS", "other", 350, 140, 550, 165),
        box("S", "value", 90, 150, 115, 180),
    ]
    result = extract_fields(evidence, select_profile(Jurisdiction(), evidence))
    assert result["endorsements"].value == "S"


def test_same_row_label_does_not_become_a_vertical_barrier():
    evidence = [
        box("ENDORSEMENTS", "label", 80, 100, 220, 125),
        box("Restrictions", "other", 100, 104, 230, 130),
        box("S", "value", 90, 151, 115, 178),
    ]
    profile = select_profile(Jurisdiction(), evidence)
    _, spans = build_tokens(evidence)
    labels = match_labels(spans, profile["labels"])
    anchor = next(item for item in labels if item.field == "endorsements")
    value = next(item for item in spans if item.evidence_ids == ["value"])
    assert not _blocked(anchor, value, labels, "below")
