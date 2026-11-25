"""Earlier image evidence can survive a better crop without new OCR or guessing."""

from copy import deepcopy

import cv2
import numpy as np
import pytest
from conftest import line

from app.schemas.models import FieldResult, Jurisdiction
from app.services.document_reading import read_evidence
from app.services.prior_readings import retain_prior_readings

INVERSE = np.float64([[1.5, 0.04, 100], [0.02, 1.4, 50], [0.00001, -0.00001, 1]])
SIZE = (600, 500)


def _prior():
    evidence = [
        line("California", x=200, y=100, id="issuer"),
        line("DRIVER LICENSE", x=200, y=135, id="title"),
        line("DL D0001234", x=200, y=185, id="number"),
        line("FN AMINA", x=200, y=235, id="first"),
        line("LN EXAMPLE", x=200, y=285, id="last"),
        line("DOB 06/15/1995", x=200, y=335, id="dob"),
        line("EXP 01/01/2034", x=200, y=385, id="expiry"),
        line("Se", x=500, y=420, width=35, id="sex-label"),
        line("M", x=500, y=448, width=20, confidence=0.9972, id="sex-value"),
    ]
    prior = read_evidence(evidence, np.zeros((800, 1100, 3), np.uint8), True)
    assert prior.fields["sex"].value == "M"
    # The observed bug has a strong value but only a fuzzy/truncated label.
    prior.fields["sex"].association_confidence = 0.743
    prior.fields["sex"].status = "needs_review"
    return prior


def _current(prior, *, diagnostics=True):
    evidence = []
    for old in prior.evidence:
        if old.id == "sex-label":
            continue
        item = old.model_copy(deep=True)
        item.bbox = cv2.perspectiveTransform(np.float32(old.bbox).reshape(1, 4, 2), np.linalg.inv(INVERSE))[0].tolist()
        evidence.append(item)
    current = read_evidence(evidence, np.zeros((SIZE[1], SIZE[0], 3), np.uint8), diagnostics)
    assert current.fields["sex"].value is None
    return current


def test_strong_value_with_weak_labeled_association_is_retained_inside_final_frame_with_source_provenance():
    prior = _prior()
    current = _current(prior)
    current_before, prior_before = deepcopy(current), deepcopy(prior)
    merged, events = retain_prior_readings(current, INVERSE, SIZE, [(prior, np.eye(3))])
    value = merged.fields["sex"]
    assert value.value == value.raw_value == "M"
    assert value.source == "ocr" and value.status == "needs_review"
    assert value.confidence is None
    assert value.ocr_confidence == pytest.approx(0.9972)
    assert value.association_confidence == pytest.approx(0.743)
    assert value.extraction_method == prior.fields["sex"].extraction_method
    details = value.normalization["prior_image_reading"]
    assert details["current_region_corroborated"] is True
    assert details["original_evidence_ids"] == prior.fields["sex"].evidence_ids
    assert np.allclose(details["prior_to_current"], np.linalg.inv(INVERSE))
    by_id = {item.id: item for item in merged.evidence}
    source = {item.id: item for item in prior.evidence}
    for old_id, new_id in zip(prior.fields["sex"].evidence_ids, value.evidence_ids):
        assert new_id.startswith("prior-")
        expected = cv2.perspectiveTransform(np.float32(source[old_id].bbox).reshape(1, 4, 2), np.linalg.inv(INVERSE))[0]
        assert np.allclose(by_id[new_id].bbox, expected, atol=0.001)
        assert by_id[new_id].coordinate_space == "processed"
    assert merged.coverage["sex"]["retained_from_prior_image_reading"] is True
    assert any(item["field"] == "sex" and item["accepted"] for item in events)
    assert "raw_value" not in str(events)
    assert merged.trace["prior_image_readings"]["mapped_tokens"]
    assert current.fields == current_before.fields and current.evidence == current_before.evidence
    assert prior.fields == prior_before.fields and prior.evidence == prior_before.evidence


@pytest.mark.parametrize("cause", ["current_value", "user_clear", "unresolved_raw"])
def test_retention_never_overrides_current_values_user_clears_or_unresolved_raw(cause):
    prior = _prior()
    current = _current(prior)
    if cause == "current_value":
        current.fields["sex"] = FieldResult(value="F", raw_value="F", status="extracted")
    elif cause == "user_clear":
        current.fields["sex"] = FieldResult(source="user")
    else:
        current.fields["sex"] = FieldResult(raw_value="?", status="invalid")
    expected = deepcopy(current.fields["sex"])
    merged, _ = retain_prior_readings(current, INVERSE, SIZE, [(prior, np.eye(3))])
    assert merged.fields["sex"] == expected
    assert merged.evidence == current.evidence


@pytest.mark.parametrize(
    "cause", ["low_ocr", "low_association", "unlabeled", "invalid_value", "unrecognized_raw", "outside_roi", "bad_box"]
)
def test_prior_value_requires_typed_recognized_labeled_in_bounds_evidence(cause):
    prior = _prior()
    current = _current(prior)
    field = prior.fields["sex"]
    if cause == "low_ocr":
        field.ocr_confidence = 0.79
    elif cause == "low_association":
        field.association_confidence = 0.69
    elif cause == "unlabeled":
        field.extraction_method = "unlabeled_shape"
    elif cause == "invalid_value":
        field.value = field.raw_value = "Q"
    elif cause == "unrecognized_raw":
        field.value = field.raw_value = "F"
    elif cause == "outside_roi":
        prior.evidence[-1].bbox = [[1400, 900], [1420, 900], [1420, 924], [1400, 924]]
    else:
        prior.evidence[-1].bbox[0][0] = float("nan")
    merged, events = retain_prior_readings(current, INVERSE, SIZE, [(prior, np.eye(3))])
    assert merged.fields["sex"].value is None
    assert merged.evidence == current.evidence
    assert not any(item["field"] == "sex" and item["accepted"] for item in events)


@pytest.mark.parametrize("cause", ["issuer", "identifier", "document_type", "already_original", "singular_matrix"])
def test_prior_context_and_transform_must_belong_to_the_same_license(cause):
    prior = _prior()
    current = _current(prior)
    matrix = np.eye(3)
    if cause == "issuer":
        prior.jurisdiction = Jurisdiction(code="TX")
    elif cause == "identifier":
        prior.fields["license_number"].value = "OTHER0009"
    elif cause == "document_type":
        prior.kind = "UNKNOWN"
    elif cause == "already_original":
        prior.evidence[-1].coordinate_space = "original"
    else:
        matrix = np.zeros((3, 3))
    merged, events = retain_prior_readings(current, INVERSE, SIZE, [(prior, matrix)])
    assert merged.fields["sex"].value is None
    assert merged.evidence == current.evidence
    assert events and events[0]["accepted"] is False


def test_conflicting_prior_character_readings_do_not_fill_an_absent_field():
    first = _prior()
    second = deepcopy(first)
    second.fields["sex"].value = second.fields["sex"].raw_value = "F"
    second.evidence[-1].text = "F"
    current = _current(first)
    merged, events = retain_prior_readings(current, INVERSE, SIZE, [(first, np.eye(3)), (second, np.eye(3))])
    assert merged.fields["sex"].value is None
    assert any(item["reason"] == "conflicting_prior_readings" for item in events)


def test_imported_evidence_ids_are_collision_safe_and_diagnostics_remain_opt_in():
    prior = _prior()
    current = _current(prior, diagnostics=False)
    collision = next(item for item in current.evidence if item.id == "sex-value").model_copy(deep=True)
    collision.id = "prior-0-sex-value"
    current.evidence.append(collision)
    merged, _ = retain_prior_readings(current, INVERSE, SIZE, [(prior, np.eye(3))])
    assert merged.fields["sex"].value == "M"
    assert "prior-0-2-sex-value" in merged.fields["sex"].evidence_ids
    assert len({item.id for item in merged.evidence}) == len(merged.evidence)
    assert merged.trace is None


def test_retention_preserves_unsplit_current_given_names():
    prior = _prior()
    current = _current(prior)
    current.fields["first_name"] = FieldResult()
    current.fields["given_names"] = prior.fields["first_name"].model_copy(deep=True)
    merged, events = retain_prior_readings(current, INVERSE, SIZE, [(prior, np.eye(3))])
    assert merged.fields["first_name"].value is None
    assert merged.fields["given_names"].value == "AMINA"
    assert any(
        item["field"] == "first_name" and item["reason"] == "preserve_current_name_representation" for item in events
    )
