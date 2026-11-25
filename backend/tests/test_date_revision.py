"""Calendar/context/provenance regressions for the extraction revision."""

import pytest
from conftest import line

from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import FieldResult, Jurisdiction, OCRResult
from app.validation.dates import normalize_date, normalize_date_details
from app.validation.rules import apply_corrections, normalize_height, validate_result


@pytest.mark.parametrize(
    "raw, order, expected",
    [
        ("05/25/1990", "MDY", "1990-05-25"),
        ("10/01/2033", "MDY", "2033-10-01"),
        ("10/01/2025", "MDY", "2025-10-01"),
        ("10/01/2033", "DMY", "2033-01-10"),
        ("2033-10-01", None, "2033-10-01"),
        ("10 / 01 / 2033", "MDY", "2033-10-01"),
        ("10∕01∕2033", "MDY", "2033-10-01"),
        ("10|01|2033", "MDY", "2033-10-01"),
        ("10\\01\\2033", "MDY", "2033-10-01"),
        ("02/29/2024", "MDY", "2024-02-29"),
        ("02/29/2023", "MDY", None),
        ("04/31/2033", "MDY", None),
        ("00/01/2033", "MDY", None),
        ("13/01/2033", "MDY", None),
        ("10/01/33", "MDY", None),
        ("1O/01/2033", "MDY", None),
        ("10 01 2033", "MDY", None),
        ("EXP 10/01/2033", "MDY", None),
    ],
)
def test_date_normalizer_uses_explicit_order_and_real_calendar(raw, order, expected):
    assert normalize_date(raw, order) == expected


def test_ambiguous_numeric_date_requires_context_but_iso_does_not():
    unknown = normalize_date_details("10/01/2033")
    assert unknown.value is None and unknown.status == "ambiguous"
    explicit = normalize_date_details("10/01/2033", "MDY")
    assert explicit.date_order == "MDY" and explicit.input_format == "MM/DD/YYYY"
    assert explicit.value == "2033-10-01"


def test_us_document_context_normalizes_printed_dates_and_retains_raw_evidence():
    result = OCRResult(
        request_id="synthetic-date-context",
        document_type="US_DRIVER_LICENSE",
        image={"width": 1174, "height": 660},
        issuing_jurisdiction=Jurisdiction(code="MD", name="Maryland"),
    )
    printed = {
        "date_of_birth": "05/25/1990",
        "issue_date": "10/01/2025",
        "expiration_date": "10/01/2033",
    }
    for key, raw in printed.items():
        result.fields[key] = FieldResult(
            value=raw, raw_value=raw, status="extracted", evidence_ids=[key + "-label", key + "-value"]
        )
    result = validate_result(result)
    assert {key: result.fields[key].value for key in printed} == {
        "date_of_birth": "1990-05-25",
        "issue_date": "2025-10-01",
        "expiration_date": "2033-10-01",
    }
    for key, raw in printed.items():
        field = result.fields[key]
        assert field.raw_value == raw and field.normalization["input_value"] == raw
        assert field.normalization["date_order"] == "MDY"
        assert field.normalization["context_source"] == "document_type:US_DRIVER_LICENSE"
        assert field.status == "extracted" and field.evidence_ids == [key + "-label", key + "-value"]
    assert not any(w.code == "INVALID_DATE" for w in result.warnings)
    assert {check["field"] for check in result.validation["checks"] if check["code"] == "VALID_DATE_FORMAT"} == set(
        printed
    )
    again = validate_result(result.model_copy(deep=True))
    assert again.fields["expiration_date"].normalization == result.fields["expiration_date"].normalization
    assert again.fields["expiration_date"].raw_value == "10/01/2033"


def test_unknown_document_does_not_inherit_us_date_order_from_state_name():
    result = OCRResult(
        request_id="unknown", image={"width": 900, "height": 600}, issuing_jurisdiction=Jurisdiction(code="MD")
    )
    result.fields["expiration_date"] = FieldResult(value="10/01/2033", raw_value="10/01/2033", status="extracted")
    result = validate_result(result)
    assert result.fields["expiration_date"].value is None
    assert result.fields["expiration_date"].normalization["status"] == "ambiguous"
    assert result.fields["expiration_date"].normalization["context_source"] is None


def test_only_verified_profile_can_override_scope_date_order():
    result = OCRResult(
        request_id="profile",
        document_type="US_DRIVER_LICENSE",
        image={"width": 900, "height": 600},
        layout={"id": "synthetic-dmy-profile", "date_order": "DMY", "verified": False},
    )
    result.fields["expiration_date"] = FieldResult(value="10/01/2033", raw_value="10/01/2033", status="extracted")
    assert validate_result(result.model_copy(deep=True)).fields["expiration_date"].value == "2033-10-01"
    result.layout["verified"] = True
    result = validate_result(result)
    assert result.fields["expiration_date"].value == "2033-01-10"
    assert result.fields["expiration_date"].normalization["context_source"] == "verified_profile:synthetic-dmy-profile"


def test_given_names_satisfy_name_requirement_without_arbitrary_split():
    result = OCRResult(
        request_id="given-names",
        document_type="US_DRIVER_LICENSE",
        image={"width": 900, "height": 600},
        issuing_jurisdiction=Jurisdiction(code="MD"),
        layout={"verified": True},
    )
    for key, value in {
        "license_number": "MD-12345678901",
        "given_names": "JOHN DOE",
        "last_name": "SAMPLE",
        "date_of_birth": "1990-05-25",
        "expiration_date": "2033-10-01",
    }.items():
        result.fields[key] = FieldResult(value=value, raw_value=value, status="extracted")
    result = validate_result(result)
    assert result.fields["given_names"].value == "JOHN DOE"
    assert result.fields["first_name"].value is None and result.fields["middle_name"].value is None
    assert result.fields["full_name"].value is None
    assert "given_names" in result.validation["critical_fields"]
    assert "first_name" not in result.validation["critical_fields"]
    assert not any(w.code == "MISSING_FIRST_NAME" for w in result.warnings)
    assert result.requires_review is False


def test_date_corrections_preserve_ocr_raw_and_invalid_user_attempt_across_review():
    result = OCRResult(request_id="correction", document_type="US_DRIVER_LICENSE", image={"width": 900, "height": 600})
    result.fields["expiration_date"] = FieldResult(
        value="10/01/2033", raw_value="10/01/2033", status="extracted", evidence_ids=["expiry"]
    )
    result = validate_result(result)
    invalid = apply_corrections(result, {"expiration_date": "02/30/2033"})
    invalid = validate_result(invalid)
    field = invalid.fields["expiration_date"]
    assert field.value is None and field.status == "invalid"
    assert field.raw_value == "10/01/2033" and field.original_value == "2033-10-01"
    assert field.normalization["input_value"] == "02/30/2033"
    assert field.evidence_ids == ["expiry"] and field.source == "user"
    cleared = apply_corrections(invalid, {"expiration_date": None})
    assert cleared.fields["expiration_date"].status == "missing"
    assert cleared.fields["expiration_date"].normalization["status"] == "missing"
    corrected = apply_corrections(cleared, {"expiration_date": "2033-10-02"})
    assert corrected.fields["expiration_date"].status == "corrected"
    assert corrected.fields["expiration_date"].value == "2033-10-02"
    assert corrected.fields["expiration_date"].raw_value == "10/01/2033"
    assert corrected.fields["expiration_date"].original_value == "2033-10-01"


@pytest.mark.parametrize("raw", ['5-10"', "5'-10\"", "5'10\"", "5′10″"])
def test_height_punctuation_repair_is_field_specific_and_preserves_raw(raw):
    assert normalize_height(raw) == "5'10\""
    result = OCRResult(request_id="height", image={"width": 900, "height": 600})
    result.fields["height"] = FieldResult(value=raw, raw_value=raw, status="extracted")
    result = validate_result(result)
    assert result.fields["height"].value == "5'10\"" and result.fields["height"].raw_value == raw
    height_metadata = result.fields["height"].normalization.copy()
    assert validate_result(result).fields["height"].normalization == height_metadata
    result.fields["license_number"] = FieldResult(value="5-10", raw_value="5-10", status="extracted")
    assert validate_result(result).fields["license_number"].value == "5-10"


def test_spatial_candidates_keep_supported_ocr_date_separators_until_contextual_normalization():
    evidence = [
        line("Date of Birth", x=20, y=50, width=180, id="birth-label"),
        line("05|25|1990", x=20, y=80, width=160, id="birth-value"),
        line("Date of Issue", x=300, y=50, width=180, id="issue-label"),
        line("10∕01∕2025", x=300, y=80, width=160, id="issue-value"),
        line("Date of Expiry", x=600, y=50, width=180, id="expiry-label"),
        line("10\\01\\2033", x=600, y=80, width=160, id="expiry-value"),
        line("Height", x=20, y=180, width=100, id="height-label"),
        line("5'-10\"", x=20, y=210, width=120, id="height-value"),
    ]
    profile = select_profile(Jurisdiction(code="MD"), evidence, 1000, 600)
    fields = extract_fields(evidence, profile, image_size=(1000, 600))
    assert fields["date_of_birth"].raw_value == "05|25|1990"
    assert fields["issue_date"].raw_value == "10∕01∕2025"
    assert fields["expiration_date"].raw_value == "10\\01\\2033"
    assert fields["height"].raw_value == "5'-10\""
    result = validate_result(
        OCRResult(
            request_id="separator-regression",
            document_type="US_DRIVER_LICENSE",
            fields=fields,
            image={"width": 1000, "height": 600},
        )
    )
    assert result.fields["date_of_birth"].value == "1990-05-25"
    assert result.fields["issue_date"].value == "2025-10-01"
    assert result.fields["expiration_date"].value == "2033-10-01"
    assert result.fields["height"].value == "5'10\""
    assert result.fields["date_of_birth"].normalization["separator_corrected"]
    assert {"birth-label", "birth-value"}.issubset(result.fields["date_of_birth"].evidence_ids)
