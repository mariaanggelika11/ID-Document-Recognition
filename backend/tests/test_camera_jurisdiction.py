"""Issuer checks for a credential embedded in a camera photograph of a screen."""

import pytest
from conftest import line

from app.classification.jurisdictions import classify_jurisdiction


def test_issuer_is_relative_to_title_instead_of_surrounding_camera_frame():
    evidence = [
        line("by EXAMPLE REPORTER | NEWS", x=350, y=150, width=550),
        line("Wednesday, October 1, 2025", x=350, y=185, width=500),
        line("MARYLANDS", x=420, y=540, width=250),
        line("Driver's License", x=420, y=574, width=230),
        line("EXAMPLE CITY VA 22000", x=500, y=830, width=380),
        line("New Maryland driver's license was unveiled this week", x=350, y=1010, width=700),
    ]
    state = classify_jurisdiction(evidence, 1300)
    assert state.code == "MD"
    assert 0.70 < state.confidence < 0.90


@pytest.mark.parametrize(
    "header,expected",
    [
        ("CALIF0RNIA", "CA"),
        ("NORTH CAROLINAS", "NC"),
        ("STATE OF NEW YORK", "NY"),
        ("NEW YORK STATE", "NY"),
        ("COMMONWEALTH OF VIRGINIA", "VA"),
        ("WASHINGTON, D.C.", "DC"),
        ("WEST VIRGINIA", "WV"),
        ("MARYLAND USA", "MD"),
    ],
)
def test_state_headers_are_generic_and_keep_multiword_names(header, expected):
    assert classify_jurisdiction([line(header, y=500), line("DRIVER LICENSE", y=540)], 1000).code == expected


@pytest.mark.parametrize(
    "state_text",
    [
        "Maryland unveiled a new license",
        "This is Maryland's new design",
        "123 CALIF0RNIA STREET",
        "EXAMPLE CITY CALIFORNIA 90210",
        "MVA unveiled Maryland's new driver's license and ID card design",
        "TEXAS AND MARYLAND",
        "MD",
        "I0WA",
    ],
)
def test_prose_addresses_postal_codes_and_short_fuzzy_names_do_not_establish_issuer(state_text):
    assert classify_jurisdiction([line(state_text, y=500), line("DRIVER LICENSE", y=540)], 1000).code is None


def test_article_title_and_caption_cannot_supply_a_credential_title_anchor():
    evidence = [
        line("MARYLAND", y=500),
        line("Maryland driver's license redesign announced", y=540),
    ]
    assert classify_jurisdiction(evidence, 1000).code is None


def test_short_state_far_from_title_does_not_supply_issuer():
    evidence = [line("TEXAS", y=100), line("Driver's License", y=550)]
    assert classify_jurisdiction(evidence, 1100).code is None


def test_two_embedded_credentials_with_competing_states_remain_unresolved():
    evidence = [
        line("MARYLAND", x=50, y=400),
        line("Driver's License", x=50, y=435),
        line("CALIFORNIA", x=550, y=400),
        line("Driver's License", x=550, y=435),
    ]
    state = classify_jurisdiction(evidence, 1000)
    assert state.code is None
    assert {candidate["code"] for candidate in state.alternatives} == {"MD", "CA"}


def test_combined_state_and_title_are_supported_without_article_substring_matching():
    assert classify_jurisdiction([line("New York State Driver License", y=500)], 1000).code == "NY"
