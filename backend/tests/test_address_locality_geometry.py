"""Locality extraction uses observed address text and bounded geometry only."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line


def extract(rows):
    evidence = [
        line("Address", x=40, y=95, width=100, id="label"),
        line("123 EXAMPLE ROAD", x=40, y=130, width=240, id="street"),
        *rows,
    ]
    profile = select_profile(Jurisdiction(code="CA"), evidence)
    return extract_fields(evidence, profile)


def values(fields):
    return {key: fields[key].value for key in ("city", "state", "zip_code")}


@pytest.mark.parametrize("neighbor", ["ORGAN DONOR", "DOB 07/01/1985", "SEX F"])
def test_locality_prefix_survives_a_neighbor_field_grouped_on_the_same_row(neighbor):
    fields = extract(
        [
            line("GLEN", x=40, y=164, width=58, id="city-1"),
            line("BURNIE", x=106, y=164, width=90, id="city-2"),
            line("MD21062", x=204, y=164, width=95, id="state-zip"),
            line(neighbor, x=309, y=164, width=180, id="neighbor"),
        ]
    )
    assert values(fields) == {"city": "GLEN BURNIE", "state": "MD", "zip_code": "21062"}
    assert "neighbor" not in fields["city"].evidence_ids
    assert "neighbor" not in fields["zip_code"].evidence_ids


@pytest.mark.parametrize("layout", ["city_then_state_zip", "city_state_then_zip"])
def test_locality_can_continue_to_one_explicit_closing_line(layout):
    text = ("GLEN BURNIE", "MD21062-0010") if layout == "city_then_state_zip" else ("GLEN BURNIE MD", "21062-0010")
    fields = extract(
        [
            line(text[0], x=40, y=164, width=240, id="locality-1"),
            line(text[1], x=40, y=198, width=200, id="locality-2"),
        ]
    )
    assert values(fields) == {"city": "GLEN BURNIE", "state": "MD", "zip_code": "21062-0010"}
    assert {"locality-1", "locality-2"} <= set(fields["city"].evidence_ids)


@pytest.mark.parametrize("barrier", ["DOB 07/01/1985", "ORGAN DONOR", "OTHER PERSON"])
def test_locality_continuation_cannot_skip_a_foreign_or_untyped_line(barrier):
    fields = extract(
        [
            line("GLEN BURNIE", x=40, y=164, width=240, id="city"),
            line(barrier, x=40, y=198, width=240, id="barrier"),
            line("MD21062", x=40, y=232, width=160, id="state-zip"),
        ]
    )
    assert values(fields) == {"city": None, "state": None, "zip_code": None}


@pytest.mark.parametrize("x,y", [(350, 198), (40, 260)])
def test_locality_closing_line_must_remain_in_the_contiguous_address_column(x, y):
    fields = extract(
        [
            line("GLEN BURNIE", x=40, y=164, width=240, id="city"),
            line("MD21062", x=x, y=y, width=160, id="state-zip"),
        ]
    )
    assert values(fields) == {"city": None, "state": None, "zip_code": None}


@pytest.mark.parametrize("fused", ["RICHMOND23220", "GLEN BURNIEMD21062", "TESTCITYOR97035"])
def test_fused_city_state_boundaries_are_not_invented(fused):
    fields = extract([line(fused, x=40, y=164, width=290, id="locality")])
    assert values(fields) == {"city": None, "state": None, "zip_code": None}


def test_a_foreign_field_before_the_locality_is_a_barrier_not_a_prefix_to_ignore():
    fields = extract(
        [
            line("DOB", x=40, y=164, width=20, id="dob-label"),
            line("GLEN BURNIE MD21062", x=68, y=164, width=280, id="locality"),
        ]
    )
    assert values(fields) == {"city": None, "state": None, "zip_code": None}


@pytest.mark.parametrize("state,postal", [("MD", "21062"), ("NY", "00123"), ("OR", "97035-0004")])
@pytest.mark.parametrize("separator", ["-", " - "])
def test_observed_state_to_postal_hyphen_does_not_drop_the_locality(state, postal, separator):
    fields = extract([line(f"HARBOR RIDGE {state}{separator}{postal}", x=40, y=164, width=340, id="locality")])
    assert values(fields) == {"city": "HARBOR RIDGE", "state": state, "zip_code": postal}
    assert fields["city"].raw_value == "HARBOR RIDGE"
    assert fields["zip_code"].raw_value == postal
    assert "locality" in fields["zip_code"].evidence_ids


@pytest.mark.parametrize("fused", ["RICHMOND-23220", "HARBOR RIDGEMD-21062"])
def test_state_to_postal_hyphen_cannot_create_a_missing_city_state_boundary(fused):
    fields = extract([line(fused, x=40, y=164, width=340, id="locality")])
    assert fields["state"].value is None
