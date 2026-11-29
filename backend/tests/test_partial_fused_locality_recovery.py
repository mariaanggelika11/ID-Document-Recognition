"""Recover observed address word breaks without guessing an absent state.

The partial row reproduces the batch-size regression: the primary recognizer
sees ``TESTCITYOR 97035`` and the existing parser retains city/ZIP. Only a real
second reading of those same pixels may establish the city/state boundary.
"""

from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np
import pytest
from app.extraction.tokens import build_tokens
from app.ocr.address_recovery import _proposal, recover_address_locality
from app.preprocessing.images import PreparedImage
from app.schemas.models import Evidence
from app.services.document_reading import read_evidence
from conftest import line

LOCALITY = {"city", "state", "zip_code"}


def partial_reading(locality="TESTCITYOR 97035"):
    pixels = np.full((700, 1000, 3), 230, np.uint8)
    prepared = PreparedImage(pixels, 1000, 700, np.eye(3), {}, original_pixels=pixels.copy())
    evidence = [
        line("CALIFORNIA", y=10),
        line("DRIVER LICENSE", y=45),
        line("DL C00912233", y=100),
        line("FN ALEX", y=145),
        line("LN EXAMPLE", y=190),
        line("DOB 01/17/1989", y=235),
        line("EXP 04/30/2034", y=275),
        line("ADDRESS: 84 FICTIONAL EXAMPLE RD", y=330, width=480),
        line(locality, y=370, width=300, id="observed-locality"),
    ]
    return prepared, read_evidence(evidence, pixels, True)


class AlternateBudget:
    remaining = 1

    def __init__(self, prepared, reading, locality="TEST CITY OR 97035", confidence=0.99):
        self.prepared = prepared
        self.reading = reading
        self.locality = locality
        self.confidence = confidence
        self.calls = 0

    def recognize_alternative(self, pixels):
        self.calls += 1
        assert pixels.size > 0
        proposal = _proposal(self.prepared, self.reading)
        assert proposal is not None
        _, inverse, _, _ = proposal
        forward = np.linalg.inv(inverse)
        result = []
        for index, (text, y, width) in enumerate(
            [("ADDRESS: 84 FICTIONAL EXAMPLE RD", 330, 480), (self.locality, 370, 300)]
        ):
            box = np.float32([[20, y], [20 + width, y], [20 + width, y + 24], [20, y + 24]])
            mapped = cv2.perspectiveTransform(box.reshape(1, 4, 2), forward)[0]
            result.append(
                Evidence(id=f"secondary-{index}", text=text, confidence=self.confidence, bbox=mapped.tolist())
            )
        return result


def test_partial_primary_row_does_not_itself_invent_a_state():
    _, reading = partial_reading()
    assert reading.fields["city"].value == "TESTCITYOR"
    assert reading.fields["zip_code"].value == "97035"
    assert reading.fields["state"].value is None
    assert reading.fields["city"].extraction_method == "address_block"


def test_secondary_word_breaks_resegment_only_the_same_observed_postal_row():
    prepared, reading = partial_reading()
    before = deepcopy(reading)
    budget = AlternateBudget(prepared, reading)
    result, events = recover_address_locality(budget, prepared, reading, include_diagnostics=True)

    assert budget.calls == 1
    assert events and events[0]["accepted"] is True
    assert [result.fields[key].value for key in ("city", "state", "zip_code")] == ["TEST CITY", "OR", "97035"]
    assert result.jurisdiction.code == "CA"  # Address state comes from pixels, not the issuer.
    for key in reading.fields.keys() - LOCALITY - {"street_address"}:
        assert result.fields[key].model_dump() == before.fields[key].model_dump()
    # The reread may attach agreeing OCR evidence to the unchanged street.
    for attribute in ("value", "raw_value", "status", "source"):
        assert getattr(result.fields["street_address"], attribute) == getattr(
            before.fields["street_address"], attribute
        )
    assert result.fields["zip_code"].raw_value == before.fields["zip_code"].raw_value
    for key in ("city", "state"):
        field = result.fields[key]
        assert field.status == "needs_review"
        recovery = field.normalization["address_region_recovery"]
        assert recovery["characters_unchanged"] is True
        assert recovery["original_locality_text"] == "TESTCITYOR 97035"
        assert set(field.evidence_ids) <= {item.id for item in result.evidence}
    assert "observed-locality" in {item.id for item in result.evidence}
    assert reading == before


@pytest.mark.parametrize("secondary", ["OTHER CITY OR 97035", "TEST CITY OR 97036", "TEST-CITY OR 97035"])
def test_changed_city_letters_postal_digits_or_punctuation_are_rejected(secondary):
    prepared, reading = partial_reading()
    before = deepcopy(reading)
    budget = AlternateBudget(prepared, reading, secondary)
    result, events = recover_address_locality(budget, prepared, reading)
    assert budget.calls == 1
    assert result is reading and reading == before
    assert events and events[0]["accepted"] is False


@pytest.mark.parametrize("locality", ["RICHMOND 23220", "BANGOR 04401", "TESTCITYOR 97035"])
def test_state_is_not_carved_from_a_city_without_secondary_observed_boundary(locality):
    prepared, reading = partial_reading(locality)
    before = deepcopy(reading)
    budget = AlternateBudget(prepared, reading, locality)
    result, events = recover_address_locality(budget, prepared, reading)
    assert result is reading and reading == before
    assert result.fields["state"].value is None
    assert not any(event["accepted"] for event in events)


@pytest.mark.parametrize("source,method", [("user", "address_block"), ("ocr", "inline")])
def test_independently_supplied_city_is_never_resegmented(source, method):
    prepared, reading = partial_reading()
    reading.fields["city"].source = source
    reading.fields["city"].extraction_method = method
    before = deepcopy(reading)
    budget = AlternateBudget(prepared, reading)
    result, events = recover_address_locality(budget, prepared, reading)
    assert result is reading and reading == before
    assert not any(event["accepted"] for event in events)


def test_different_city_evidence_cannot_be_rewritten_by_a_nearby_row():
    prepared, reading = partial_reading()
    unrelated = line("CITY TESTCITYOR", x=600, y=145, id="independent-city")
    reading.evidence.append(unrelated)
    build_tokens(reading.evidence)
    reading.fields["city"].evidence_ids = [unrelated.id]
    reading.fields["city"].bounding_boxes = [unrelated.bbox]
    before = deepcopy(reading)
    result, events = recover_address_locality(AlternateBudget(prepared, reading), prepared, reading)
    assert result is reading and reading == before
    assert not any(event["accepted"] for event in events)


def test_unrelated_existing_city_is_preserved_even_when_original_row_has_a_state_suffix():
    prepared, reading = partial_reading()
    reading.fields["city"].value = "ANOTHER CITY"
    reading.fields["city"].raw_value = "ANOTHER CITY"
    result, events = recover_address_locality(AlternateBudget(prepared, reading), prepared, reading)
    assert result is reading
    assert result.fields["city"].value == "ANOTHER CITY"
    assert result.fields["state"].value is None
    assert not any(event["accepted"] for event in events)


def test_low_confidence_secondary_cannot_resegment_a_populated_city():
    prepared, reading = partial_reading()
    result, events = recover_address_locality(AlternateBudget(prepared, reading, confidence=0.4), prepared, reading)
    assert result is reading
    assert result.fields["city"].value == "TESTCITYOR"
    assert result.fields["state"].value is None
    assert events and events[0]["accepted"] is False


@pytest.mark.parametrize("locality", ["TEST CITY OR 97035", "GLEN BURNIE 21062"])
def test_complete_or_non_suspicious_partial_locality_does_not_spend_a_read(locality):
    prepared, reading = partial_reading(locality)
    budget = AlternateBudget(prepared, reading)
    result, events = recover_address_locality(budget, prepared, reading)
    assert result is reading and budget.calls == 0 and events == []


def test_no_address_anchor_cannot_trigger_state_recovery():
    prepared, reading = partial_reading()
    reading.fields["street_address"].value = None
    budget = AlternateBudget(prepared, reading)
    result, events = recover_address_locality(budget, prepared, reading)
    assert result is reading and budget.calls == 0 and events == []


@pytest.mark.parametrize("unsupported", [True, False])
def test_unsupported_document_or_expired_budget_does_not_invoke_secondary(unsupported):
    prepared, reading = partial_reading()
    if unsupported:
        reading = replace(reading, unsupported=True)
    budget = AlternateBudget(prepared, reading)
    if not unsupported:
        budget.remaining = 0
    result, events = recover_address_locality(budget, prepared, reading)
    assert result is reading and budget.calls == 0 and events == []
