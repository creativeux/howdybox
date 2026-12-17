"""Resolving indeterminate VoIP.ms write outcomes (WS7).

The transport raises ``VoipMsIndeterminateError`` when a request was sent but
its outcome is unknown (timeout after send, empty/non-JSON body, HTTP 5xx).
These helpers hold the policy the repositories apply:

- **Creates** are never blindly re-sent. Provider state is read back first;
  a present object is adopted, an absent one gets one retry of the create,
  then the write is reported unconfirmed. A failed read-back leaves the
  outcome unknown, so it is unconfirmed too — nothing is adopted on a guess.
  Where an object with the same identity could already exist (sub-account
  names, time conditions, CallerID filters), the ids present *before* the
  create are captured with ``snapshot_ids`` and only an object new since then
  is adopted — a pre-existing one belongs to someone else (another line,
  another environment) and must never be taken over.
- **Idempotent writes** (updates by ID, deletes, routing) are simply retried
  once; repeating them cannot double-apply anything.
- **Slow updates** (a line's settings) are read back first, and repeated only
  when they did not take: VoIP.ms can apply one and still not answer in time,
  every time it is sent.

Number orders use neither: they are never retried (see the wizard repository).
"""

import logging
from collections.abc import Awaitable, Callable

from app.clients.voipms import VoipMsIndeterminateError
from app.repositories.protocols import ProviderWriteUnconfirmedError

logger = logging.getLogger(__name__)


async def snapshot_ids(
    operation: str, list_ids: Callable[[], Awaitable[set[str]]]
) -> frozenset[str] | None:
    """Ids of the objects present before a create, or ``None`` if they could
    not be listed (then an indeterminate create cannot be adopted). Never
    raises: a failed snapshot must not block the create itself."""
    try:
        return frozenset(await list_ids())
    except Exception as exc:
        logger.warning(
            "VoIP.ms %s pre-create listing failed (%s); an indeterminate "
            "outcome will not be adopted",
            operation,
            type(exc).__name__,
        )
        return None


def require_snapshot(snapshot: frozenset[str] | None) -> frozenset[str]:
    """The pre-create snapshot, or unconfirmed when it was never taken."""
    if snapshot is None:
        raise ProviderWriteUnconfirmedError()
    return snapshot


async def read_back_or_unconfirmed[T](
    operation: str,
    read_back: Callable[[], Awaitable[T]],
    unconfirmed: type[ProviderWriteUnconfirmedError] = ProviderWriteUnconfirmedError,
) -> T:
    """Run a read-back; any failure means the outcome stays unknown."""
    try:
        return await read_back()
    except ProviderWriteUnconfirmedError:
        raise
    except Exception as exc:
        # Log the operation and exception type only — provider detail can
        # carry sub-account names or numbers.
        logger.warning(
            "VoIP.ms %s read-back failed (%s); outcome unconfirmed",
            operation,
            type(exc).__name__,
        )
        raise unconfirmed() from exc


async def create_confirmed[T](
    operation: str,
    create: Callable[[], Awaitable[T]],
    read_back: Callable[[], Awaitable[T | None]],
) -> T:
    """Run a create, resolving an indeterminate outcome by reading back.

    ``read_back`` returns the existing object (adopted as the result) or
    ``None`` when absent. Definite failures from ``create`` propagate
    unchanged for the caller's own translation.
    """
    for attempt in (1, 2):
        try:
            return await create()
        except VoipMsIndeterminateError as exc:
            logger.warning(
                "VoIP.ms %s outcome indeterminate (%s); reading back",
                operation,
                exc.reason,
            )
        found = await read_back_or_unconfirmed(operation, read_back)
        if found is not None:
            logger.info("VoIP.ms %s confirmed by read-back; adopted", operation)
            return found
        if attempt == 1:
            logger.warning("VoIP.ms %s absent on read-back; retrying once", operation)
    raise ProviderWriteUnconfirmedError()


async def retry_once_if_indeterminate[T](
    operation: str, write: Callable[[], Awaitable[T]]
) -> T:
    """Run an idempotent write, retrying it once on an indeterminate outcome.

    A second indeterminate outcome propagates (it is still a ``VoipMsError``,
    so callers translate it as a provider failure, as before WS7).
    """
    try:
        return await write()
    except VoipMsIndeterminateError as exc:
        logger.warning(
            "VoIP.ms %s outcome indeterminate (%s); retrying once",
            operation,
            exc.reason,
        )
    return await write()


async def update_confirmed(
    operation: str,
    write: Callable[[], Awaitable[object]],
    applied: Callable[[], Awaitable[bool]],
) -> None:
    """Run an idempotent update, resolving an indeterminate outcome by reading
    back whether it was ``applied``; otherwise it is repeated once. A second
    unresolved outcome propagates, as in ``retry_once_if_indeterminate``."""
    for attempt in (1, 2):
        try:
            await write()
            return
        except VoipMsIndeterminateError as exc:
            logger.warning(
                "VoIP.ms %s outcome indeterminate (%s); reading back",
                operation,
                exc.reason,
            )
            if await _was_applied(operation, applied):
                logger.info("VoIP.ms %s confirmed by read-back", operation)
                return
            if attempt == 2:
                raise
            logger.warning("VoIP.ms %s not confirmed; retrying once", operation)


async def _was_applied(operation: str, applied: Callable[[], Awaitable[bool]]) -> bool:
    """False when the read fails: repeating the update is safe."""
    try:
        return await applied()
    except Exception as exc:
        logger.warning(
            "VoIP.ms %s read-back failed (%s)", operation, type(exc).__name__
        )
        return False
