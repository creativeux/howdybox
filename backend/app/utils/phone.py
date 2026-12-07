import re


def format_phone_number(raw: str) -> str:
    """Format a phone number for display: (303) 555-1234 for North America.

    No "+1": every number HowdyBox handles today is North American.
    """
    digits = re.sub(r"\D", "", raw)

    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"

    if len(digits) == 11 and digits.startswith("1"):
        return f"({digits[1:4]}) {digits[4:7]}-{digits[7:]}"

    return raw
