"""Read matching explicit attribute names after printed reference numbers."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, Jurisdiction
from conftest import line


def extract(label, value=None, title="DRIVER LICENSE", identity="DL T00001234"):
    evidence = [line(title, y=10), line(identity, y=60), line(label, x=80, y=150, width=190, id="label")]
    if value is not None:
        evidence.append(line(value, x=90, y=180, width=180, id="value"))
    return extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))


@pytest.mark.parametrize(
    "label,value,key",
    [
        ("16Height", "6'-00", "height"),
        ("17Weight", "180", "weight"),
        ("18Eyes", "BRO", "eye_color"),
        ("19Hair", "BRN", "hair_color"),
        ("5DD", "0000812345", "document_discriminator"),
    ],
)
def test_matching_number_and_exact_attribute_label_anchor_observed_value(label, value, key):
    result = extract(label, value)
    assert result[key].value == result[key].raw_value == value
    assert set(result[key].evidence_ids) == {"label", "value"}


@pytest.mark.parametrize(
    "text,expected", [("5DD71930482", "71930482"), ("5DD0000812345", "0000812345"), ("5 DD 00O1I5B8", "00O1I5B8")]
)
def test_dd_keeps_leading_zero_and_identifier_characters(text, expected):
    assert extract(text)["document_discriminator"].value == expected


@pytest.mark.parametrize(
    "label,key",
    [
        ("17Height", "height"),
        ("16Weight", "weight"),
        ("19Eyes", "eye_color"),
        ("18Hair", "hair_color"),
        ("6DD0000812345", "document_discriminator"),
        ("16HEIGHTROAD", "height"),
        ("16 HEIGHT ROAD", "height"),
        ("116Height", "height"),
        ("5DDALICE", "document_discriminator"),
        ("5DD 01/05/2030", "document_discriminator"),
        ("5DD0000812345 ALEX", "document_discriminator"),
    ],
)
def test_wrong_references_words_and_untyped_values_do_not_supply_attributes(label, key):
    assert extract(label)[key].value is None


@pytest.mark.parametrize(
    "title,identity",
    [("UNKNOWN", "DL T00001234"), ("DRIVER LICENSE", "UNREADABLE"), ("IDENTIFICATION CARD", "DL T00001234")],
)
def test_numbered_attribute_does_not_establish_driver_license_scope(title, identity):
    result = extract("5DD0000812345", title=title, identity=identity)
    assert result["document_discriminator"].value is None


def test_visible_height_bbox_overlap_does_not_lose_typed_inches():
    evidence = [
        line("DRIVER LICENSE", y=10),
        line("DL T00001234", y=60),
        Evidence(id="label", text="16Height", confidence=0.99, bbox=[[417, 560], [508, 560], [508, 588], [417, 588]]),
        Evidence(id="value", text="6'-00", confidence=0.96, bbox=[[444, 582], [520, 582], [520, 611], [444, 611]]),
    ]
    result = extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))
    assert result["height"].value == "6'-00"
