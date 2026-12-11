"""Load installed packages' entry points by name: one loader, two users.

``app.extensions`` loads ``howdybox.extensions`` named in
``ENABLED_EXTENSIONS``; the provider mock loads ``howdybox.provider_mocks``
named in ``PROVIDER_MOCK_PLUGINS``. The rules are the same for both:

- nothing installed is loaded unless its name is listed, in the order given;
- an unknown name fails (naming what is installed);
- a name two packages provide fails (uninstall all but one);
- an entry point that fails to import or to build fails, naming the error's
  type only (its message may carry a secret).

Imports nothing from the app (``app.config`` builds the app's settings,
which demand its secrets; the mock runs without them).
"""

from collections.abc import Callable, Sequence
from importlib.metadata import EntryPoint, entry_points


class EntryPointLoadError(RuntimeError):
    """An entry point could not be resolved or built."""


def _available(group: str) -> dict[str, list[EntryPoint]]:
    found: dict[str, list[EntryPoint]] = {}
    for ep in entry_points(group=group):
        found.setdefault(ep.name, []).append(ep)
    return found


def load_entry_points(
    group: str,
    enabled: Sequence[str],
    *,
    noun: str,
    setting: str,
    error: type[Exception] = EntryPointLoadError,
) -> list[tuple[str, object, str]]:
    """``(name, built object, entry-point value)`` for each name in
    ``enabled``: the entry point is loaded and called with no arguments.

    ``noun`` and ``setting`` word the errors ("unknown extension(s)" in
    ``ENABLED_EXTENSIONS``); ``error`` is the exception raised.
    """
    if not enabled:
        return []
    available = _available(group)
    unknown = [name for name in enabled if name not in available]
    if unknown:
        installed = ", ".join(sorted(available)) or "none"
        raise error(
            f"{setting} lists unknown {noun}(s): "
            f"{', '.join(unknown)} (installed: {installed})"
        )
    return [_load_one(name, available[name], noun, error) for name in enabled]


def _load_one(
    name: str, candidates: list[EntryPoint], noun: str, error: type[Exception]
) -> tuple[str, object, str]:
    title = noun[:1].upper() + noun[1:]
    if len(candidates) > 1:
        sources = ", ".join(sorted(ep.value for ep in candidates))
        raise error(
            f"{title} {name!r} is provided by more than one entry point "
            f"({sources}); uninstall all but one"
        )
    entry = candidates[0]
    try:
        factory: Callable[[], object] = entry.load()
        built = factory()
    except error:
        raise  # the entry point's own complaint, already worded for this
    except Exception as exc:
        raise error(
            f"{title} {name!r} ({entry.value}) failed to load: {type(exc).__name__}"
        ) from exc
    return name, built, entry.value
