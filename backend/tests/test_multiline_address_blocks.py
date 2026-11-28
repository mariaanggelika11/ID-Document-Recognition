"""Multiline addresses require observed text, contiguous rows and field barriers."""

import importlib.util
import json
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, FieldResult, Jurisdiction, OCRResult
from app.services.document_reading import read_evidence
from app.services.model_consensus import merge_model_readings
from app.services.prior_readings import retain_prior_readings
from app.validation.rules import validate_result
from conftest import line


def result(rows, *, scale=1, x=50, issuer="CA"):
    evidence = [line("DRIVER LICENSE", x=x, y=20, id="title"), line("Address", x=x, y=90, width=100, id="label")]
    for index, text in enumerate(rows):
        evidence.append(line(text, x=x, y=125 + index * 34, width=max(50, len(text) * 11), id=f"address-{index}"))
    for item in evidence:
        item.bbox = [[px * scale, py * scale] for px, py in item.bbox]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code=issuer), evidence))
    return validate_result(
        OCRResult(
            request_id="multiline",
            document_type="US_DRIVER_LICENSE",
            fields=fields,
            issuing_jurisdiction=Jurisdiction(code=issuer),
            image={"width": 1600, "height": 1100},
        )
    )


@pytest.mark.parametrize("scale", [0.6, 1, 1.7])
@pytest.mark.parametrize("unit", ["APT 4B", "UNIT 00004", "SUITE 005", "STE. 006", "# 007", "APT4B"])
def test_unit_designator_and_digits_are_preserved_in_its_observed_line(unit, scale):
    output = result(["001 NORTH EXAMPLE RD", unit, "NEW YORK NY 00123-0004"], scale=scale)
    assert output.fields["street_address"].value == "001 NORTH EXAMPLE RD"
    assert output.fields["address_line_2"].value == output.fields["address_line_2"].raw_value == unit
    assert output.fields["address_line_2"].extraction_method == "address_unit_line"
    assert output.fields["city"].value == "NEW YORK"
    assert output.fields["state"].value == "NY" and output.issuing_jurisdiction.code == "CA"
    assert output.fields["zip_code"].value == "00123-0004"
    assert "address-1" in output.fields["address_line_2"].evidence_ids
    assert output.requires_review and output.fields["address_line_2"].confidence is None


def test_wrapped_street_is_completed_only_until_its_suffix():
    output = result(["123 LONG", "EXAMPLE ROAD", "SUITE 005", "LOS ALTOS CA 94022-0042"])
    assert output.fields["street_address"].value == "123 LONG EXAMPLE ROAD"
    assert output.fields["street_address"].extraction_method == "address_street_continuation"
    assert set(output.fields["street_address"].evidence_ids) == {"label", "address-0", "address-1"}
    assert output.fields["address_line_2"].value == "SUITE 005"
    assert output.fields["city"].value == "LOS ALTOS"
    assert output.fields["zip_code"].value == "94022-0042"


@pytest.mark.parametrize("box", ["P.O. BOX 00127", "PO BOX 00127", "POBOX 00127"])
def test_po_box_and_leading_zero_zip_keep_exact_source_characters(box):
    output = result([box, "AGAWAM MA 01001"])
    assert output.fields["street_address"].value == box
    assert output.fields["state"].value == "MA"
    assert output.fields["zip_code"].value == "01001"


def test_missing_state_is_not_invented_from_issuer_or_city_suffix():
    output = result(["123 EXAMPLE ROAD", "UNIT 04", "BOSTON 02108"])
    assert output.fields["city"].value == "BOSTON"
    assert output.fields["zip_code"].value == "02108"
    assert output.fields["state"].value is None


@pytest.mark.parametrize(
    "barrier",
    ["ORGAN DONOR", "SIGNATURE", "Given names: ALEX JO", "DOB 04/13/1988", "EXP 05/17/2037", "SEX F", "EXAMPLE PERSON"],
)
def test_other_fields_and_untyped_text_stop_address_continuation(barrier):
    output = result(["123 EXAMPLE ROAD", barrier, "SEATTLE WA 98104"])
    assert output.fields["street_address"].value == "123 EXAMPLE ROAD"
    assert all(output.fields[key].value is None for key in ("city", "state", "zip_code"))
    assert output.fields["address_line_2"].value is None


def test_completed_street_does_not_append_neighbor_name_or_another_road_line():
    output = result(["123 EXAMPLE ROAD", "SMITH STREET", "SEATTLE WA 98104"])
    assert output.fields["street_address"].value == "123 EXAMPLE ROAD"
    assert output.fields["city"].value is None


def test_locality_in_adjacent_column_cannot_complete_the_address():
    evidence = [
        line("Address", x=40, y=100, width=100, id="label"),
        line("123 EXAMPLE ROAD", x=40, y=135, width=220, id="street"),
        line("SEATTLE WA 98104", x=410, y=170, width=220, id="neighbor"),
    ]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code="CA"), evidence))
    assert fields["street_address"].value == "123 EXAMPLE ROAD"
    assert all(fields[key].value is None for key in ("city", "state", "zip_code"))


def test_a_document_legend_on_the_same_row_never_extends_the_street():
    evidence = [
        line("Address", x=40, y=90, width=100, id="label"),
        line("123 EXAMPLE RD", x=40, y=125, width=200, id="street"),
        line("ORGAN DONOR", x=250, y=125, width=145, id="legend"),
        line("SEATTLE WA 98104", x=40, y=160, width=250, id="city"),
    ]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code="CA"), evidence))
    assert fields["street_address"].value == "123 EXAMPLE RD"
    assert "legend" not in fields["street_address"].evidence_ids


def _reading_with_unit():
    evidence = [
        line("Colorado", y=10, id="issuer"),
        line("DRIVER LICENSE", y=45, id="title"),
        line("DL 00002831", y=85, id="dl"),
        line("Address", y=140, width=100, id="label"),
        line("123 LONG", y=175, width=120, id="street-1"),
        line("EXAMPLE ROAD", y=209, width=160, id="street-2"),
        line("SUITE 005", y=243, width=120, id="unit"),
        line("LOS ALTOS CA 94022-0042", y=277, width=300, id="city"),
    ]
    return read_evidence(evidence, np.zeros((1100, 1600, 3), np.uint8), True)


@pytest.mark.parametrize("field", ["street_address", "address_line_2"])
def test_multiline_values_remain_available_in_model_and_prior_recovery(field):
    alternate = _reading_with_unit()
    primary = deepcopy(alternate)
    primary.fields[field] = FieldResult()
    merged, events = merge_model_readings(primary, alternate)
    assert merged.fields[field].value == alternate.fields[field].value
    assert any(event.get("field") == field and event["accepted"] for event in events)
    retained, events = retain_prior_readings(primary, np.eye(3), (1600, 1100), [(alternate, np.eye(3))])
    assert retained.fields[field].value == alternate.fields[field].value
    assert any(event.get("field") == field and event["accepted"] for event in events)


@pytest.fixture(scope="module")
def address_reference(tmp_path_factory):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    spec = importlib.util.spec_from_file_location(
        "authored_address_renderer", scripts / "create_multiline_address_fixtures.py"
    )
    renderer = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(scripts))
    try:
        spec.loader.exec_module(renderer)
    finally:
        sys.path.remove(str(scripts))
    directory = tmp_path_factory.mktemp("authored-address-reference")
    return directory, renderer.create(directory)


@pytest.mark.parametrize(
    "sample_id", ["leading-zero-unit", "wrapped-street-suite", "po-box", "fused-po-box", "missing-state", "inline-unit"]
)
def test_authored_development_oracles_cover_all_printed_target_fields(address_reference, sample_id):
    directory, manifest = address_reference
    sample = next(item for item in manifest["samples"] if item["id"] == sample_id)
    oracle = json.loads((directory / sample["diagnostics"]["oracle_path"]).read_text())
    assert oracle["annotation_status"] == "authored" and oracle["reviewers"] == []
    evidence = [Evidence(**token, confidence=1.0) for token in oracle["tokens"]]
    reading = read_evidence(evidence, np.zeros((1100, 1600, 3), np.uint8), True)
    output = validate_result(
        OCRResult(
            request_id=sample_id,
            document_type=reading.kind,
            fields=reading.fields,
            evidence=evidence,
            issuing_jurisdiction=reading.jurisdiction,
            layout=reading.profile,
            image={"width": 1600, "height": 1100},
        )
    )
    assert {key: output.fields[key].value for key in sample["expected"]["fields"]} == sample["expected"]["fields"]
    assert output.requires_review
