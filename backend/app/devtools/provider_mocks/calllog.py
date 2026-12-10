"""Every call a mock received, in order, without its secrets.

Secret parameters (credentials, passwords; the provider mock names them) are
dropped when a call is recorded, so they never reach the log, the control API
or a test failure message.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import JsonValue

DEFAULT_CAP = 10_000


@dataclass
class CallRecord:
    seq: int
    at: datetime
    operation: str
    params: dict[str, JsonValue]
    outcome: str = ""


@dataclass
class CallLog:
    secret_params: frozenset[str]
    cap: int = DEFAULT_CAP
    entries: list[CallRecord] = field(default_factory=list)
    _seq: int = 0

    def record(
        self, operation: str, params: Mapping[str, JsonValue], at: datetime
    ) -> CallRecord:
        self._seq += 1
        entry = CallRecord(
            seq=self._seq,
            at=at,
            operation=operation,
            params={k: v for k, v in params.items() if k not in self.secret_params},
        )
        self.entries.append(entry)
        if len(self.entries) > self.cap:
            del self.entries[: len(self.entries) - self.cap]
        return entry

    def clear(self) -> None:
        self.entries.clear()

    def operations(self) -> list[str]:
        return [e.operation for e in self.entries]
