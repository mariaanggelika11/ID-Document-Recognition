"""Negative fixtures preventing unsupported normalization and field association."""

import pytest
from app.classification.jurisdictions import classify_jurisdiction
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import FieldResult, Jurisdiction, OCRResult
from app.validation.dates import normalize_date
from app.validation.rules import apply_corrections, validate_result
from conftest import line


def extract(evidence):
    return extract_fields(evidence, select_profile(Jurisdiction(), evidence))


@pytest.mark.parametrize("raw", ["01/02/1995", "02.01.1995", "12-11-2000", "1/2/1995"])
def test_generic_date_order_is_not_guessed(raw):
    assert normalize_date(raw) is None


@pytest.mark.parametrize(
    "raw, expected", [("1995-01-02", "1995-01-02"), ("06/15/1995", "1995-06-15"), ("01/01/2030", "2030-01-01")]
)
def test_unambiguous_dates_remain_supported(raw, expected):
    assert normalize_date(raw) == expected


def test_ambiguous_date_preserves_ocr_evidence_on_repeated_review():
    result = OCRResult(request_id="regression", image={"width": 900, "height": 600})
    result.fields["date_of_birth"] = FieldResult(
        value="01/02/1995", raw_value="01/02/1995", status="extracted", evidence_ids=["dob"]
    )
    first = validate_result(result)
    second = validate_result(first)
    assert second.fields["date_of_birth"].value is None
    assert second.fields["date_of_birth"].raw_value == "01/02/1995"
    assert second.fields["date_of_birth"].status == "invalid"
    assert second.fields["date_of_birth"].evidence_ids == ["dob"]
    assert any(warning.code == "INVALID_DATE" for warning in second.warnings)
    assert second.requires_review


def test_invalid_optional_date_keeps_review_gate_after_repeat_validation():
    result = OCRResult(
        request_id="regression",
        image={"width": 900, "height": 600},
        document_type="US_DRIVER_LICENSE",
        issuing_jurisdiction=Jurisdiction(code="CA"),
        layout={"verified": True},
    )
    for key, value in {
        "license_number": "00012345",
        "first_name": "SAMPLE",
        "last_name": "PERSON",
        "date_of_birth": "1995-06-15",
        "expiration_date": "2090-01-01",
        "issue_date": "02/30/2020",
    }.items():
        result.fields[key] = FieldResult(value=value, raw_value=value, status="extracted")
    result = validate_result(validate_result(result))
    assert result.fields["issue_date"].value is None
    assert result.fields["issue_date"].status == "invalid"
    assert any(warning.code == "INVALID_DATE" and warning.field == "issue_date" for warning in result.warnings)
    assert result.requires_review and result.status == "needs_review"


def test_identifier_suffix_is_not_removed_as_assumed_field_number():
    fields = extract([line("DL AB 1 EXP 01/01/2030", width=600)])
    assert fields["license_number"].value == "AB 1"
    assert fields["license_number"].raw_value == "AB 1"


def test_duplicate_conflicting_labels_are_not_silently_accepted():
    evidence = [
        line("DL 00012345", y=100, id="first", confidence=0.99),
        line("DL 00012346", y=150, id="second", confidence=0.98),
        line("DL 00012345", y=200, id="third", confidence=1),
    ]
    trace = {}
    fields = extract_fields(evidence, select_profile(Jurisdiction(), evidence), trace=trace)
    assert fields["license_number"].status == "needs_review"
    assert set(fields["license_number"].evidence_ids) == {"first", "third"}
    assert any(
        item["raw_value"] == "00012346" and not item["selected"] and "second" in item["evidence_ids"]
        for item in trace["candidates"]
    )


def test_duplicate_matching_labels_do_not_create_conflict():
    fields = extract([line("DL 00012345", y=100, id="first"), line("DL 00012345", y=150, id="second")])
    assert fields["license_number"].value == "00012345"
    assert fields["license_number"].status == "extracted"


def test_blank_left_column_does_not_steal_right_column_date():
    fields = extract(
        [
            line("DOB", x=20, y=100, width=50, id="dob"),
            line("EXP", x=180, y=100, width=50, id="exp"),
            line("01/01/2030", x=250, y=100, width=150, id="expiry"),
        ]
    )
    assert fields["date_of_birth"].value is None
    assert fields["expiration_date"].value == "01/01/2030"
    assert set(fields["expiration_date"].evidence_ids) == {"exp", "expiry"}


def test_blank_upper_label_does_not_steal_lower_label_value():
    fields = extract(
        [
            line("DOB", x=20, y=100, width=50, id="dob"),
            line("EXP", x=20, y=126, width=50, id="exp"),
            line("01/01/2030", x=20, y=154, width=150, id="expiry"),
        ]
    )
    assert fields["date_of_birth"].value is None
    assert fields["expiration_date"].value == "01/01/2030"


def test_multiple_empty_labels_in_single_box_have_no_invented_alignment():
    fields = extract(
        [line("DOB EXP", x=20, y=100, width=150, id="labels"), line("01/01/2030", x=190, y=100, width=150, id="value")]
    )
    assert fields["date_of_birth"].value is None
    assert fields["expiration_date"].value is None


def test_full_name_is_not_invented_or_stale_after_component_correction():
    fields = extract([line("FN SAMPLE", y=100), line("LN PERSON", y=150)])
    assert fields["full_name"].value is None
    result = OCRResult(request_id="regression", image={"width": 900, "height": 600}, fields=fields)
    corrected = apply_corrections(result, {"first_name": "CHANGED"})
    assert corrected.fields["full_name"].value is None
    assert corrected.fields["first_name"].original_value == "SAMPLE"


@pytest.mark.parametrize("text", ["123 California", "EXAMPLE CITY CALIFORNIA 90210", "123 WASHINGTON DC 20001"])
def test_address_at_top_of_crop_does_not_establish_issuer(text):
    assert classify_jurisdiction([line(text, y=20), line("DRIVER LICENSE", y=80)], 600).code is None


def test_low_confidence_state_header_remains_unresolved_with_alternative():
    state = classify_jurisdiction([line("California", y=20, confidence=0.1), line("DRIVER LICENSE", y=80)], 600)
    assert state.code is None
    assert state.alternatives[0]["code"] == "CA"


def test_dc_and_west_virginia_headers_do_not_match_shorter_state_names():
    assert classify_jurisdiction([line("Washington, D.C.", y=20), line("DRIVER LICENSE", y=80)], 600).code == "DC"
    assert classify_jurisdiction([line("West Virginia", y=20), line("DRIVER LICENSE", y=80)], 600).code == "WV"


def test_faint_neighbor_label_is_not_inline_license_class():
    from app.extraction.spatial import extract_fields
    from app.profiles.loader import select_profile
    from app.schemas.models import Jurisdiction
    from conftest import line

    evidence = [
        line("Classifications", x=470, y=577, width=100),
        line("ndorsements", x=598, y=584, width=83),
        line("Date of issue", x=690, y=578, width=91),
        line("B", x=476, y=604, width=19),
        line("10/01/2025", x=693, y=605, width=106),
    ]
    fields = extract_fields(evidence, select_profile(Jurisdiction(), evidence))
    assert fields["license_class"].value == "B"
    assert fields["endorsements"].value is None
    assert fields["issue_date"].value == "10/01/2025"
