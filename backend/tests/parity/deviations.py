"""The reviewed deviations from the v0 baseline (WS8b spec §8.4).

A parity scenario whose recording differs from v0 must cite one of these ids.
Adding or editing an entry needs a line in the spec's trace ``README.md``.
"""

DEVIATIONS: dict[str, str] = {
    "D4": "schedules: TCs created once; no call while controls are off",
    "D6": "failure paths: authoritative handles are stored",
    "D7": "sync re-asserts the international lock",
    "D8": "disable stores empty TC refs",
    "D10": "failed first enable keeps the row off and routes back to ringing",
    "D11": "re-enable uses and stores the freshly resolved line",
    "D12": "re-enable with an explicit box routes to it and stores it",
    "D16": "a definite filter delete error is followed by a read-back",
    "D18": "contact changes rebuild hours when the entry ref is empty",
}
