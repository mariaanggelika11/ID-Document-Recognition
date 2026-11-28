"""Renderer-derived oracle checks for mapping only; no model OCR is exercised."""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from app.schemas.models import Evidence, OCRResult
from app.services.document_reading import read_evidence
from app.validation.rules import validate_result


@pytest.fixture(scope="module")
def authored_name_cases(tmp_path_factory):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    spec = importlib.util.spec_from_file_location(
        "authored_name_renderer", scripts / "create_compound_name_fixtures.py"
    )
    renderer = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(scripts))
    try:
        spec.loader.exec_module(renderer)
    finally:
        sys.path.remove(str(scripts))
    directory = tmp_path_factory.mktemp("authored-name-reference")
    return directory, renderer.create(directory)


@pytest.mark.parametrize(
    "sample_id",
    [
        "compound-prefix",
        "apostrophe-boundary",
        "attribute-word-prefix",
        "compound-suffix",
        "unicode-boundary",
        "given-compound",
    ],
)
def test_all_authored_reference_fields_survive_mapping_and_final_validation(authored_name_cases, sample_id):
    directory, manifest = authored_name_cases
    sample = next(item for item in manifest["samples"] if item["id"] == sample_id)
    oracle = json.loads((directory / sample["diagnostics"]["oracle_path"]).read_text())
    assert oracle["annotation_status"] == "authored"
    evidence = [Evidence(**token, confidence=1.0) for token in oracle["tokens"]]
    reading = read_evidence(evidence, np.zeros((1000, 1600, 3), dtype=np.uint8), True)
    result = validate_result(
        OCRResult(
            request_id=sample_id,
            document_type=reading.kind,
            fields=reading.fields,
            evidence=evidence,
            issuing_jurisdiction=reading.jurisdiction,
            image={"width": 1600, "height": 1000},
            layout=reading.profile,
        )
    )
    assert result.document_type == sample["expected"]["document_type"]
    assert result.issuing_jurisdiction.code == sample["expected"]["issuing_jurisdiction"]
    assert {key: result.fields[key].value for key in sample["expected"]["fields"]} == sample["expected"]["fields"]
    assert result.requires_review  # Authored perfect-reading references do not calibrate acceptance.
