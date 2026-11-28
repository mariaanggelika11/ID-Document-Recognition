"""Scope explanations do not turn state IDs into driver-license predictions."""

import numpy as np
import pytest
from app.services.document_reading import read_evidence
from app.services.document_scope import describe_document_scope
from conftest import line


@pytest.mark.parametrize(
    "title,kind,reason",
    [
        ("IDENTIFICATION CARD", "US_STATE_ID", "unsupported_state_id"),
        ("IDENTIFICATIONCARD", "US_STATE_ID", "unsupported_state_id"),
        ("NON-DRIVER ID", "US_STATE_ID", "unsupported_state_id"),
        ("STATE ID CARD", "US_STATE_ID", "unsupported_state_id"),
        ("UNITED STATES PASSPORT", "PASSPORT", "unsupported_passport"),
        ("LEARNER'S PERMIT", "LEARNER_PERMIT", "unsupported_learner_permit"),
    ],
)
def test_explicit_excluded_type_has_specific_explanation(title, kind, reason):
    metadata = describe_document_scope([line(title, id="title")], "UNKNOWN")
    assert metadata["recognized_kind"] == kind
    assert metadata["supported"] is False
    assert metadata["reason"] == reason
    assert metadata["title_evidence_ids"] == ["title"]
    assert "driver license fronts only" in metadata["message"]


def test_supported_driver_license_is_not_reclassified_by_real_id_legend():
    evidence = [line("DRIVER'S LICENSE", id="title"), line("REAL ID", y=90, id="legend")]
    metadata = describe_document_scope(evidence, "US_DRIVER_LICENSE")
    assert metadata["recognized_kind"] == "US_DRIVER_LICENSE"
    assert metadata["supported"] is True


def test_unsupported_title_takes_precedence_over_a_contradictory_kind_argument():
    metadata = describe_document_scope([line("IDENTIFICATION CARD", id="title")], "US_DRIVER_LICENSE")
    assert metadata["supported"] is False
    assert metadata["recognized_kind"] == "US_STATE_ID"


def test_unknown_is_not_mislabeled_as_an_identified_state_id():
    metadata = describe_document_scope([line("UNCLEAR DOCUMENT")], "UNKNOWN")
    assert metadata["recognized_kind"] == "UNKNOWN"
    assert metadata["supported"] is False
    assert metadata["reason"] == "unrecognized_document"


def test_state_id_scope_stays_unknown_with_no_license_fields():
    evidence = [
        line("IDENTIFICATION CARD", id="title"),
        line("CUSTOMER NUMBER: T00000123", y=80, id="identifier"),
        line("1,2 Name", y=130, id="name-label"),
        line("EXAMPLE", y=170, id="family"),
        line("ALEX JO", y=200, id="given"),
    ]
    reading = read_evidence(evidence, np.zeros((800, 1200, 3), dtype=np.uint8), False)
    metadata = describe_document_scope(reading.evidence, reading.kind)
    assert reading.kind == "UNKNOWN" and reading.unsupported
    assert all(field.value is None for field in reading.fields.values())
    assert metadata["reason"] == "unsupported_state_id"
