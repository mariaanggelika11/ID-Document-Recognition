"""Typed locality reread integration, character conservation and ROI provenance."""

from dataclasses import replace

import cv2
import numpy as np
from app.ocr.address_recovery import _proposal, recover_address_locality
from app.preprocessing.images import PreparedImage
from app.schemas.models import Evidence
from app.services.document_reading import read_evidence
from conftest import line


def fixture():
    pixels = np.full((700, 1000, 3), 230, np.uint8)
    prepared = PreparedImage(pixels, 1000, 700, np.eye(3), {}, original_pixels=pixels.copy())
    evidence = [
        line("CALIFORNIA", y=10),
        line("DRIVER LICENSE", y=45),
        line("DL 00012345", y=100),
        line("FN ALEX", y=145),
        line("LN EXAMPLE", y=190),
        line("DOB 01/17/1989", y=235),
        line("EXP 04/30/2034", y=275),
        line("ADDRESS: 123 EXAMPLE RD", y=330, width=320),
        line("TESTCITYCA00123", y=370, width=280),
    ]
    return prepared, read_evidence(evidence, pixels, True)


class Budget:
    remaining = 1

    def __init__(self, prepared, reading, text="TEST CITY CA 00123", outside=False):
        attempt = _proposal(prepared, reading)
        assert attempt is not None
        _, inverse, _, _ = attempt
        forward = np.linalg.inv(inverse)
        self.evidence = []
        self.calls = 0
        for index, (value, y, width) in enumerate([("ADDRESS: 123 EXAMPLE RD", 330, 320), (text, 370, 280)]):
            bbox = np.float32([[20, y], [20 + width, y], [20 + width, y + 24], [20, y + 24]])
            transformed = cv2.perspectiveTransform(bbox.reshape(1, 4, 2), forward)[0]
            if outside:
                transformed -= 1000
            self.evidence.append(Evidence(id=f"crop-{index}", text=value, confidence=0.99, bbox=transformed.tolist()))

    def recognize_alternative(self, pixels):
        assert pixels.size > 0
        self.calls += 1
        return self.evidence


def test_observed_word_breaks_recover_without_changing_identity_or_characters():
    prepared, reading = fixture()
    original = reading.fields["license_number"].model_dump()
    assert not reading.fields["city"].value
    budget = Budget(prepared, reading)
    result, events = recover_address_locality(budget, prepared, reading, include_diagnostics=True)
    assert events[0]["accepted"] is True and budget.calls == 1
    assert [result.fields[k].value for k in ("city", "state", "zip_code")] == ["TEST CITY", "CA", "00123"]
    assert result.fields["license_number"].model_dump() == original
    assert result.fields["address_line_2"].value is None
    assert reading.fields["city"].value is None
    for name in ("city", "state", "zip_code"):
        field = result.fields[name]
        assert field.status == "needs_review"
        assert field.normalization["address_region_recovery"]["characters_unchanged"]
        assert set(field.evidence_ids) <= {item.id for item in result.evidence}
    recovered = [e for e in result.evidence if e.id.startswith("alt-address-reread")]
    assert recovered and all(0 <= x <= 1000 and 0 <= y <= 700 for e in recovered for x, y in e.bbox)


def test_changed_postal_digits_or_city_letters_are_not_silently_adopted():
    prepared, reading = fixture()
    result, events = recover_address_locality(Budget(prepared, reading, "OTHER CITY CA 99999"), prepared, reading)
    assert result is reading and events[0]["accepted"] is False
    assert events[0]["reason"] == "locality_characters_disagree"


def test_outside_crop_reading_rejected():
    prepared, reading = fixture()
    result, events = recover_address_locality(Budget(prepared, reading, outside=True), prepared, reading)
    assert result is reading and events[0]["reason"] == "reread_outside_crop"


def test_city_hyphen_is_not_discarded_to_make_readings_match():
    prepared, reading = fixture()
    for item in reading.evidence:
        if item.text == "TESTCITYCA00123":
            item.text = "TEST-CITYCA00123"
    result, events = recover_address_locality(Budget(prepared, reading), prepared, reading)
    assert result is reading
    assert events[0]["reason"] == "locality_characters_disagree"


def test_unprinted_state_or_complete_address_does_not_request_new_state():
    prepared, reading = fixture()
    reading.fields["city"].value = "TEST CITY"
    reading.fields["zip_code"].value = "00123"
    assert _proposal(prepared, reading) is None
    reading.fields["state"].value = "CA"
    assert _proposal(prepared, reading) is None


def test_unsupported_and_expired_budget_never_invoke_model():
    prepared, reading = fixture()

    class Never:
        remaining = 0

        def recognize_alternative(self, _):
            raise AssertionError("No capacity")

    assert recover_address_locality(Never(), prepared, reading) == (reading, [])
    assert recover_address_locality(Never(), prepared, replace(reading, kind="UNKNOWN"))[1] == []
