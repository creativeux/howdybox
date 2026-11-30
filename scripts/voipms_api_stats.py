#!/usr/bin/env python3
"""Summarise VoIP.ms API reliability from backend logs.

The backend logs one line per VoIP.ms API call (``app.metrics.voipms``):

    voipms_call method=getDIDsInfo outcome=success duration_ms=812

Pipe logs in, for example from Railway:

    railway logs --service <backend> --environment production --since 7d \\
        | python3 scripts/voipms_api_stats.py

Prints, overall and per method: calls, success rate, timeouts, other
failures, and median / 95th-percentile / max duration. Lines that are not
``voipms_call`` lines are ignored.
"""

import re
import sys
from collections import defaultdict
from statistics import median

LINE = re.compile(
    r"voipms_call method=(?P<method>\S+) outcome=(?P<outcome>\S+) "
    r"duration_ms=(?P<ms>\d+)"
)


def _p95(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[max(0, round(0.95 * len(ordered)) - 1)]


def summarise(lines: list[str]) -> str:
    calls: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for line in lines:
        match = LINE.search(line)
        if match:
            calls[match["method"]].append((match["outcome"], int(match["ms"])))
    if not calls:
        return "No voipms_call lines found."

    def row(name: str, entries: list[tuple[str, int]]) -> str:
        total = len(entries)
        ok = sum(1 for o, _ in entries if o == "success")
        timeouts = sum(1 for o, _ in entries if o == "indeterminate:timeout")
        other = total - ok - timeouts
        durations = [ms for _, ms in entries]
        return (
            f"{name:<26} {total:>6} {100 * ok / total:>7.1f}% {timeouts:>8} "
            f"{other:>6} {median(durations):>8.0f} {_p95(durations):>8} "
            f"{max(durations):>8}"
        )

    header = (
        f"{'method':<26} {'calls':>6} {'success':>8} {'timeouts':>8} "
        f"{'other':>6} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8}"
    )
    everything = [e for entries in calls.values() for e in entries]
    out = [header, "-" * len(header), row("ALL", everything)]
    out += [row(m, calls[m]) for m in sorted(calls, key=lambda m: -len(calls[m]))]

    failures: dict[str, int] = defaultdict(int)
    for outcome, _ in everything:
        if outcome != "success":
            failures[outcome] += 1
    if failures:
        out += ["", "Failure outcomes:"]
        out += [f"  {o}: {n}" for o, n in sorted(failures.items(), key=lambda x: -x[1])]
    return "\n".join(out)


if __name__ == "__main__":
    print(summarise(sys.stdin.read().splitlines()))
