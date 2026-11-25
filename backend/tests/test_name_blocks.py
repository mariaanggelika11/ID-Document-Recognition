"""Synthetic names/geometry for stacked name blocks; no image-specific values."""

import math

import pytest
from conftest import line

from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction


def extract(evidence, trace=None):
    profile = select_profile(Jurisdiction(), evidence, 1200, 800)
    return extract_fields(evidence, profile, trace=trace, image_size=(1200, 800))


def context():
    return [line("DRIVER LICENSE", x=200, y=20, width=300, id="title"),
            line("DOB 03/11/1986", x=200, y=400, width=300, id="birth")]


def stacked(label="1,2 Name", family="HART", given="AMINA NOOR"):
    return context() + [line(label, x=185, y=110, width=90, id="name-label"),
                        line(family, x=200, y=136, width=180, id="family"),
                        line(given, x=200, y=164, width=270, id="given"),
                        line("8 Address", x=185, y=215, width=130, id="address-label"),
                        line("123 EXAMPLE ST", x=200, y=245, width=260, id="street")]


@pytest.mark.parametrize("label", ["1,2 Name", "1.2Name", "1 / 2 NAME", "1 & 2 Name", "1-2 Name"])
def test_joint_numbered_name_label_reads_two_rows_without_splitting_given_names(label):
    fields = extract(stacked(label))
    assert fields["last_name"].value == "HART"
    assert fields["given_names"].value == "AMINA NOOR"
    assert fields["first_name"].value is None
    assert fields["middle_name"].value is None
    assert fields["full_name"].value is None
    assert fields["given_names"].extraction_method == "numbered_name_block"
    assert {"name-label", "family"}.issubset(fields["last_name"].evidence_ids)
    assert {"name-label", "given"}.issubset(fields["given_names"].evidence_ids)
    assert fields["street_address"].value == "123 EXAMPLE ST"


@pytest.mark.parametrize("scale,dx,dy,angle", [(1, 0, 0, 0), (.5, 40, 25, 0), (1.3, 50, 80, 7)])
def test_stacked_name_rule_follows_observed_labels_not_state_or_pixel_coordinates(scale, dx, dy, angle):
    evidence = stacked(family="DE LA CRUZ", given="ELENA ROSE")
    cosine, sine = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    for item in evidence:
        item.bbox = [[(cosine * x - sine * y) * scale + dx, (sine * x + cosine * y) * scale + dy] for x, y in item.bbox]
    fields = extract(evidence)
    assert fields["last_name"].value == "DE LA CRUZ"
    assert fields["given_names"].value == "ELENA ROSE"


def test_fragmented_given_name_row_keeps_every_word_and_unicode():
    evidence = [item for item in stacked(family="O’NEILL") if item.id != "given"]
    evidence += [line("ZOË", x=200, y=164, width=55, id="given-one"),
                 line("ANNE-MARIE", x=265, y=164, width=170, id="given-two")]
    fields = extract(evidence)
    assert fields["given_names"].value == "ZOË ANNE-MARIE"
    assert {"given-one", "given-two"}.issubset(fields["given_names"].evidence_ids)


def test_reverse_printed_reference_order_is_preserved():
    fields = extract(stacked("2,1 Name", family="AMINA NOOR", given="HART"))
    assert fields["given_names"].value == "AMINA NOOR"
    assert fields["last_name"].value == "HART"


def test_combined_reference_and_first_value_can_share_an_ocr_box():
    evidence = [item for item in stacked() if item.id not in {"name-label", "family"}]
    evidence.append(line("1,2 NAME HART", x=185, y=136, width=210, id="inline-family"))
    fields = extract(evidence)
    assert fields["last_name"].value == "HART"
    assert fields["given_names"].value == "AMINA NOOR"


def test_plain_name_label_preserves_the_complete_two_line_sequence_as_full_name():
    fields = extract(stacked("Name"))
    assert fields["full_name"].value == "HART AMINA NOOR"
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


def test_wrapped_three_line_name_remains_complete_without_guessing_component_boundaries():
    evidence = stacked(family="DE LA", given="CRUZ")
    evidence.append(line("ELENA ROSE", x=200, y=192, width=220, id="wrapped-third"))
    fields = extract(evidence)
    assert fields["full_name"].value == "DE LA CRUZ ELENA ROSE"
    assert fields["full_name"].status == "needs_review"
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


@pytest.mark.parametrize("title", [None, "SHOPPING LIST", "DRIVER LICENSE"])
def test_combined_numbers_without_typed_license_context_do_not_assign_name_components(title):
    evidence = [item for item in stacked() if item.id not in {"title", "birth"}]
    if title:
        evidence.append(line(title, x=200, y=20, id="title"))
    fields = extract(evidence)
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


def test_next_field_label_and_non_name_rows_stop_the_name_block():
    evidence = [item for item in stacked() if item.id != "given"]
    evidence.append(line("123 EXAMPLE ST", x=200, y=164, width=270, id="not-a-name"))
    fields = extract(evidence)
    assert fields["full_name"].value == "HART"
    assert fields["full_name"].status == "needs_review"
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


def test_another_labeled_column_cannot_enter_the_name_block():
    evidence = stacked() + [line("EYES", x=600, y=110, width=70, id="other-label"),
                            line("BROWN", x=600, y=136, width=100, id="other-value")]
    fields = extract(evidence)
    assert fields["last_name"].value == "HART"
    assert fields["given_names"].value == "AMINA NOOR"
    assert "BROWN" not in fields["given_names"].value
