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
