"""Spend Maryland retry calls on missing rows only after observed upright context."""

from copy import deepcopy

import numpy as np
import pytest
from app.ocr.robustness import rotate_image
from app.preprocessing.images import PreparedImage
from app.services.document_reading import read_evidence
from app.services.maryland_context import supported_upright_maryland
from app.services.robust_recognition import ReadingBudget, recover_reading
from app.validation.critical import critical_slot_count
from conftest import line


def _partial_reading(state="Maryland"):
    evidence = [
        line(state, x=30, y=20, width=200, id="state"),
        line("Driver's License", x=30, y=60, width=230, id="title"),
        line("Customer identifier", x=250, y=120, width=230, id="number-label"),
        line("M-00012345", x=250, y=152, width=240, id="number"),
        line("Address", x=250, y=230, width=110, id="street-label"),
        line("123 EXAMPLE STREET", x=250, y=262, width=350, id="street"),
    ]
    pixels = np.full((500, 900, 3), 235, np.uint8)
    return read_evidence(evidence, pixels, False), pixels


def _prepared(pixels):
    return PreparedImage(
        pixels=pixels,
        width=pixels.shape[1],
        height=pixels.shape[0],
        inverse_transform=np.eye(3),
        quality={"warnings": [], "preprocessing": {"applied_operations": []}},
    )


class EmptyRetryEngine:
    """Records actual attempted pixels without simulating successful OCR."""

    def __init__(self):
        self.calls = []

    def recognize(self, pixels):
        self.calls.append(("normal", pixels.shape[:2]))
        return []

    def recognize_detailed(self, pixels):
        self.calls.append(("detailed", pixels.shape[:2]))
        return []


def test_low_critical_count_on_supported_upright_maryland_keeps_budget_for_detail():
    reading, pixels = _partial_reading()
    assert critical_slot_count(reading.fields) == 1
    before = deepcopy(reading)
    engine = EmptyRetryEngine()
    budget = ReadingBudget(engine, maximum=3)

    recovered, details = recover_reading(budget, _prepared(pixels), reading, reserve_calls=1)

    assert details["orientation_skip_reason"] == "supported_upright_maryland_header_and_labeled_values"
    assert [event["operation"] for event in details["attempts"]] == ["higher_resolution_text_detection"]
    assert engine.calls == [("detailed", pixels.shape[:2])]
    assert budget.calls == 1 and budget.remaining == 2
    assert recovered is reading
    assert {key: value.model_dump() for key, value in recovered.fields.items()} == {
        key: value.model_dump() for key, value in before.fields.items()
    }
    assert [item.model_dump() for item in reading.evidence] == [item.model_dump() for item in before.evidence]


@pytest.mark.parametrize("state", ["California", "Virginia", "Texas"])
def test_other_known_issuers_retain_existing_low_critical_orientation_attempts(state):
    reading, pixels = _partial_reading(state)
    assert reading.jurisdiction.code is not None
    engine = EmptyRetryEngine()
    _, details = recover_reading(ReadingBudget(engine, 3), _prepared(pixels), reading, reserve_calls=1)
    assert "orientation_skip_reason" not in details
    assert details["attempts"][0]["operation"] == "whole_document_rotation"
    assert [event["rotation_degrees_clockwise"] for event in details["attempts"]] == [180, 90]
    assert len(engine.calls) == 2


@pytest.mark.parametrize("weakness", ["unknown_kind", "unknown_issuer", "weak_issuer", "sparse", "sideways"])
def test_uncertain_or_sideways_maryland_retains_orientation_attempts(weakness):
    reading, pixels = _partial_reading()
    if weakness == "unknown_kind":
        reading.kind = "UNKNOWN"
    elif weakness == "unknown_issuer":
        reading.jurisdiction.code = None
    elif weakness == "weak_issuer":
        reading.jurisdiction.confidence = 0.72
    elif weakness == "sparse":
        reading.evidence = reading.evidence[:2]
    else:
        attempt = rotate_image(pixels, 90)
        for item in reading.evidence:
            box = np.asarray(item.bbox)
            mapped = np.column_stack((pixels.shape[0] - 1 - box[:, 1], box[:, 0]))
            item.bbox = mapped.tolist()
        pixels = attempt.pixels
    engine = EmptyRetryEngine()
    _, details = recover_reading(ReadingBudget(engine, 3), _prepared(pixels), reading, reserve_calls=1)
    assert "orientation_skip_reason" not in details
    assert details["attempts"][0]["operation"] == "whole_document_rotation"
    assert len(engine.calls) == 2


@pytest.mark.parametrize(
    "weakness",
    [
        "weak_title",
        "inexact_header",
        "unsupported",
        "unlabeled_value",
        "missing_evidence",
        "invalid_anchor",
        "user_value",
        "bad_geometry",
    ],
)
def test_orientation_gate_needs_observed_headers_and_independent_typed_label_anchors(weakness):
    reading, _ = _partial_reading()
    assert supported_upright_maryland(reading)
    if weakness == "weak_title":
        reading.evidence[1].confidence = 0.7
    elif weakness == "inexact_header":
        reading.evidence[0].text = "MARYLANDER"
    elif weakness == "unsupported":
        reading.unsupported = True
    elif weakness == "unlabeled_value":
        reading.fields["street_address"].extraction_method = None
    elif weakness == "missing_evidence":
        reading.fields["license_number"].evidence_ids = ["absent-source"]
    elif weakness == "invalid_anchor":
        reading.fields["street_address"].value = "not a typed street"
    elif weakness == "user_value":
        reading.fields["license_number"].source = "user"
    else:
        reading.evidence[0].bbox = [[0, 0], [float("nan"), 0], [200, 24], [0, 24]]
    assert not supported_upright_maryland(reading)


@pytest.mark.parametrize("shared", ["all", "one"])
def test_a_second_anchor_cannot_reuse_identifier_evidence(shared):
    reading, _ = _partial_reading()
    assert supported_upright_maryland(reading)
    number_ids = reading.fields["license_number"].evidence_ids
    street = reading.fields["street_address"]
    street.evidence_ids = number_ids[:] if shared == "all" else street.evidence_ids + number_ids[:1]
    assert not supported_upright_maryland(reading)
