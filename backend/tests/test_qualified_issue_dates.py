"""Issue-event markers are labels, never rewritten date or name characters."""

import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from conftest import line


def extract(text, *, title="DRIVER LICENSE", identity="DL 00001234"):
    evidence = [line(title, y=10, id="title"), line(identity, y=50, id="identifier"), line(text, y=100, id="issue")]
    return extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))


@pytest.mark.parametrize(
    "text",
    [
        "ISS ORI 05/19/2023",
        "ISS DUP 05/06/2023",
        "ISSORI05/19/2023",
        "4a Iss ORI 05/19/2023",
        "4a Iss DUP 05/06/2023",
        "4aIssORI05/19/2023",
        "4aIssDUP 05/06/2023",
    ],
)
def test_exact_issue_label_qualifier_keeps_observed_date(text):
    expected = "05/19/2023" if "ORI" in text.upper() else "05/06/2023"
    result = extract(text)
    value = result["issue_date"]
    assert value.value == value.raw_value == expected
    assert value.confidence is None
    assert "issue" in value.evidence_ids
    assert all(result[key].value is None for key in ("date_of_birth", "expiration_date"))


@pytest.mark.parametrize(
    "text",
    [
        "ISS ORIGAMI 05/19/2023",
        "ISS DUPREE 05/19/2023",
        "ISS ORI 02/31/2023",
        "ISS ORI 05/19/2023 ALEX",
        "ISS RANDOM 05/19/2023",
        "ISS ORI 05/O6/2023",
        "4aIssDUPREE 05/06/2023",
        "14aIssORI05/19/2023",
        "4aEXP ORI 05/19/2023",
        "4bEXP DUP 05/19/2023",
        "SURNAME: ORI-SMITH",
        "GIVEN NAMES: DUPREE",
    ],
)
def test_unrelated_words_bad_dates_and_wrong_fields_do_not_supply_issue_date(text):
    result = extract(text)
    assert result["issue_date"].value is None


@pytest.mark.parametrize("qualifier", ["ORI", "DUP"])
def test_qualified_issue_label_can_anchor_a_separate_calendar_value(qualifier):
    evidence = [
        line("DRIVER LICENSE", y=10, id="title"),
        line("DL 00001234", y=50, id="identifier"),
        line("4a Iss" + qualifier, x=80, y=250, width=140, id="issue-label"),
        line("05/19/2023", x=80, y=286, width=210, id="issue-value"),
    ]
    fields = extract_fields(evidence, select_profile(Jurisdiction(code="VA"), evidence))
    assert fields["issue_date"].value == "05/19/2023"
    assert set(fields["issue_date"].evidence_ids) == {"issue-label", "issue-value"}


@pytest.mark.parametrize("text", ["4aIssORI05/19/2023", "4aIssDUP 05/06/2023"])
def test_fused_qualified_reference_requires_independent_license_context(text):
    assert extract(text, title="UNRESOLVED DOCUMENT")["issue_date"].value is None
    assert extract(text, identity="UNREADABLE")["issue_date"].value is None
