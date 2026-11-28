"""Only matching standard date refs may tolerate a dropped label gap."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line


def extract(text, *, title="DRIVER LICENSE", identity="DL 00001234"):
    evidence = [line(title, y=10, id="title"), line(identity, y=50, id="identity"), line(text, y=100, id="date")]
    return extract_fields(evidence, select_profile(Jurisdiction(code="CA"), evidence))


@pytest.mark.parametrize(
    "text,key,value",
    [
        ("3DOB 01/05/1987", "date_of_birth", "01/05/1987"),
        ("3DATE OF BIRTH 01/05/1987", "date_of_birth", "01/05/1987"),
        ("4bEXP 01/05/2037", "expiration_date", "01/05/2037"),
        ("4bEXP01/05/2037", "expiration_date", "01/05/2037"),
        ("4aISS 05/06/2023", "issue_date", "05/06/2023"),
    ],
)
def test_matching_explicit_alias_and_typed_value_keep_observed_calendar_characters(text, key, value):
    fields = extract(text)
    assert fields[key].value == fields[key].raw_value == value
    assert "date" in fields[key].evidence_ids
    assert fields[key].confidence is None


@pytest.mark.parametrize(
    "text",
    [
        "13DOB 01/05/1987",
        "4bEXPORT 01/05/2037",
        "3DOBBY 01/05/1987",
        "3EXP 01/05/2037",
        "4aDOB 01/05/1987",
        "4cEXP 01/05/2037",
        "4bEXP 02/31/2037",
        "3DOB 01/O5/1987",
        "3DOB 01/05/1987 ALEX",
        "123 EXAMPLE RD",
        "4001 EXAMPLE ST",
        "2AMINA",
        "1EXAMPLE",
        "4d00001234",
    ],
)
def test_ordinary_numbers_mismatched_refs_invalid_dates_and_name_values_are_not_rewritten(text):
    fields = extract(text)
    assert all(fields[key].value is None for key in ("date_of_birth", "issue_date", "expiration_date"))
    assert fields["given_names"].value is None and fields["last_name"].value is None


@pytest.mark.parametrize(
    "title,identity",
    [("IDENTIFICATION CARD", "DL 00001234"), ("UNRESOLVED DOCUMENT", "DL 00001234"), ("DRIVER LICENSE", "UNREADABLE")],
)
def test_fused_reference_alone_does_not_establish_scope_or_independent_typed_context(title, identity):
    fields = extract("3DOB 01/05/1987", title=title, identity=identity)
    assert fields["date_of_birth"].value is None
