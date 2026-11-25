"""A second OCR model must not overwrite supported identity characters by score."""

from copy import deepcopy

import numpy as np
import pytest
from conftest import line

from app.schemas.models import FieldResult
from app.services.document_reading import read_evidence
from app.services.model_consensus import merge_model_readings


def reading(*, first="ALEX", city="EXAMPLE CITY", diagnostics=True):
    evidence = [
        line("California", id="issuer", y=10),
        line("DRIVER LICENSE", id="title", y=40),
        line("DL 00012345", id="dl", y=90),
        line("FN " + first, id="fn", y=130),
        line("LN O'NEILL", id="ln", y=170),
        line("DOB 06/15/1995", id="dob", y=210),
        line("ISS 01/01/2024", id="iss", y=250),
        line("EXP 01/01/2030", id="exp", y=290),
        line("123 EXAMPLE ST", id="street", y=330),
        line(city + ", CA 90210", id="city", y=360),
    ]
    return read_evidence(evidence, np.zeros((600, 900, 3), np.uint8), diagnostics)


def test_only_actual_extra_word_breaks_can_replace_primary_spacing_with_review_and_provenance():
    primary, alternate = reading(city="EXAMPLECITY"), reading(city="EXAMPLE CITY")
    primary_before, alternate_before = deepcopy(primary), deepcopy(alternate)
    merged, events = merge_model_readings(primary, alternate, alternate_model="v5", primary_model="v4")
    field = merged.fields["city"]
    assert field.value == field.raw_value == "EXAMPLE CITY"
    assert field.status == "needs_review" and field.source == "ocr"
    metadata = field.normalization["model_consensus"]
    assert metadata["status"] == "whitespace_disagreement"
    assert metadata["selected_model"] == "v5"
    assert metadata["primary_value"] == "EXAMPLECITY"
    assert metadata["alternate_value"] == "EXAMPLE CITY"
    by_id = {item.id: item for item in merged.evidence}
    assert len(by_id) == len(merged.evidence)
    assert all(key in by_id for key in field.evidence_ids)
    assert all(key.startswith("alt-") for key in metadata["alternate_evidence_ids"])
    assert all(by_id[key].coordinate_space == "processed" for key in metadata["alternate_evidence_ids"])
    assert next(event for event in events if event["field"] == "city")["accepted"] is True
    assert primary.fields == primary_before.fields and primary.evidence == primary_before.evidence
    assert alternate.fields == alternate_before.fields and alternate.evidence == alternate_before.evidence
    assert merged.trace["selected"] == primary.trace["selected"]
    assert merged.trace["model_consensus"]["alternate_extraction"] == alternate.trace
    assert "EXAMPLE CITY" not in str(events)


def test_different_name_characters_keep_primary_even_if_alternate_score_is_higher():
    primary, alternate = reading(first="ALEX"), reading(first="ALFX")
    alternate.fields["first_name"].ocr_confidence = 1.0
    primary.fields["first_name"].ocr_confidence = 0.9
    merged, events = merge_model_readings(primary, alternate)
    field = merged.fields["first_name"]
    assert field.value == field.raw_value == "ALEX"
    assert field.ocr_confidence == 0.9
    assert field.status == "needs_review"
    assert field.normalization["model_consensus"]["status"] == "models_disagree"
    assert field.normalization["model_consensus"]["alternate_value"] == "ALFX"
    assert next(event for event in events if event["field"] == "first_name")["accepted"] is False


def test_missing_labeled_name_can_be_recovered_from_matching_image_region_without_splitting_it():
    primary, alternate = reading(first=""), reading(first="MARIA LUZ")
    assert primary.fields["first_name"].value is None
    merged, events = merge_model_readings(primary, alternate)
    field = merged.fields["first_name"]
    assert field.value == "MARIA LUZ"
    assert field.status == "needs_review"
    assert field.normalization["model_consensus"]["status"] == "recovered_missing_labeled_field"
    assert merged.fields["middle_name"].value is None
    assert next(event for event in events if event["field"] == "first_name")["accepted"] is True


@pytest.mark.parametrize(
    "cause", ["weak_association", "unlabeled", "calendar", "missing_evidence", "nonfinite_geometry"]
)
def test_alternate_fill_requires_typed_labeled_and_geometric_support(cause):
    primary, alternate = reading(first=""), reading(first="MARIA")
    key = "first_name"
    if cause == "weak_association":
        alternate.fields[key].association_confidence = 0.5
    elif cause == "unlabeled":
        alternate.fields[key].extraction_method = "unlabeled_shape"
    elif cause == "calendar":
        key = "date_of_birth"
        primary.fields[key] = FieldResult()
        alternate.fields[key].value = alternate.fields[key].raw_value = "02/30/1995"
    elif cause == "missing_evidence":
        alternate.fields[key].evidence_ids = ["missing"]
    else:
        next(item for item in alternate.evidence if item.id == "fn").bbox[0][0] = float("nan")
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields[key].value is None
    assert next(event for event in events if event["field"] == key)["reason"] == "unsupported_alternate_field"


@pytest.mark.parametrize("cause", ["issuer", "document_type", "coordinate_frame"])
def test_conflicting_document_context_blocks_all_secondary_fills(cause):
    primary, alternate = reading(first=""), reading(first="ALEX")
    if cause == "issuer":
        alternate.jurisdiction.code = "TX"
    elif cause == "document_type":
        alternate.kind = "UNKNOWN"
    else:
        for item in alternate.evidence:
            item.coordinate_space = "original"
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].value is None
    assert merged.fields["license_number"].value == "00012345"
    assert merged.fields["license_number"].status == "needs_review"
    assert len(events) == 1 and events[0]["accepted"] is False
    assert merged.evidence == primary.evidence


def test_differently_located_model_field_does_not_replace_or_fill_primary_name():
    primary, alternate = reading(first="ALEX"), reading(first="ALFX")
    for item in alternate.evidence:
        if item.id == "fn":
            item.bbox = [[x + 600, y + 400] for x, y in item.bbox]
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].value == "ALEX"
    assert next(event for event in events if event["field"] == "first_name")["reason"] == "different_field_regions"

    primary.fields["first_name"] = FieldResult()
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].value is None
    assert next(event for event in events if event["field"] == "first_name")["reason"] == "no_primary_geometric_support"


def test_word_breaks_already_recognized_in_primary_are_not_removed_or_shifted():
    primary, alternate = reading(city="EXAMPLE CITY"), reading(city="EXAMPLECITY")
    merged, _ = merge_model_readings(primary, alternate)
    assert merged.fields["city"].value == "EXAMPLE CITY"
    primary, alternate = reading(first="AB C"), reading(first="A B C")
    merged, _ = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].value == "A B C"
    primary, alternate = reading(first="AB CDE"), reading(first="A BC D E")
    # More spaces are insufficient if an already-observed word break is lost.
    merged, _ = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].value == "AB CDE"


def test_given_names_are_not_reinterpreted_as_first_or_middle_name_by_second_model():
    primary, alternate = reading(first=""), reading(first="MARIA LUZ")
    primary.fields["given_names"] = alternate.fields["first_name"].model_copy(deep=True)
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["given_names"].value == "MARIA LUZ"
    assert merged.fields["first_name"].value is None and merged.fields["middle_name"].value is None
    assert next(event for event in events if event["field"] == "first_name")["reason"] == "preserve_unsplit_given_names"


def test_agreement_does_not_upgrade_existing_review_status_and_ids_are_collision_safe():
    primary, alternate = reading(), reading()
    primary.fields["first_name"].status = "needs_review"
    collision = next(item for item in primary.evidence if item.id == "fn").model_copy(deep=True)
    collision.id = "alt-fn"
    primary.evidence.append(collision)
    merged, _ = merge_model_readings(primary, alternate)
    assert merged.fields["first_name"].status == "needs_review"
    assert merged.fields["first_name"].normalization["model_consensus"]["status"] == "agreement"
    assert "alt-2-fn" in merged.fields["first_name"].evidence_ids
    assert len({item.id for item in merged.evidence}) == len(merged.evidence)


def test_numeric_date_format_agreement_preserves_primary_raw_and_user_corrections_are_untouched():
    primary, alternate = reading(), reading()
    alternate.fields["date_of_birth"].value = "1995-06-15"
    primary.fields["first_name"].source = "user"
    primary.fields["first_name"].value = "REVIEWED"
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["date_of_birth"].raw_value == "06/15/1995"
    assert merged.fields["date_of_birth"].normalization["model_consensus"]["status"] == "agreement"
    assert merged.fields["first_name"].value == "REVIEWED"
    assert not any(event["field"] == "first_name" for event in events)


def test_no_diagnostics_are_added_when_primary_trace_is_disabled():
    primary, alternate = reading(diagnostics=False), reading()
    merged, _ = merge_model_readings(primary, alternate)
    assert merged.trace is None
