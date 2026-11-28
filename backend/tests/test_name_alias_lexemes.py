"""Complete name lexemes do not become attribute labels or truncated values."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line


def extract(evidence):
    return extract_fields(evidence, select_profile(Jurisdiction(), evidence))


@pytest.mark.parametrize(
    "value",
    [
        "HEIGHT-SMITH",
        "CLASS-MOREAU",
        "DU-HAIR",
        "O'HAIR",
        "D’HAIR",
        "ÉHEIGHT",
        "E\u0301HEIGHT",
        "HEIGHT\u0301",
        "HAIR\u0301",
    ],
)
@pytest.mark.parametrize("position", ["inline", "below", "right"])
def test_complete_compound_or_unicode_family_name_is_not_a_property_label(value, position):
    if position == "inline":
        evidence = [line("SURNAME: " + value, x=80, y=250, width=700, id="family")]
    else:
        evidence = [line("SURNAME", x=80, y=250, width=160, id="family-label")]
        evidence.append(
            line(
                value,
                x=80 if position == "below" else 260,
                y=286 if position == "below" else 250,
                width=350,
                id="family",
            )
        )
    result = extract(evidence)
    assert result["last_name"].value == value
    assert "family" in result["last_name"].evidence_ids
    assert all(result[key].value is None for key in ("height", "hair_color", "license_class"))


@pytest.mark.parametrize("label,key", [("FIRST NAME", "first_name"), ("GIVEN NAMES", "given_names")])
def test_given_name_compound_is_not_mapped_to_license_class(label, key):
    result = extract([line(label + ": CLASS-JEAN", width=750)])
    assert result[key].value == "CLASS-JEAN"
    assert result["license_class"].value is None


@pytest.mark.parametrize("scale,dx,dy", [(0.6, 37, 105), (1.0, 0, 0), (1.5, 110, 40)])
def test_family_and_given_names_do_not_swap_after_geometry_change(scale, dx, dy):
    evidence = [
        line("Given names: RENÉE MAY", x=700, y=210, width=600, id="given"),
        line("Family name: O'HAIR", x=70, y=330, width=600, id="family"),
    ]
    for token in evidence:
        token.bbox = [[x * scale + dx, y * scale + dy] for x, y in token.bbox]
    result = extract(evidence)
    assert result["given_names"].value == "RENÉE MAY"
    assert result["last_name"].value == "O'HAIR"


def test_numeric_touching_and_hyphen_name_label_delimiters_keep_their_semantics():
    result = extract(
        [
            line("FN-ELENA", y=100, id="fn"),
            line("DOB-04/13/1988", y=200, id="dob"),
            line("HEIGHT-5'07\"", y=300, id="height"),
            line("CLASS: C", y=400, id="class"),
            line("SEX-F", y=500, id="sex"),
        ]
    )
    assert result["first_name"].value == "ELENA"
    assert result["date_of_birth"].value == "04/13/1988"
    assert result["height"].value == "5'07\""
    assert result["license_class"].value == "C"
    assert result["sex"].value == "F"


def test_typed_sex_dash_in_a_merged_row_does_not_disappear_before_the_next_label():
    result = extract([line("SEX-F DOB:04/13/1988", width=800)])
    assert result["sex"].value == "F"
    assert result["date_of_birth"].value == "04/13/1988"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("DL-AB123456", "AB123456"),
        ("LICENSE NUMBER-C0001234", "C0001234"),
        ("DL-AB 1", "AB 1"),
        ("DL-AB123456 DOB:04/13/1988", "AB123456"),
    ],
)
def test_numeric_bearing_identifier_after_dash_remains_a_typed_identifier(text, expected):
    assert extract([line(text, width=1000)])["license_number"].value == expected


def test_alphabetic_compound_does_not_become_an_identifier_without_observed_digits():
    result = extract([line("SURNAME: DL-MOREAU", width=800)])
    assert result["last_name"].value == "DL-MOREAU"
    assert result["license_number"].value is None


def test_unsupported_compact_alpha_compound_does_not_invent_a_property_value():
    result = extract([line("CLASS-MOREAU", id="compound")])
    assert result["license_class"].value is None
    assert result["last_name"].value is None  # An unlabeled name is still not assigned.


@pytest.mark.parametrize(
    "field,label,value", [("last_name", "Surname", "CLASS-MOREAU"), ("given_names", "Given names", "MIRA JO")]
)
def test_small_right_hand_name_label_uses_bounded_value_typography(field, label, value):
    anchor = line(label, x=80, y=100, width=140, id="label")
    anchor.bbox = [[80, 100], [220, 100], [220, 125], [80, 125]]
    name = line(value, x=380, y=100, width=350, id="value")
    name.bbox = [[380, 100], [730, 100], [730, 132], [380, 132]]
    result = extract([anchor, name])
    assert result[field].value == value


@pytest.mark.parametrize("barrier", [False, True])
def test_larger_name_typography_does_not_reach_distant_text_or_cross_field_label(barrier):
    anchor = line("Surname", x=80, y=100, width=140, id="family-label")
    anchor.bbox = [[80, 100], [220, 100], [220, 125], [80, 125]]
    name = line("CLASS-MOREAU", x=380 if barrier else 500, y=100, width=350, id="text")
    left = 380 if barrier else 500
    name.bbox = [[left, 100], [left + 350, 100], [left + 350, 132], [left, 132]]
    evidence = [anchor, name]
    if barrier:
        evidence.append(line("ADDRESS", x=250, y=100, width=100, id="address-label"))
    assert extract(evidence)["last_name"].value is None
