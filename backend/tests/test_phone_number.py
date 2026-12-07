import pytest

from app.models.parental_controls import normalize_phone_number


def test_strips_parentheses_and_dashes():
    assert normalize_phone_number("(555) 123-4567") == "5551234567"


def test_strips_international_prefix():
    assert normalize_phone_number("+1-555-123-4567") == "15551234567"


def test_preserves_digits_only():
    assert normalize_phone_number("5551234567") == "5551234567"


def test_strips_spaces():
    assert normalize_phone_number("555 123 4567") == "5551234567"


def test_strips_dots():
    assert normalize_phone_number("555.123.4567") == "5551234567"


def test_raises_on_empty_string():
    with pytest.raises(ValueError, match="at least one digit"):
        normalize_phone_number("")


def test_raises_on_no_digits():
    with pytest.raises(ValueError, match="at least one digit"):
        normalize_phone_number("abc-def")


def test_raises_on_whitespace_only():
    with pytest.raises(ValueError, match="at least one digit"):
        normalize_phone_number("   ")


@pytest.mark.parametrize("raw", ["555-0142", "303 555 014", "911"])
def test_raises_on_a_number_without_its_area_code(raw):
    with pytest.raises(ValueError, match="too short"):
        normalize_phone_number(raw)


def test_raises_on_a_number_longer_than_any_caller_id():
    with pytest.raises(ValueError, match="too long"):
        normalize_phone_number("1 303 555 0142 01420")


def test_accepts_an_international_number_up_to_fifteen_digits():
    assert normalize_phone_number("+44 20 7946 0958 123") == "442079460958123"
