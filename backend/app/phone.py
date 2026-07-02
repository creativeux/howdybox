"""Phone-number helpers shared across features (provider-agnostic)."""

import re

_MATCH_KEY_DIGITS = 10


def phone_match_key(raw: str) -> str | None:
    """Canonical key for matching a phone number against saved contacts.

    Strips all non-digit characters and returns the last 10 digits (the North
    American significant number), so a contact stored as ``"15551234567"``,
    ``"5551234567"``, or ``"(555) 123-4567"`` all key to the same value as a CDR
    number of ``"5551234567"`` — and an incoming caller-id like
    ``"JOHN SMITH 5551234567"`` still keys off its trailing number. Numbers
    shorter than 10 digits key on their full digit string.

    Limitation: keying on the trailing 10 digits can collide across country
    codes for non-NANP numbers (e.g. a Mexican ``+52 55 1234 5678`` and a NANP
    ``(551) 234-5678``). Acceptable here — this is a NANP-focused product and a
    collision only mis-labels a call with a saved contact's name.

    Returns ``None`` when the input has no digits (nothing to match on).
    """
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    # Slicing already returns the whole string when shorter than the key length.
    return digits[-_MATCH_KEY_DIGITS:]
