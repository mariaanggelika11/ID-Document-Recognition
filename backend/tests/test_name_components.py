"""Name components require two independently labeled observed strings."""

from copy import deepcopy

import numpy as np
import pytest
from app.extraction.name_components import reconcile_name_components
from app.main import create_app
from app.schemas.models import FieldResult
from app.services.document_reading import read_evidence
from app.services.model_consensus import merge_model_readings
from app.services.prior_readings import retain_prior_readings
from app.services.recognition import RecognitionService
from app.validation.critical import critical_field_keys, critical_slot_count
from app.validation.rules import apply_corrections
from conftest import FixtureEngine, line
from fastapi.testclient import TestClient


def reading(full="AMINA NOOR HART", family="HART", *, given=None):
    evidence = [
        line("Virginia", y=10, id="issuer"),
        line("DRIVER LICENSE", y=45, id="title"),
        line("DL N00993344", y=90, id="number"),
        line("FULL NAME: " + full, y=140, width=700, id="full"),
        line("LAST NAME: " + family, y=205, width=600, id="family"),
        line("DOB 05/12/1987", y=300, id="birth"),
        line("EXP 05/12/2035", y=350, id="expiry"),
    ]
    if given:
        evidence.append(line("GIVEN NAMES: " + given, y=250, width=600, id="given"))
    return read_evidence(evidence, np.zeros((600, 1000, 3), np.uint8), True)


@pytest.mark.parametrize(
    "full,family,given",
    [
        ("AMINA NOOR HART", "HART", "AMINA NOOR"),
        ("HART, AMINA NOOR", "HART", "AMINA NOOR"),
        ("DE LA CRUZ ELENA ROSE", "DE LA CRUZ", "ELENA ROSE"),
        ("ELENA ROSE DE LA CRUZ", "DE LA CRUZ", "ELENA ROSE"),
        ("ZOË ANNE-MARIE O’NEILL", "O'NEILL", "ZOË ANNE-MARIE"),
        ("GARCÍA-LÓPEZ, JOSÉ LUIS", "GARCÍA-LÓPEZ", "JOSÉ LUIS"),
        ("Lee, Kai", "LEE", "Kai"),
    ],
)
def test_independent_family_boundary_recovers_unsplit_given_names(full, family, given):
    result = reading(full, family)
    field = result.fields["given_names"]
    assert field.value == field.raw_value == given
    assert field.status == "needs_review" and field.confidence is None
    assert field.extraction_method == "full_name_family_boundary"
    assert result.fields["full_name"].value == full
    assert result.fields["first_name"].value is None and result.fields["middle_name"].value is None
    assert {"full", "family"}.issubset(field.evidence_ids)
    assert field.normalization["name_components"]["original_full_name"] == full
    assert field.normalization["name_components"]["first_middle_split"] is False
    assert result.coverage["given_names"]["recovered_from_full_name"]
    assert "AMINA" not in str(result.trace["name_components"])


@pytest.mark.parametrize(
    "full,family",
    [
        ("HARTWELL ELLA", "HART"),  # A surname substring is not a word boundary.
        ("AMINA HART NOOR", "HART"),  # Middle-position text has no clear order.
        ("HART AMINA HART", "HART"),  # Two different boundary interpretations.
        ("HART, AMINA, JR", "HART"),
        ("HART JR", "HART"),
        ("HART 123 MAIN ST", "HART"),
        ("ELENA GARCIA", "GARCÍA"),  # Different letters cannot be silently repaired.
    ],
)
def test_ambiguous_or_untyped_remainders_do_not_become_given_names(full, family):
    result = reading(full, family)
    assert result.fields["given_names"].value is None


def test_labeled_given_names_are_never_overwritten_by_another_representation():
    result = reading(given="AMINA")
    assert result.fields["given_names"].value == "AMINA"
    assert result.fields["given_names"].extraction_method == "inline"


@pytest.mark.parametrize("change", ["missing_evidence", "user_cleared", "conflict", "photo_edge", "unknown_document"])
def test_unsupported_sources_and_user_choices_prevent_recovery(change):
    result = reading()
    result.fields["given_names"] = FieldResult()
    kind = "US_DRIVER_LICENSE"
    if change == "missing_evidence":
        result.fields["last_name"].evidence_ids = ["not-observed"]
    elif change == "user_cleared":
        result.fields["given_names"].source = "user"
    elif change == "conflict":
        result.fields["full_name"].normalization["model_consensus"] = {"status": "models_disagree"}
    elif change == "photo_edge":
        result.fields["last_name"].normalization["source_edge_contact"] = True
    else:
        kind = "UNKNOWN"
    reconcile_name_components(result.fields, result.evidence, document_type=kind)
    assert result.fields["given_names"].value is None


def test_full_name_containing_only_the_known_family_name_remains_incomplete():
    result = reading(full="HART")
    assert result.fields["given_names"].value is None
    assert "first_name" in critical_field_keys(result.fields)
    assert "full_name" not in critical_field_keys(result.fields)
    assert critical_slot_count(result.fields) == 4


def test_inline_full_name_does_not_absorb_a_separate_unlabeled_caption():
    result = reading()
    evidence = [item for item in result.evidence if item.id != "family"]
    evidence.append(line("SYNTHETIC DATA ONLY", y=205, width=350, id="caption"))
    reread = read_evidence(evidence, np.zeros((600, 1000, 3), np.uint8), True)
    assert reread.fields["full_name"].value == "AMINA NOOR HART"
    assert reread.fields["given_names"].value is None
    assert reread.fields["last_name"].value is None


def test_signed_api_response_and_user_corrections_keep_full_name_provenance(settings, auth, image_bytes):
    result = reading()
    with TestClient(create_app(settings, FixtureEngine(deepcopy(result.evidence)))) as client:
        response = client.post(
            "/api/v1/ocr/driver-license/front",
            headers=auth,
            files={"file": ("synthetic.png", image_bytes, "image/png")},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["fields"]["given_names"]["value"] == "AMINA NOOR"
        assert body["fields"]["full_name"]["value"] == "AMINA NOOR HART"
        assert body["processing"]["name_mapping"][0]["accepted"]
        assert "given_names" in body["validation"]["critical_fields"]
        corrected = client.post(
            "/api/v1/ocr/review",
            headers=auth,
            json={"result": body, "corrections": {"given_names": "AMINA NOOR REVIEWED"}},
        )
        assert corrected.status_code == 200
        fields = corrected.json()["fields"]
        assert fields["given_names"]["source"] == "user"
        assert fields["given_names"]["raw_value"] == "AMINA NOOR"
        assert fields["full_name"]["value"] == "AMINA NOOR HART"


def test_editing_a_source_name_requires_review_of_the_old_mapped_component(settings, image_bytes):
    result = RecognitionService(settings, FixtureEngine(reading().evidence)).recognize(
        image_bytes, "image/png", "dependency"
    )
    corrected = apply_corrections(result, {"full_name": "ELENA ROSE HART"})
    assert corrected.fields["given_names"].value == "AMINA NOOR"
    assert corrected.fields["given_names"].normalization["name_components"]["source_fields_changed"]
    assert "NAME_COMPONENTS_CHANGED" in {warning.code for warning in corrected.warnings}
    reviewed = apply_corrections(corrected, {"given_names": "ELENA ROSE"})
    assert reviewed.fields["given_names"].source == "user"
    assert "NAME_COMPONENTS_CHANGED" not in {warning.code for warning in reviewed.warnings}


def test_model_and_prior_reading_mapping_cannot_replace_full_name_characters():
    original = reading()
    primary = read_evidence(
        [item for item in original.evidence if item.id != "family"], np.zeros((600, 1000, 3), np.uint8), True
    )
    alternate = reading(full="AMINA NUOR HART")
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields["full_name"].value == "AMINA NOOR HART"
    assert merged.fields["given_names"].value is None
    assert any(event["reason"] == "mapped_name_conflicts_with_primary_full_name" for event in events)
    retained, events = retain_prior_readings(primary, np.eye(3), (1000, 600), [(alternate, np.eye(3))])
    assert retained.fields["given_names"].value is None
    assert any(event["reason"] == "mapped_name_conflicts_with_current_full_name" for event in events)
