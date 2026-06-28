from app.duration import format_duration


class TestFormatDuration:
    def test_zero_seconds(self):
        assert format_duration(0) == "0s"

    def test_under_minute(self):
        assert format_duration(45) == "45s"

    def test_minutes_and_seconds(self):
        assert format_duration(154) == "2m 34s"

    def test_hours_and_minutes(self):
        assert format_duration(4980) == "1h 23m"

    def test_exact_minute(self):
        assert format_duration(60) == "1m 0s"

    def test_exact_hour(self):
        assert format_duration(3600) == "1h 0m"

    def test_negative_treated_as_zero(self):
        assert format_duration(-5) == "0s"
