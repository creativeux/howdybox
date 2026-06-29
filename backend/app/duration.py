"""Pure duration formatting, shared by CDR translation and stats.

Lives at the top level (like ``encryption.py``/``schedule_timezone.py``) so both
the provider repository (per-call ``duration_display``) and the service
(``total_talk_display``) can use it without importing across layers.
"""


def format_duration(seconds: int) -> str:
    if seconds < 0:
        seconds = 0
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}m {s}s"
    h, remainder = divmod(seconds, 3600)
    m = remainder // 60
    return f"{h}h {m}m"
