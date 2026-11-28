"""Names stop at document legends; typography must not erase printed values."""

import pytest
from app.extraction.candidates import Candidate, choose_candidates
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import FieldResult, Jurisdiction
from conftest import line


def extract(evidence, trace=None):
    return extract_fields(evidence, select_profile(Jurisdiction(), evidence), trace=trace)


@pytest.mark.parametrize("legend", ["ORGAN DONOR", "CUSTOMER IDENTIFIER", "UNITED STATES"])
def test_adjacent_document_legend_does_not_extend_a_name(legend):
    fields = extract(
        [
            line("FIRST NAME", 40, 100, 150, id="label"),
            line("AMINA", 205, 100, 95, id="name"),
            line(legend, 313, 100, 170, id="legend"),
        ]
    )
    assert fields["first_name"].value == "AMINA"
    assert "legend" not in fields["first_name"].evidence_ids


def test_legend_inside_one_ocr_box_is_rejected_without_inventing_a_crop():
    fields = extract([line("FIRST NAME: AMINA ORGAN DONOR", id="merged")])
    assert fields["first_name"].value is None


def test_small_label_and_larger_value_preserve_the_whole_given_name():
    label = line("GIVEN NAMES", 100, 100, 110, id="label")
    label.bbox = [[100, 100], [210, 100], [210, 110], [100, 110]]
    fields = extract([label, line("AMINA NOOR", 100, 145, 220, id="name")])
    assert fields["given_names"].value == "AMINA NOOR"
    assert fields["first_name"].value is None


@pytest.mark.parametrize("intervening", [True, False])
def test_small_label_does_not_reach_through_a_label_or_into_distant_text(intervening):
    label = line("GIVEN NAMES", 100, 100, 110, id="label")
    label.bbox = [[100, 100], [210, 100], [210, 110], [100, 110]]
    evidence = [label, line("AMINA NOOR", 100, 145 if intervening else 190, 220, id="name")]
    if intervening:
        evidence.append(line("ADDRESS", 100, 115, 110, id="address-label"))
    assert extract(evidence)["given_names"].value is None


def test_state_and_legend_word_inside_legitimate_name_are_not_blacklisted():
    fields = extract([line("FIRST NAME: VIRGINIA", id="first"), line("LAST NAME: SEXTON", y=100, id="last")])
    assert fields["first_name"].value == "VIRGINIA"
    assert fields["last_name"].value == "SEXTON"


def test_conflicting_alternative_is_reviewed_but_not_added_to_selected_source():
    candidates = [
        Candidate("given_names", "AMINA", ["correct"], ["label"], "GIVEN NAMES", "inline", 0.97, 0.99),
        Candidate("given_names", "AMINA NOOR", ["other"], ["label"], "GIVEN NAMES", "inline", 0.96, 0.99),
    ]
    fields = {"given_names": FieldResult()}
    choose_candidates(candidates, fields)
    assert fields["given_names"].value == "AMINA"
    assert fields["given_names"].status == "needs_review"
    assert "other" not in fields["given_names"].evidence_ids


def test_tall_overlapping_candidate_does_not_win_by_name_length():
    candidates = [
        Candidate(
            "given_names",
            "AMINA",
            ["name"],
            ["label"],
            "GIVEN NAMES",
            "inline",
            0.97,
            0.99,
            bbox=[[0, 0], [90, 0], [90, 24], [0, 24]],
        ),
        Candidate(
            "given_names",
            "AMINA NOOR",
            ["name", "next-row"],
            ["label"],
            "GIVEN NAMES",
            "inline",
            0.96,
            0.99,
            bbox=[[0, 0], [90, 0], [90, 60], [0, 60]],
        ),
    ]
    fields = {"given_names": FieldResult()}
    choose_candidates(candidates, fields)
    assert fields["given_names"].value == "AMINA"


def test_unrelated_longer_name_on_same_row_cannot_complete_the_selected_name():
    candidates = [
        Candidate(
            "given_names",
            "AMINA",
            ["name"],
            ["label"],
            "GIVEN NAMES",
            "label_right",
            0.97,
            0.99,
            token_keys=(1,),
            bbox=[[100, 100], [190, 100], [190, 124], [100, 124]],
        ),
        Candidate(
            "given_names",
            "AMINA NOOR",
            ["unrelated"],
            ["label"],
            "GIVEN NAMES",
            "label_right",
            0.96,
            0.99,
            token_keys=(2,),
            bbox=[[300, 100], [490, 100], [490, 124], [300, 124]],
        ),
    ]
    fields = {"given_names": FieldResult()}
    choose_candidates(candidates, fields)
    assert fields["given_names"].value == "AMINA"
    assert fields["given_names"].status == "needs_review"
