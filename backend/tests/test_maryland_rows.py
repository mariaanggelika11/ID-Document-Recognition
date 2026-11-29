"""Maryland row fallback uses complete observed text and explicit anchors."""

import pytest
from app.extraction.labels import match_labels
from app.extraction.maryland_rows import METHOD, maryland_row_candidates
from app.extraction.spatial import _candidate, _label_candidates
from app.extraction.tokens import build_tokens
from app.profiles.loader import load_profiles
from app.schemas.models import Evidence


def item(text, left, top, width, height=12, *, id):
    return Evidence(
        id=id,
        text=text,
        confidence=0.98,
        bbox=[[left, top], [left + width, top], [left + width, top + height], [left, top + height]],
    )


def fallback(evidence, *, issuer="MD", kind="US_DRIVER_LICENSE", existing=None):
    tokens, spans = build_tokens(evidence)
    profile = next(profile for profile in load_profiles() if profile["id"] == "generic-front-v1")
    labels = match_labels(spans, profile["labels"])
    candidates = _label_candidates(spans, labels) if existing is None else existing
    recovered = maryland_row_candidates(
        tokens, labels, candidates, _candidate, jurisdiction_code=issuer, document_type=kind
    )
    return recovered, candidates


def name_rows():
    result = [item("Given names", 100, 100, 90, height=8, id="given-label")]
    for index, word in enumerate(("ANA", "MARÍA", "ELENA", "LUZ", "ISABEL", "JO")):
        result.append(item(word, 100 + index * 72, 122, 60, id=f"given-{index}"))
    result.append(item("Address", 100, 155, 85, height=8, id="address-label"))
    return result


def test_complete_name_row_extends_only_observed_same_label_prefixes():
    recovered, existing = fallback(name_rows())
    candidate = next(value for value in recovered if value.field == "given_names")
    assert candidate.value == "ANA MARÍA ELENA LUZ ISABEL JO"
    assert candidate.method == METHOD
    assert candidate.label_ids == ["given-label"]
    assert candidate.evidence_ids == [f"given-{index}" for index in range(6)]
    assert any(value.value == "ANA" and value.valid for value in existing)
    assert all(value.valid for value in existing if value.field == "given_names")


@pytest.mark.parametrize("issuer,kind", [("VA", "US_DRIVER_LICENSE"), (None, "US_DRIVER_LICENSE"), ("MD", "UNKNOWN")])
def test_independent_issuer_and_type_are_both_required(issuer, kind):
    recovered, _ = fallback(name_rows(), issuer=issuer, kind=kind)
    assert recovered == []


def test_unlabelled_person_or_ghost_date_is_not_assigned():
    evidence = [
        item("JANE DIANE", 100, 122, 140, id="person"),
        item("07/07/1985", 430, 90, 90, id="ghost"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert recovered == []


def test_missing_date_does_not_take_other_column_or_ghost_portrait_date():
    evidence = [
        item("Date of birth", 100, 100, 90, height=8, id="dob-label"),
        item("Sex", 220, 100, 35, height=8, id="sex-label"),
        item("F", 220, 122, 12, id="sex-value"),
        item("07/07/1985", 430, 122, 90, id="ghost"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert not any(value.field == "date_of_birth" for value in recovered)


def test_blank_sex_column_does_not_take_height():
    evidence = [
        item("Sex", 100, 100, 35, height=8, id="sex-label"),
        item("Height", 175, 100, 45, height=8, id="height-label"),
        item("5'-08\"", 175, 122, 60, id="height-value"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert not any(value.field == "sex" for value in recovered)


def test_a_non_target_hair_label_still_bounds_the_sex_column():
    evidence = [
        item("Sex", 100, 100, 20, height=8, id="sex-label"),
        item("Hair", 125, 100, 30, height=8, id="hair-label"),
        item("X", 125, 122, 12, id="hair-value"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert not any(value.field == "sex" for value in recovered)


def test_nearest_invalid_row_is_not_skipped_for_a_later_name():
    evidence = [
        item("Given names", 100, 100, 90, height=8, id="given-label"),
        item("123 EXAMPLE STREET", 100, 122, 180, id="street"),
        item("UNRELATED PERSON", 100, 144, 180, id="person"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert not any(value.field == "given_names" for value in recovered)


def test_intervening_label_stops_missing_family_name():
    evidence = [
        item("Family name", 100, 100, 90, height=8, id="family-label"),
        item("Given names", 100, 120, 90, height=8, id="given-label"),
        item("UNRELATED PERSON", 100, 142, 180, id="person"),
    ]
    recovered, _ = fallback(evidence, existing=[])
    assert not any(value.field == "last_name" for value in recovered)


def test_independent_existing_given_value_is_preserved():
    evidence = name_rows() + [item("GIVEN NAMES: OTHER PERSON", 100, 220, 270, id="other-given")]
    recovered, existing = fallback(evidence)
    assert any(value.value == "OTHER PERSON" and value.valid for value in existing)
    assert not any(value.field == "given_names" for value in recovered)


def test_complete_locality_row_preserves_observed_state_and_zeroes():
    evidence = [
        item("Address", 100, 100, 85, height=8, id="address-label"),
        item("123 EXAMPLE ROAD", 100, 122, 180, id="street"),
    ]
    for index, word in enumerate(("FORT", "GEORGE", "G", "MEADE", "VA", "00123-0004")):
        evidence.append(item(word, 100 + index * 55, 146, 50, id=f"locality-{index}"))
    recovered, existing = fallback(evidence)
    found = {value.field: value for value in recovered}
    assert found["city"].value == "FORT GEORGE G MEADE"
    assert found["state"].value == "VA"
    assert found["zip_code"].value == "00123-0004"
    assert found["state"].method == METHOD
    assert found["city"].evidence_ids == [f"locality-{index}" for index in range(6)]
    assert all(value.valid for value in existing if value.field == "street_address")


def test_an_unrelated_unlabelled_street_cannot_enable_address_row_recovery():
    evidence = [
        item("Address", 100, 100, 85, height=8, id="address-label"),
        item("123 EXAMPLE ROAD", 400, 122, 180, id="street"),
        item("FORT GEORGE G MEADE VA 00123-0004", 400, 146, 300, id="locality"),
    ]
    recovered, _ = fallback(evidence)
    assert not any(value.field in {"city", "state", "zip_code"} for value in recovered)
