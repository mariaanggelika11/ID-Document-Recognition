"""Maryland row fallback completes observed text without inventing identity data."""

import numpy as np
import pytest
from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction
from app.services.document_reading import read_evidence
from conftest import line

GIVEN = ("ANA", "MARÍA", "ELENA", "LUZ", "ISABEL")
FAMILY = ("DE", "LA", "CRUZ", "SANTOS", "MORALES")
METHOD = "maryland_row_fallback"


def word_row(words, *, y, identifier, x=420):
    result = []
    for index, word in enumerate(words):
        width = max(25, len(word) * 12)
        result.append(line(word, x=x, y=y, width=width, id=f"{identifier}-{index}"))
        x += width + 8
    return result


def card(*, issuer="MARYLAND", title="DRIVER LICENSE", given=GIVEN, family=FAMILY):
    return [
        line(issuer, x=60, y=20, width=320, id="issuer"),
        line(title, x=60, y=55, width=320, id="title"),
        line("Customer identifier", x=420, y=110, width=240, id="number-label"),
        line("Q-004-731-095-117", x=420, y=142, width=310, id="number"),
        line("Family name", x=420, y=210, width=160, id="family-label"),
        *word_row(family, y=244, identifier="family"),
        line("Given names", x=420, y=290, width=160, id="given-label"),
        *word_row(given, y=324, identifier="given"),
    ]


def extract(items, *, scale=1, dx=0, dy=0):
    evidence = [item.model_copy(deep=True) for item in items]
    for item in evidence:
        item.bbox = [[x * scale + dx, y * scale + dy] for x, y in item.bbox]
    trace = {}
    result = extract_fields(
        evidence,
        select_profile(Jurisdiction(), evidence),
        trace=trace,
        image_size=(1600 * scale + dx, 720 * scale + dy),
    )
    return result, trace


@pytest.mark.parametrize("scale,dx,dy", [(0.55, 0, 0), (1, 17, 23), (1.7, 43, 9)])
@pytest.mark.parametrize("key,words,prefix", [("given_names", GIVEN, "given"), ("last_name", FAMILY, "family")])
def test_complete_name_row_uses_every_observed_word_at_different_scales(key, words, prefix, scale, dx, dy):
    fields, _ = extract(card(), scale=scale, dx=dx, dy=dy)
    value = fields[key]
    assert value.value == value.raw_value == " ".join(words)
    assert value.extraction_method == METHOD
    assert set(value.evidence_ids) == {f"{prefix}-{index}" for index in range(len(words))} | {f"{prefix}-label"}
    assert value.confidence is None
    assert fields["license_number"].value == "Q-004-731-095-117"
    assert fields["first_name"].value is None and fields["middle_name"].value is None


@pytest.mark.parametrize(
    "scope", ["different_issuer", "no_issuer", "address_only", "ambiguous_headers", "faint_header"]
)
def test_row_fallback_requires_a_confident_independent_maryland_header(scope):
    items = card()
    if scope == "different_issuer":
        items[0].text = "VIRGINIA"
    elif scope in {"no_issuer", "address_only"}:
        items[0].text = "EXAMPLE CREDENTIAL"
        if scope == "address_only":
            items.extend(
                [
                    line("Address", x=420, y=390, width=110, id="address-label"),
                    line("840 EXAMPLE WAY", x=420, y=425, width=260, id="street"),
                    line("HARBOR CITY MD 21230", x=420, y=460, width=340, id="locality"),
                ]
            )
    elif scope == "ambiguous_headers":
        items.append(line("VIRGINIA", x=420, y=20, width=300, id="other-issuer"))
    else:
        items[0].confidence = 0.3
    fields, trace = extract(items)
    assert fields["given_names"].value != " ".join(GIVEN)
    assert all(candidate["method"] != METHOD for candidate in trace["candidates"])


@pytest.mark.parametrize("title", ["IDENTIFICATION CARD", "NON-DRIVER ID", "UNITED STATES PASSPORT"])
def test_excluded_document_type_never_uses_maryland_row_fallback(title):
    items = card(title=title)
    _, trace = extract(items)
    assert all(candidate["method"] != METHOD for candidate in trace["candidates"])
    reading = read_evidence(items, np.zeros((720, 1600, 3), dtype=np.uint8), False)
    assert reading.unsupported
    assert all(value.value is None for value in reading.fields.values())


def test_existing_strong_different_name_cannot_be_replaced_by_row_completion():
    items = card()
    items.append(line("GIVEN NAMES: DIFFERENT PRESERVED", x=420, y=600, width=520, id="existing-given"))
    fields, _ = extract(items)
    assert fields["given_names"].value == "DIFFERENT PRESERVED"
    assert "existing-given" in fields["given_names"].evidence_ids
    assert fields["given_names"].status == "needs_review"


@pytest.mark.parametrize("label", ["Name", "Given"])
def test_generic_or_truncated_name_label_does_not_assign_a_given_name_by_position(label):
    items = card()
    next(item for item in items if item.id == "given-label").text = label
    fields, _ = extract(items)
    assert fields["given_names"].value is None


def test_complete_name_row_cannot_skip_an_intervening_document_legend():
    items = card()
    for item in items:
        if item.id.startswith("given-") and item.id != "given-label":
            item.bbox = [[x, y + 34] for x, y in item.bbox]
    items.append(line("ORGAN DONOR", x=420, y=324, width=170, id="intervening-legend"))
    fields, _ = extract(items)
    assert fields["given_names"].value != " ".join(GIVEN)
    assert "intervening-legend" not in fields["given_names"].evidence_ids


def test_unlabeled_ghost_date_cannot_fill_an_empty_birth_date_column():
    items = card()
    items.extend(
        [
            line("09/19/1982", x=1250, y=140, width=140, id="ghost-date"),
            line("Date of birth", x=420, y=500, width=165, id="dob-label"),
            line("Sex", x=650, y=500, width=50, id="sex-label"),
            line("F", x=650, y=534, width=25, id="sex"),
            line("Date of exp", x=1000, y=500, width=150, id="exp-label"),
            line("08/14/2037", x=1000, y=534, width=150, id="expiry"),
        ]
    )
    fields, _ = extract(items)
    assert fields["date_of_birth"].value is None
    assert fields["expiration_date"].value == "08/14/2037"
    assert fields["sex"].value == "F"
    assert all("ghost-date" not in value.evidence_ids for value in fields.values())


def test_names_do_not_absorb_a_same_row_neighboring_document_legend():
    items = card()
    right_edge = max(point[0] for item in items if item.id.startswith("given-") for point in item.bbox)
    items.append(line("ORGAN DONOR", x=right_edge + 10, y=324, width=170, id="donor"))
    fields, _ = extract(items)
    assert "ORGAN DONOR" not in (fields["given_names"].value or "")
    assert "donor" not in fields["given_names"].evidence_ids


def test_maryland_issuer_does_not_supply_a_missing_address_state():
    items = card()
    items.extend(
        [
            line("Address", x=420, y=390, width=110, id="address-label"),
            line("840 EXAMPLE WAY", x=420, y=425, width=260, id="street"),
            line("HARBOR CITY 21230", x=420, y=460, width=340, id="locality"),
        ]
    )
    fields, _ = extract(items)
    assert fields["state"].value is None
    assert fields["city"].value == "HARBOR CITY"
    assert fields["zip_code"].value == "21230"


def test_address_state_is_read_from_the_document_even_when_different_from_issuer():
    items = card()
    items.extend(
        [
            line("Address", x=420, y=390, width=110, id="address-label"),
            line("840 EXAMPLE WAY", x=420, y=425, width=260, id="street"),
            line("HARBOR CITY VA 00123-0045", x=420, y=460, width=410, id="locality"),
        ]
    )
    fields, _ = extract(items)
    assert fields["city"].value == "HARBOR CITY"
    assert fields["state"].value == "VA"
    assert fields["zip_code"].value == "00123-0045"
