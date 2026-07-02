from app.phone import phone_match_key


class TestPhoneMatchKey:
    def test_bare_10_digits(self):
        assert phone_match_key("5551234567") == "5551234567"

    def test_formatted_number_normalizes(self):
        assert phone_match_key("(555) 123-4567") == "5551234567"

    def test_leading_country_code_matches_10_digit(self):
        # A contact saved as 11 digits and a CDR number of 10 digits key alike.
        assert phone_match_key("15551234567") == phone_match_key("5551234567")

    def test_plus_e164_normalizes(self):
        assert phone_match_key("+1 (555) 123-4567") == "5551234567"

    def test_caller_id_with_name_prefix_keys_off_trailing_number(self):
        # VoIP.ms incoming caller-id smashes a CNAM name into the number.
        assert phone_match_key("JOHN SMITH 5551234567") == "5551234567"

    def test_name_prefix_with_digits_still_keys_off_trailing_number(self):
        assert phone_match_key("MERCY 24 HR 5551234567") == "5551234567"

    def test_short_number_keys_on_full_digits(self):
        assert phone_match_key("311") == "311"

    def test_no_digits_returns_none(self):
        assert phone_match_key("UNKNOWN") is None

    def test_empty_returns_none(self):
        assert phone_match_key("") is None
