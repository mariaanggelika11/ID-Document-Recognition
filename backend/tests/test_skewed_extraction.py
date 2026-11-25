"""Readable skewed quadrilaterals must not become overlapping label/value rows."""

from copy import deepcopy

import cv2
import numpy as np
import pytest
from conftest import line

from app.extraction.spatial import extract_fields
from app.profiles.loader import select_profile
from app.schemas.models import Jurisdiction


@pytest.mark.parametrize("angle", [-9, -5, 5, 9])
def test_skew_keeps_compound_family_name_and_adjacent_address_line(angle):
    evidence = [
        line("DRIVER LICENSE", x=100, y=35, width=260, id="title"),
        line("Family name", x=300, y=150, width=150, id="family-label"),
        line("VAN DER MEER", x=300, y=178, width=240, id="family-value"),
        line("Given names", x=300, y=213, width=150, id="given-label"),
        line("ELENA ROSE", x=300, y=241, width=200, id="given-value"),
        line("Address", x=300, y=295, width=90, id="street-label"),
        line("84 FICTIONAL EXAMPLE RD", x=300, y=325, width=460, id="street-value"),
        line("TEST CITY OR 97035", x=300, y=355, width=340, id="city-value"),
    ]
    transform = cv2.getRotationMatrix2D((450, 250), angle, 1)
    for token in evidence:
        token.bbox = cv2.transform(np.float32(token.bbox).reshape(1, 4, 2), transform)[0].tolist()
    original = deepcopy([token.bbox for token in evidence])
    trace = {}
    profile = select_profile(Jurisdiction(), evidence, 1000, 600)
    fields = extract_fields(evidence, profile, trace=trace, image_size=(1000, 600))
    assert fields["last_name"].value == "VAN DER MEER"
    assert fields["given_names"].value == "ELENA ROSE"
    assert fields["street_address"].value == "84 FICTIONAL EXAMPLE RD"
    assert fields["city"].value == "TEST CITY"
    assert fields["state"].value == "OR"
    assert fields["zip_code"].value == "97035"
    assert [token.bbox for token in evidence] == original
    for index, token in enumerate(trace["tokens"]):
        assert token["bbox"] == original[index]
        assert token["coordinate_space"] == "processed_document"
    assert any(abs(token["association_rotation_degrees"]) >= 1 for token in trace["tokens"])
