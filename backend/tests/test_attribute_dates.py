"""A recognized date next to an attribute must never become its code."""

import pytest

from app.extraction.candidates import validate_candidate


@pytest.mark.parametrize("key", ["license_class", "restrictions", "endorsements"])
@pytest.mark.parametrize("value", ["10/01/2025", "2025-10-01", "05-25-1990"])
def test_dates_are_rejected_as_short_attribute_codes(key, value):
    assert validate_candidate(key, value)[0] is False


def test_short_numeric_restriction_codes_are_not_treated_as_dates():
    assert validate_candidate("restrictions", "01")[0] is True
    assert validate_candidate("license_class", "B")[0] is True
