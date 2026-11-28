"""Recover the printed reference 15 SEX, without inferring sex from appearance."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line


def extract(text, value="M", *, title="DRIVER LICENSE", identity="DL T00001234"):
    evidence = [
        line(title, y=10, id="title"),
        line(identity, y=60, id="identifier"),
        line(text, x=418, y=503, width=67, id="sex-label"),
        line(value, x=445, y=528, width=31, id="sex-value"),
        line("EYES", x=522, y=508, width=60, id="eye-label"),
        line("BLU", x=524, y=540, width=60, id="eye-value"),
    ]
    return extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))


@pytest.mark.parametrize("text", ["15Sex", "15SEX", "15 SEX", "15. Sex", "15) SEX"])
@pytest.mark.parametrize("value", ["M", "F", "X"])
def test_exact_standard_reference_anchors_a_separate_typed_value(text, value):
    result = extract(text, value)
    assert result["sex"].value == result["sex"].raw_value == value
    assert set(result["sex"].evidence_ids) == {"sex-label", "sex-value"}
    assert result["eye_color"].value == "BLU"
    assert result["sex"].confidence is None


@pytest.mark.parametrize("text", ["15SexM", "15SEXF", "15SEX X"])
def test_inline_designation_after_exact_numbered_label_is_preserved(text):
    evidence = [line("DRIVER LICENSE", y=10), line("DL T00001234", y=60), line(text, y=100, id="sex")]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))
    assert fields["sex"].value == text[-1]
    assert fields["sex"].evidence_ids == ["sex"]


@pytest.mark.parametrize("text", ["14Sex", "115Sex", "215Sex", "15SEXTON", "15SEX-WEST", "15 EX", "15"])
def test_other_refs_ordinary_name_words_and_truncated_labels_do_not_assign_sex(text):
    assert extract(text)["sex"].value is None


@pytest.mark.parametrize(
    "title,identity",
    [
        ("UNRESOLVED DOCUMENT", "DL T00001234"),
        ("DRIVER LICENSE", "UNREADABLE"),
        ("IDENTIFICATION CARD", "DL T00001234"),
    ],
)
def test_new_numbered_label_does_not_establish_its_own_document_scope(title, identity):
    assert extract("15Sex", title=title, identity=identity)["sex"].value is None


def test_numbered_label_does_not_turn_invalid_character_into_designation():
    assert extract("15Sex", "N")["sex"].value is None


def test_missing_sex_value_is_not_filled_from_nearby_eye_code():
    assert extract("15Sex", "")["sex"].value is None
