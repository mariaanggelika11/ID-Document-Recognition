"""A repeated label/value table can bridge a gap without crossing another field."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line

ROWS = [
    ("License number", "A00002139", "license_number", 265),
    ("Surname", "DE LIMA-COSTA", "last_name", 130),
    ("Given names", "NOÉMIE ALIX", "given_names", 215),
    ("Birth date", "03/24/1991", "date_of_birth", 170),
    ("Expires", "07/16/2038", "expiration_date", 135),
]


def evidence(*, issuer="NEW MEXICO", title="DRIVER LICENSE", scale=1):
    items = [line(issuer, x=60, y=15, width=350, id="issuer"), line(title, x=60, y=55, width=320, id="title")]
    for index, (label, value, _, width) in enumerate(ROWS):
        y = 160 + index * 105
        items += [
            line(label, x=80, y=y, width=width, id=f"label-{index}"),
            line(value, x=610, y=y + 2, width=max(200, len(value) * 15), id=f"value-{index}"),
        ]
    for item in items:
        item.bbox = [[x * scale, y * scale] for x, y in item.bbox]
    return items


def fields(items):
    profile = select_profile(Jurisdiction(), items)
    return extract_fields(items, profile, image_size=(1600, 1200))


@pytest.mark.parametrize("scale", [0.6, 1, 1.8])
@pytest.mark.parametrize("issuer", ["NEW MEXICO", "MARYLAND", "DISTRICT OF COLUMBIA"])
def test_repeated_unambiguous_rows_recover_only_the_observed_typed_values(issuer, scale):
    items = evidence(issuer=issuer, scale=scale)
    found = fields(items)
    for index, (_, value, key, _) in enumerate(ROWS):
        assert found[key].value == found[key].raw_value == value
        assert found[key].evidence_ids == [f"value-{index}", f"label-{index}"]
        assert found[key].confidence is None
        assert found[key].association_confidence == 0.82
    assert found["first_name"].value is None and found["middle_name"].value is None


@pytest.mark.parametrize(
    "cause",
    [
        "no_title",
        "no_issuer",
        "ambiguous_issuer",
        "passport",
        "weak_label",
        "second_row_label",
        "second_value_group",
        "label_in_value_column",
        "diagonal",
        "numeric_name",
        "single_row",
        "columns_disagree",
    ],
)
def test_wide_association_requires_independent_scope_unique_row_and_column_proof(cause):
    items = evidence()
    surname = next(item for item in items if item.id == "value-1")
    if cause == "no_title":
        items[1].text = "DOCUMENT"
    elif cause == "no_issuer":
        items[0].text = "UNRESOLVED"
    elif cause == "ambiguous_issuer":
        items.append(line("MARYLAND", x=500, y=15, width=350, id="other-issuer"))
    elif cause == "passport":
        items[1].text = "UNITED STATES PASSPORT"
    elif cause == "weak_label":
        next(item for item in items if item.id == "label-1").text = "NAME"
    elif cause == "second_row_label":
        items.append(line("First name", x=390, y=265, width=140, id="other-label"))
    elif cause == "second_value_group":
        items.append(line("OTHER PERSON", x=1200, y=267, width=250, id="other-value"))
    elif cause == "label_in_value_column":
        items.append(line("First name", x=610, y=232, width=200, id="above-label"))
    elif cause == "diagonal":
        surname.bbox = [[x, y + 35] for x, y in surname.bbox]
    elif cause == "numeric_name":
        surname.text = "123 EXAMPLE ROAD"
    elif cause == "single_row":
        items = [item for item in items if item.id in {"issuer", "title", "label-1", "value-1"}]
    elif cause == "columns_disagree":
        for item in items:
            if item.id.startswith("value-") and item.id != "value-1":
                item.bbox = [[x + 200, y] for x, y in item.bbox]
    found = fields(items)
    assert found["last_name"].value is None


def test_existing_near_label_association_retains_precedence():
    items = evidence()
    items.append(line("LN EXISTING", x=50, y=760, width=250, id="existing"))
    found = fields(items)
    assert found["last_name"].value == "EXISTING"
    assert "value-1" not in found["last_name"].evidence_ids
