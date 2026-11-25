"""Names vary in typography, length and labeling; no state coordinates are used."""

import pytest
from conftest import line

from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction


def extract(evidence, *, trace=None):
    profile = select_profile(Jurisdiction(), evidence, 1200, 800)
    return extract_fields(evidence, profile, trace=trace, image_size=(1200, 800))


@pytest.mark.parametrize(
    "given,family",
    [
        ("ANNE-MARIE", "O'NEILL"),
        ("LUCIA MARIA", "DE LA CRUZ"),
        ("KAI LI", "ST JOHN"),
        ("ZOË", "VAN DER MEER"),
        ("JOSE\u0301", "GARCI\u0301A-LOPEZ"),
        ("D’ARCY", "AL-SAYED"),
    ],
)
def test_explicit_name_labels_preserve_printed_unicode_and_all_words(given, family):
    fields = extract(
        [
            line("Given Names", x=40, y=100, width=180, id="given-label"),
            line(given, x=40, y=132, width=230, id="given-value"),
            line("Surname", x=40, y=220, width=180, id="family-label"),
            line(family, x=40, y=252, width=250, id="family-value"),
        ]
    )
    assert fields["given_names"].value == given
    assert fields["last_name"].value == family
    assert fields["first_name"].value is None
    assert fields["middle_name"].value is None
    assert fields["full_name"].value is None


def test_fragmented_multiword_family_name_is_complete_even_if_first_word_scores_higher():
    fields = extract(
        [
            line("SURNAME", x=40, y=100, width=160, id="label"),
            line("DE", x=40, y=132, width=32, id="first-word", confidence=0.995),
            line("LA", x=79, y=132, width=29, id="second-word", confidence=0.98),
            line("CRUZ", x=116, y=132, width=65, id="third-word", confidence=0.97),
        ]
    )
    assert fields["last_name"].value == "DE LA CRUZ"
    assert {"first-word", "second-word", "third-word"}.issubset(fields["last_name"].evidence_ids)


def test_split_inline_given_names_do_not_lose_the_second_word():
    fields = extract(
        [
            line("GIVEN NAMES", x=40, y=100, width=170, id="label"),
            line("ELENA", x=223, y=100, width=90, id="first", confidence=0.99),
            line("ROSE", x=320, y=100, width=80, id="second", confidence=0.97),
        ]
    )
    assert fields["given_names"].value == "ELENA ROSE"
    assert fields["first_name"].value is None


@pytest.mark.parametrize(
    "label", ["FN/MN", "FN / MN", "FIRST/MIDDLE NAMES", "FIRST NAME/MIDDLE NAME", "FIRST AND MIDDLE NAMES"]
)
def test_explicit_combined_given_label_does_not_assign_everything_to_middle_name(label):
    fields = extract([line(f"{label}: AMINA NOOR", x=40, y=100, width=650, id="given")])
    assert fields["given_names"].value == "AMINA NOOR"
    assert fields["first_name"].value is None
    assert fields["middle_name"].value is None


@pytest.mark.parametrize("label", ["FULL NAME", "NAME", "LAST/FIRST/MIDDLE", "LAST NAME, FIRST NAME"])
def test_printed_full_name_stays_whole_including_surname_comma(label):
    fields = extract([line(f"{label}: DUBOIS, CÉLINE ANN", x=40, y=100, width=750, id="full")])
    assert fields["full_name"].value == "DUBOIS, CÉLINE ANN"
    assert fields["first_name"].value is None
    assert fields["last_name"].value is None


def test_explicit_given_names_may_include_printed_suffix_without_inventing_components():
    fields = extract([line("GIVEN NAMES: MIGUEL ANGEL, JR.", width=700, id="given")])
    assert fields["given_names"].value == "MIGUEL ANGEL, JR."
    assert fields["name_suffix"].value is None
    assert fields["middle_name"].value is None


@pytest.mark.parametrize("scale,dx,dy", [(1, 0, 0), (0.6, 45, 80), (1.4, 20, 30)])
def test_visible_standard_numbered_references_assign_names_without_state_coordinates(scale, dx, dy):
    evidence = [
        line("DRIVER LICENSE", x=40, y=20, width=250, id="title"),
        line("1. HERNÁNDEZ-GARCIA", x=40, y=100, width=400, id="family"),
        line("2. ISABEL MARÍA", x=40, y=160, width=350, id="given"),
        line("3. 08/21/1987", x=40, y=220, width=250, id="dob"),
        line("4d. X00098765", x=40, y=280, width=250, id="number"),
    ]
    for token in evidence:
        token.bbox = [[x * scale + dx, y * scale + dy] for x, y in token.bbox]
    fields = extract(evidence)
    assert fields["last_name"].value == "HERNÁNDEZ-GARCIA"
    assert fields["given_names"].value == "ISABEL MARÍA"
    assert fields["date_of_birth"].value == "08/21/1987"
    assert fields["license_number"].value == "X00098765"
    assert fields["first_name"].value is None
    assert fields["middle_name"].value is None


def test_numbered_and_word_labels_can_be_mixed_on_the_same_document():
    fields = extract(
        [
            line("DRIVER LICENSE", x=40, y=20, id="title"),
            line("1 LAST NAME: AL-SAYED", x=40, y=100, width=400, id="family"),
            line("2 AMINA NOOR", x=40, y=160, width=300, id="given"),
            line("DOB 08/21/1987", x=40, y=220, width=300, id="dob"),
        ]
    )
    assert fields["last_name"].value == "AL-SAYED"
    assert fields["given_names"].value == "AMINA NOOR"


@pytest.mark.parametrize("title", ["SHOPPING LIST", "DRIVER LICENSE"])
def test_numeric_street_lines_and_lists_are_not_names_without_typed_identity_context(title):
    fields = extract(
        [
            line(title, x=40, y=20, id="title"),
            line("1 MAIN ST", x=40, y=100, width=250, id="one"),
            line("2 SECOND AVE", x=40, y=160, width=250, id="two"),
        ]
    )
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


def test_numbered_names_without_a_license_title_are_not_inferred():
    fields = extract(
        [
            line("1 RIVERA", y=100, id="one"),
            line("2 CAMILA SOL", y=160, id="two"),
            line("3 08/21/1987", y=220, id="three"),
        ]
    )
    assert fields["last_name"].value is None
    assert fields["given_names"].value is None


@pytest.mark.parametrize(
    "wrong", ["SIGNATURE", "DATE OF ISSUE", "CUSTOMER IDENTIFIER", "123 MAIN ST", "05/25/1990", "S0NIA"]
)
def test_visible_non_name_neighbor_is_not_a_person_name(wrong):
    fields = extract(
        [
            line("FIRST NAME", x=40, y=100, width=180, id="label"),
            line(wrong, x=40, y=132, width=240, id="value"),
        ]
    )
    assert fields["first_name"].value is None


def test_long_given_name_does_not_take_the_family_name_from_neighbor_column():
    fields = extract(
        [
            line("GIVEN NAMES", x=40, y=100, width=180, id="given-label"),
            line("SURNAME", x=400, y=100, width=160, id="family-label"),
            line("MAYA", x=40, y=132, width=90, id="given-value"),
            line("PATEL", x=400, y=132, width=100, id="family-value"),
        ]
    )
    assert fields["given_names"].value == "MAYA"
    assert fields["last_name"].value == "PATEL"


def test_fused_label_words_and_printed_number_prefixes_remain_field_labels():
    fields = extract(
        [
            line("DRIVER LICENSE", x=40, y=20, width=250, id="title"),
            line("1.SURNAME: DE LA CRUZ", x=40, y=100, width=500, id="family"),
            line("2.GIVENNAMES: LUCIA MARIA", x=40, y=160, width=500, id="given"),
            line("3.DATE OFBIRTH:09/23/1992", x=40, y=220, width=500, id="birth"),
            line("4d.LICENSENUMBER:N00124567", x=40, y=280, width=500, id="number"),
        ]
    )
    assert fields["last_name"].value == "DE LA CRUZ"
    assert fields["given_names"].value == "LUCIA MARIA"
    assert fields["date_of_birth"].value == "09/23/1992"
    assert fields["license_number"].value == "N00124567"
    assert fields["first_name"].value is None


def test_label_space_tolerance_does_not_find_name_inside_an_unlabeled_surname_or_address():
    fields = extract(
        [
            line("SURNAME: FIRSTMAN", x=40, y=100, width=400, id="surname"),
            line("123 FIRSTNAME ST", x=40, y=200, width=400, id="address"),
        ]
    )
    assert fields["last_name"].value == "FIRSTMAN"
    assert fields["first_name"].value is None
    assert fields["full_name"].value is None
