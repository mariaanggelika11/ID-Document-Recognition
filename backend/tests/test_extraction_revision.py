"""Evidence regressions for the reported Maryland failure and generic label layouts."""

import json
from pathlib import Path

import pytest
from conftest import line

from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, Jurisdiction, OCRResult
from app.validation.rules import validate_result


def extract(evidence, *, jurisdiction=None, trace=None, size=(1200, 700)):
    profile = select_profile(Jurisdiction(code=jurisdiction), evidence, *size)
    return extract_fields(evidence, profile, trace=trace, image_size=size)


@pytest.fixture
def observed_maryland_tokens():
    fixture = json.loads((Path(__file__).parent / "fixtures/maryland_observed_tokens.json").read_text())
    assert fixture["original_image_stored"] is False
    return [Evidence(**item) for item in fixture["evidence"]]


@pytest.mark.parametrize("scale,dx,dy", [(1.0, 0, 0), (0.5, 40, 30), (1.5, 125, 75)])
def test_observed_tokens_recover_visible_values_without_fixed_coordinates(observed_maryland_tokens, scale, dx, dy):
    for token in observed_maryland_tokens:
        token.bbox = [[x * scale + dx, y * scale + dy] for x, y in token.bbox]
    trace = {}
    fields = extract(
        observed_maryland_tokens, jurisdiction="MD", trace=trace, size=(1200 * scale + dx, 700 * scale + dy)
    )
    result = validate_result(
        OCRResult(
            request_id="fictional-sample",
            document_type="US_DRIVER_LICENSE",
            image={"width": 1200, "height": 700},
            fields=fields,
            issuing_jurisdiction=Jurisdiction(code="MD"),
        )
    )
    expected = {
        "license_number": "MD-12345678901",
        "given_names": "JOHN DOE",
        "last_name": "SAMPLE",
        "date_of_birth": "1990-05-25",
        "issue_date": "2025-10-01",
        "expiration_date": "2033-10-01",
        "street_address": "123 LONG EXAMPLE NAME ST 1000",
        "city": "ANYTOWN",
        "state": "MD",
        "zip_code": "20650",
        "sex": "M",
        "height": "5'10\"",
        "weight": "180",
        "license_class": "B",
    }
    for name, value in expected.items():
        assert result.fields[name].value == value, name
        assert result.fields[name].evidence_ids
        assert result.fields[name].extraction_method
    assert result.fields["first_name"].value is None
    assert result.fields["middle_name"].value is None
    assert result.fields["full_name"].value is None
    assert result.fields["endorsements"].value is None
    assert result.fields["height"].raw_value == '5-10"'
    assert result.fields["date_of_birth"].status == "needs_review"  # OCR label is damaged, value is readable.
    assert any(item["field"] == "date_of_birth" and item["match_method"] == "fuzzy_label" for item in trace["labels"])
    assert all(
        token.line_id and token.region_id and token.reading_order is not None for token in observed_maryland_tokens
    )
    assert trace["tokens"][0]["coordinate_space"] == "processed_document"


def test_fragmented_labels_group_without_creating_a_bare_name_field():
    evidence = [
        line("Family", x=20, y=100, width=70, id="family"),
        line("name", x=95, y=101, width=55, id="name"),
        line("SAMPLE", x=20, y=130, width=110, id="surname"),
        line("Date", x=300, y=100, width=60, id="date"),
        line("of", x=365, y=100, width=25, id="of"),
        line("exp", x=395, y=101, width=45, id="exp"),
        line("10/01/2033", x=300, y=130, width=150, id="value"),
    ]
    fields = extract(evidence)
    assert fields["last_name"].value == "SAMPLE"
    assert fields["full_name"].value is None
    assert fields["expiration_date"].value == "10/01/2033"
    assert {"date", "of", "exp", "value"}.issubset(fields["expiration_date"].evidence_ids)


def test_field_type_rejection_prefers_height_in_its_own_column():
    evidence = [
        line("Date of Birth", x=20, y=100, width=150, id="dob"),
        line("Sex", x=180, y=100, width=35, id="sex"),
        line("Height", x=240, y=100, width=80, id="height"),
        line("Weight", x=400, y=100, width=80, id="weight"),
        line("05/25/1990", x=20, y=125, width=150, id="birth"),
        line("M", x=180, y=125, width=25, id="m"),
        line('5-10"', x=240, y=121, width=70, id="feet"),
        line("180", x=400, y=122, width=65, id="pounds"),
    ]
    trace = {}
    fields = extract(evidence, trace=trace)
    assert fields["height"].value == '5-10"'
    assert fields["sex"].value == "M"
    assert fields["weight"].value == "180"
    assert fields["date_of_birth"].value == "05/25/1990"


def test_type_validator_rejects_nearest_wrong_candidate_and_uses_valid_one():
    evidence = [
        line("Height", x=20, y=100, width=80, id="label"),
        line("M", x=20, y=128, width=20, id="wrong"),
        line("5'10\"", x=20, y=160, width=90, id="correct"),
    ]
    trace = {}
    fields = extract(evidence, trace=trace)
    assert fields["height"].value == "5'10\""
    assert any(
        item["field"] == "height" and item["raw_value"] == "M" and item["reason"] == "not_a_height_measurement"
        for item in trace["rejected"]
    )


def test_standalone_dl_does_not_select_portrait_dates_or_vertical_serial():
    evidence = [
        line("DL", x=600, y=50, width=40, id="document-indicator"),
        line("05/25/1990", x=750, y=90, width=170, id="ghost-date"),
        Evidence(
            id="serial", text="9999999999999", confidence=0.99, bbox=[[100, 100], [120, 100], [120, 400], [100, 400]]
        ),
    ]
    fields = extract(evidence)
    assert fields["license_number"].value is None
    assert fields["license_class"].value is None


def test_unreadable_identifier_remains_missing_and_no_fuzzy_value_substitution():
    fields = extract([line("Customer identifier", x=20, y=100, id="label"), line("05/25/1990", x=20, y=128, id="date")])
    assert fields["license_number"].value is None
    fields = extract([line("Customer ID: M0-I005", id="identifier")])
    assert fields["license_number"].value == "M0-I005"


@pytest.mark.parametrize(
    "jurisdiction,alias,identifier",
    [
        ("CA", "License number", "A00012345"),
        ("TX", "DL Number", "000654321"),
        ("FL", "Customer ID", "F-123-00005"),
        ("NY", "Driver License Number", "NY 000077"),
        ("DC", "LIC NO", "001002003"),
    ],
)
def test_generic_alias_templates_are_not_maryland_coordinates(jurisdiction, alias, identifier):
    # Fictional label templates, not official state layouts or measured state coverage.
    evidence = [
        line(f"{alias}: {identifier}", x=100, y=70, width=500, id="id"),
        line("Given Names", x=100, y=170, width=150, id="given-label"),
        line("MARIA ANGELA", x=100, y=200, width=230, id="given-value"),
        line("Family Name", x=100, y=260, width=150, id="family-label"),
        line("EXAMPLE", x=100, y=290, width=150, id="family-value"),
    ]
    fields = extract(evidence, jurisdiction=jurisdiction)
    assert fields["license_number"].value == identifier
    assert fields["given_names"].value == "MARIA ANGELA"
    assert fields["first_name"].value is None and fields["middle_name"].value is None
    assert fields["last_name"].value == "EXAMPLE"


def test_address_state_may_differ_from_issuer_and_zip_need_not_have_space():
    evidence = [
        line("Address", x=20, y=100, width=90, id="label"),
        line("001 SAMPLE NAME ST", x=20, y=127, width=280, id="street"),
        line("1000", x=298, y=127, width=70, id="suffix"),
        line("ANYTOWN VA22030", x=20, y=160, width=280, id="city"),
    ]
    fields = extract(evidence, jurisdiction="MD")
    assert fields["street_address"].value == "001 SAMPLE NAME ST 1000"
    assert fields["full_name"].value is None
    assert fields["state"].value == "VA"
    assert fields["zip_code"].value == "22030"


def test_ocr_tolerance_changes_labels_only():
    fields = extract(
        [
            line("D0B 05/25/1990", id="date"),
            line("1SS 10/01/2025", y=100, id="issue"),
            line("FN S0NIA", y=200, id="name"),
        ]
    )
    assert fields["date_of_birth"].value == "05/25/1990"
    assert fields["issue_date"].value == "10/01/2025"
    # A digit inside a name is not silently rewritten to a letter.
    assert fields["first_name"].value is None


def test_duplicate_public_ids_do_not_collapse_internal_geometry():
    fields = extract([line("FN JANE", x=20, y=100, id="duplicate"), line("LN EXAMPLE", x=20, y=160, id="duplicate")])
    assert fields["first_name"].value == "JANE"
    assert fields["last_name"].value == "EXAMPLE"


def test_inline_label_and_value_can_touch_without_rewriting_values():
    fields = extract([line("SexF Height5'07\" Weight180", width=600, id="inline")])
    assert fields["sex"].value == "F"
    assert fields["height"].value == "5'07\""
    assert fields["weight"].value == "180"


def test_weak_identifier_label_survives_unrelated_label_in_same_ocr_box():
    fields = extract([line("DL AB 1 EXP 01/01/2030", width=600, id="combined")])
    assert fields["license_number"].value == "AB 1"
    assert fields["expiration_date"].value == "01/01/2030"
