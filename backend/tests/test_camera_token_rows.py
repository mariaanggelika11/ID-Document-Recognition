"""Mixed-size OCR text must not merge credential labels with the values below."""

import pytest
from app.extraction.spatial import extract_fields
from app.extraction.tokens import build_tokens
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, Jurisdiction


def token(text, left, top, right, bottom, key):
    return Evidence(
        id=key, text=text, confidence=0.97, bbox=[[left, top], [right, top], [right, bottom], [left, bottom]]
    )


@pytest.fixture
def camera_label_row():
    # Observed camera OCR geometry, with a tall decorative signature overlapping
    # a fragmented date label and its neighboring short field values.
    return [
        token("dure", 371, 638, 528, 710, "signature"),
        token("Restictrons", 579, 665, 716, 688, "restriction-label"),
        token("Classifications", 850, 658, 1020, 688, "class-label"),
        token("Endorsements", 1044, 660, 1218, 687, "endorsements-label"),
        token("qua", 289, 664, 397, 707, "signature-fragment"),
        token("Date", 1235, 663, 1298, 684, "date"),
        token("ot", 1296, 667, 1321, 682, "of"),
        token("issue", 1324, 663, 1388, 687, "issue"),
        token("T", 573, 688, 599, 719, "restriction-value"),
        token("B", 851, 690, 878, 721, "class-value"),
        token("10/01/2025", 1235, 687, 1421, 721, "issue-value"),
    ]


@pytest.mark.parametrize("scale,dx,dy", [(1, 0, 0), (0.5, 250, 80), (1.7, 10, 35)])
def test_tall_decorative_text_cannot_bridge_label_and_value_rows(camera_label_row, scale, dx, dy):
    for item in camera_label_row:
        item.bbox = [[x * scale + dx, y * scale + dy] for x, y in item.bbox]
    tokens, spans = build_tokens(camera_label_row)
    by_id = {item.id: item for item in tokens}
    assert by_id["date"].line_id == by_id["of"].line_id == by_id["issue"].line_id
    assert by_id["date"].line_id != by_id["issue-value"].line_id
    assert by_id["restriction-label"].line_id != by_id["restriction-value"].line_id
    assert any(span.text == "Date ot issue" for span in spans)
    assert not any({"date", "issue-value"}.issubset(span.evidence_ids) for span in spans)


def test_fragmented_issue_label_extracts_its_own_value(camera_label_row):
    profile = select_profile(Jurisdiction(), camera_label_row)
    fields = extract_fields(camera_label_row, profile, image_size=(1600, 1000))
    assert fields["issue_date"].value == "10/01/2025"
    assert {"date", "of", "issue", "issue-value"}.issubset(fields["issue_date"].evidence_ids)
    assert fields["license_class"].value == "B"
    assert fields["restrictions"].value == "T"
