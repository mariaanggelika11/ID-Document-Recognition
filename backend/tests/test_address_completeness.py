"""Address text is preserved without guessing a missing postal-state boundary."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction, OCRResult
from app.validation.rules import validate_result
from conftest import line


def address(locality, *, x=40, y=100, scale=1):
    evidence = [
        line("Address", x=x, y=y, width=100, id="label"),
        line("123 ANY STREET", x=x, y=y + 30, width=220, id="street"),
        line(locality, x=x, y=y + 60, width=320, id="locality"),
    ]
    for item in evidence:
        item.bbox = [[px * scale, py * scale] for px, py in item.bbox]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code="CA"), evidence))
    return validate_result(
        OCRResult(
            request_id="address-probe",
            document_type="US_DRIVER_LICENSE",
            issuing_jurisdiction=Jurisdiction(code="CA"),
            fields=fields,
            image={"width": 1200, "height": 800},
        )
    )


@pytest.mark.parametrize(
    "locality,city,state,zip_code",
    [
        ("GLEN BURNIE MD 21062", "GLEN BURNIE", "MD", "21062"),
        ("GLEN BURNIE MD21062", "GLEN BURNIE", "MD", "21062"),
        ("GLEN BURNIE, md 21062", "GLEN BURNIE", "MD", "21062"),
        ("SAN JOSÉ CA 95112", "SAN JOSÉ", "CA", "95112"),
        ("SANTA FE NM 87501-0042", "SANTA FE", "NM", "87501-0042"),
    ],
)
@pytest.mark.parametrize("scale", [0.6, 1, 1.4])
def test_printed_locality_components_preserve_text_and_do_not_use_issuer(locality, city, state, zip_code, scale):
    result = address(locality, scale=scale)
    assert result.fields["street_address"].value == "123 ANY STREET"
    assert result.fields["city"].value == city
    assert result.fields["state"].value == state
    assert result.fields["zip_code"].value == zip_code
    assert result.issuing_jurisdiction.code == "CA"
    assert "locality" in result.fields["city"].evidence_ids


@pytest.mark.parametrize("locality", ["GLEN BURNIEMD21062", "RICHMOND23220", "BOSTONMA02108"])
def test_unparsed_line_is_reviewable_without_carving_a_state_from_a_city(locality):
    result = address(locality)
    assert result.fields["address_line_2"].value == locality
    assert result.fields["address_line_2"].status == "needs_review"
    assert result.fields["address_line_2"].extraction_method == "unparsed_address_line"
    assert all(result.fields[key].value is None for key in ("city", "state", "zip_code"))


def test_missing_locality_does_not_copy_the_issuing_state():
    result = address("NOT READABLE")
    assert all(result.fields[key].value is None for key in ("address_line_2", "city", "state", "zip_code"))
