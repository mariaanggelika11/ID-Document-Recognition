"""Missing field evidence and captured text must remain distinct outcomes."""

import json

import numpy as np
import pytest
from conftest import line

from app.classification.jurisdictions import classify_jurisdiction
from app.extraction.spatial import document_kind
from app.schemas.models import OCRResult
from app.services.assessment import assess_extraction, flag_edge_values
from app.services.document_reading import read_evidence
from app.services.model_consensus import merge_model_readings
from app.validation.rules import validate_result


def test_assessment_reports_unmapped_date_and_unresolved_label_without_exposing_recognized_values():
    evidence = [
        line("California", y=15, id="issuer"),
        line("DRIVERLICENSE", y=45, id="title"),
        line("DOB", y=100, id="birth-label", width=70),
        line("PRIVATE UNREADABLE TEXT", y=135, id="not-date"),
        line("04/30/2034", x=500, y=450, id="unlabeled-date"),
    ]
    reading = read_evidence(evidence, np.zeros((600, 900, 3), np.uint8), False)
    result = validate_result(
        OCRResult(
            request_id="assessment",
            fields=reading.fields,
            evidence=evidence,
            document_type=reading.kind,
            image={"width": 900, "height": 600},
            quality={"warnings": []},
        )
    )
    assessment = assess_extraction(result, reading.coverage)
    assert assessment["fields"]["date_of_birth"]["state"] == "label_seen_value_unresolved"
    assert assessment["fields"]["expiration_date"]["state"] == "date_text_seen_without_field_association"
    assert assessment["fields"]["last_name"]["state"] == "no_supported_field_evidence"
    assert assessment["not_read_does_not_mean_absent"] is True
    assert "PRIVATE UNREADABLE TEXT" not in json.dumps(assessment)
    assert "04/30/2034" not in json.dumps(assessment)


def test_fused_license_title_is_supported_and_bare_header_digits_are_not_an_identifier():
    evidence = [line("California", y=15), line("DRIVERLICENSE", y=50), line("DL 02", y=100)]
    assert document_kind(evidence) == "US_DRIVER_LICENSE"
    assert classify_jurisdiction(evidence, 600).code == "CA"
    reading = read_evidence(evidence, np.zeros((600, 900, 3), np.uint8), False)
    assert reading.fields["license_number"].value is None
    strong = read_evidence([line("LICENSE NUMBER AB 1")], np.zeros((600, 900, 3), np.uint8), False)
    assert strong.fields["license_number"].value == "AB 1"


def test_partial_name_at_photo_edge_remains_raw_and_requires_recapture_without_inventing_remainder():
    evidence = [
        line("California", y=15, id="issuer"),
        line("DRIVER LICENSE", y=50, id="title"),
        line("FN AN", x=860, y=140, width=40, id="partial-name"),
    ]
    reading = read_evidence(evidence, np.zeros((600, 900, 3), np.uint8), False)
    result = OCRResult(
        request_id="partial",
        fields=reading.fields,
        evidence=evidence,
        document_type=reading.kind,
        image={"width": 900, "height": 600},
        quality={"warnings": []},
    )
    result = validate_result(flag_edge_values(result))
    assert result.fields["first_name"].value == result.fields["first_name"].raw_value == "AN"
    assert result.fields["first_name"].status == "needs_review"
    assert any(warning.code == "TEXT_AT_IMAGE_EDGE" and warning.field == "first_name" for warning in result.warnings)
    assert assess_extraction(result, reading.coverage)["recapture_recommended"] is True


@pytest.mark.parametrize(
    "key,label,value,normalized",
    [
        ("sex", "SEX", "M", "M"),
        ("height", "HEIGHT", '5-10"', "5'10\""),
        ("weight", "WEIGHT", "180", "180"),
    ],
)
def test_secondary_recognizer_can_fill_visible_typed_physical_attribute(key, label, value, normalized):
    common = [line("California", y=15, id="issuer"), line("DRIVER LICENSE", y=50, id="title")]
    primary = read_evidence(common + [line(label, y=300, id="attribute")], np.zeros((600, 900, 3), np.uint8), False)
    alternate = read_evidence(
        common + [line(label + " " + value, y=300, id="attribute")], np.zeros((600, 900, 3), np.uint8), False
    )
    assert primary.fields[key].value is None
    merged, events = merge_model_readings(primary, alternate)
    result = validate_result(
        OCRResult(
            request_id="physical",
            fields=merged.fields,
            evidence=merged.evidence,
            document_type=merged.kind,
            image={"width": 900, "height": 600},
        )
    )
    assert result.fields[key].value == normalized
    assert result.fields[key].status == "needs_review"
    assert result.fields[key].normalization["model_consensus"]["status"] == "recovered_missing_labeled_field"
    assert any(event["field"] == key and event["accepted"] for event in events)
