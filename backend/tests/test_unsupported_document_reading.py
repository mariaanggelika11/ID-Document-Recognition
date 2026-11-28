"""Shared identity labels on another document must not populate license data."""

from dataclasses import replace

import numpy as np
import pytest
from app.services.document_reading import read_evidence
from app.services.recognition import RecognitionService
from conftest import FixtureEngine, line


@pytest.mark.parametrize(
    "title", ["UNITED STATES PASSPORT", "IDENTIFICATION CARD", "NON-DRIVER ID", "LEARNER'S PERMIT"]
)
def test_explicit_other_document_retains_raw_evidence_but_no_license_fields(title):
    evidence = [
        line(title, id="title"),
        line("GIVEN NAMES: AMINA NOOR", y=100, id="given"),
        line("SURNAME: HART", y=160, id="family"),
        line("DOB: 05/12/1987", y=220, id="dob"),
    ]
    reading = read_evidence(evidence, np.zeros((800, 1200, 3), dtype=np.uint8), True)
    assert reading.kind == "UNKNOWN" and reading.unsupported
    assert all(value.value is None for value in reading.fields.values())
    assert reading.evidence[1].text == "GIVEN NAMES: AMINA NOOR"
    assert reading.trace["selected"] == {}


def test_missing_title_keeps_partial_observed_values():
    reading = read_evidence([line("GIVEN NAMES: AMINA NOOR")], np.zeros((800, 1200, 3), dtype=np.uint8), False)
    assert reading.kind == "UNKNOWN" and not reading.unsupported
    assert reading.fields["given_names"].value == "AMINA NOOR"


def test_explicit_passport_does_not_retry_until_its_title_disappears(settings, image_bytes):
    class PassportEngine(FixtureEngine):
        def __init__(self):
            super().__init__([line("UNITED STATES PASSPORT"), line("GIVEN NAMES: AMINA NOOR", y=100)])
            self.calls = 0

        def recognize(self, pixels):
            self.calls += 1
            return super().recognize(pixels)

    engine = PassportEngine()
    result = RecognitionService(replace(settings, robust_retry_enabled=True), engine).recognize(
        image_bytes, "image/png", "passport"
    )
    assert engine.calls == 1
    assert result.document_type == "UNKNOWN" and result.requires_review
    assert all(field.value is None for field in result.fields.values())
