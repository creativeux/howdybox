import pytest

from app.utils.phone import format_phone_number


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("3035551234", "(303) 555-1234"),
        ("13035551234", "(303) 555-1234"),
        ("+1 303-555-1234", "(303) 555-1234"),
        ("12345", "12345"),
    ],
)
def test_north_american_numbers_are_shown_without_the_country_code(raw, shown):
    assert format_phone_number(raw) == shown
