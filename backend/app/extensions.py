"""Extension protocol and discovery (open-core seam).

An extension is an installed Python package that adds behaviour to the core
app without editing it: routers, middleware, exception handlers, startup and
shutdown work (router-level lifespans), and registrations into the core's
module-level registries (added by later workstreams, e.g. provider adapters).

Contract (semver-stable once a release tag anchors it):

- An extension satisfies :class:`HowdyBoxExtension`: a ``name`` slug and a
  ``register(app)`` method. ``create_app`` calls ``register`` once, after all
  core middleware, exception handlers and routers are in place.
- A package advertises an extension through the entry-point group
  ``howdybox.extensions``. The entry-point name is the extension slug; its
  value is a zero-argument callable (typically the extension class) that
  returns the extension.
- Nothing installed is loaded unless its slug is listed in
  ``ENABLED_EXTENSIONS``. An unknown slug fails startup.

Registration happens at startup only. Extensions must not register anything
per request.
"""

import re
from collections.abc import Callable, Sequence
from importlib.metadata import EntryPoint, entry_points
from typing import Protocol, runtime_checkable

from fastapi import FastAPI

from app import config
from app.config import Settings

ENTRY_POINT_GROUP = "howdybox.extensions"

# Slugs prefix the extension's tables (``<slug>_*``) and name its Alembic
# version table (``alembic_version_<slug>``), so they must be valid,
# lower-case SQL identifiers.
_SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


@runtime_checkable
class HowdyBoxExtension(Protocol):
    """An installable extension of the HowdyBox core app."""

    name: str
    """Unique slug, e.g. ``"example"``."""

    def register(self, app: FastAPI) -> None:
        """Attach the extension to the fully configured core app."""
        ...


class ExtensionLoadError(RuntimeError):
    """An extension could not be resolved or is misconfigured.

    Raised at startup: a deployment that asked for an extension must not
    start without it.
    """


def validate_extensions(
    extensions: Sequence[HowdyBoxExtension],
) -> tuple[HowdyBoxExtension, ...]:
    """Check every extension is well-formed and slugs are unique."""
    seen: set[str] = set()
    for ext in extensions:
        if not isinstance(ext, HowdyBoxExtension):
            raise ExtensionLoadError(
                f"{type(ext).__name__} is not a HowdyBox extension "
                "(needs a 'name' and a 'register(app)' method)"
            )
        name = ext.name
        if not isinstance(name, str) or not _SLUG_PATTERN.match(name):
            raise ExtensionLoadError(
                f"Invalid extension name {name!r}: use a lower-case slug "
                "(letters, digits, underscores; starts with a letter)"
            )
        if name in seen:
            raise ExtensionLoadError(f"Extension {name!r} is enabled twice")
        seen.add(name)
    return tuple(extensions)


def _available_entry_points() -> dict[str, list[EntryPoint]]:
    found: dict[str, list[EntryPoint]] = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        found.setdefault(ep.name, []).append(ep)
    return found


def _load_one(name: str, candidates: list[EntryPoint]) -> HowdyBoxExtension:
    if len(candidates) > 1:
        sources = ", ".join(sorted(ep.value for ep in candidates))
        raise ExtensionLoadError(
            f"Extension {name!r} is provided by more than one entry point "
            f"({sources}); uninstall all but one"
        )
    entry = candidates[0]
    try:
        factory: Callable[[], HowdyBoxExtension] = entry.load()
        ext = factory()
    except Exception as exc:
        raise ExtensionLoadError(
            f"Extension {name!r} ({entry.value}) failed to load: {type(exc).__name__}"
        ) from exc
    if not isinstance(ext, HowdyBoxExtension):
        raise ExtensionLoadError(
            f"Entry point {name!r} ({entry.value}) did not return a HowdyBox extension"
        )
    if ext.name != name:
        raise ExtensionLoadError(
            f"Entry point {name!r} returned an extension named {ext.name!r}; "
            "the entry-point name must equal the extension name"
        )
    return ext


def load_extensions(names: Sequence[str]) -> tuple[HowdyBoxExtension, ...]:
    """Resolve each enabled slug against the ``howdybox.extensions`` group.

    Only listed slugs are loaded, in the order given. An unknown slug raises
    :class:`ExtensionLoadError`.
    """
    if not names:
        return ()
    available = _available_entry_points()
    unknown = [name for name in names if name not in available]
    if unknown:
        installed = ", ".join(sorted(available)) or "none"
        raise ExtensionLoadError(
            "ENABLED_EXTENSIONS lists unknown extension(s): "
            f"{', '.join(unknown)} (installed: {installed})"
        )
    return validate_extensions([_load_one(name, available[name]) for name in names])


# --- Edition feature flags (WS4) ---------------------------------------------
#
# Slugs an extension switches on for the frontend (e.g. ``"billing"``), served
# in ``EditionResponse.features``. Empty in OSS. Deny-by-default: a slug not
# registered is off. Register from ``register(app)`` only: ``create_app``
# freezes the list into the edition response after the extension loop, so a
# later registration is never served.

_FEATURE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

EDITION_FEATURES: list[str] = []


class EditionFeatureError(ValueError):
    """A feature slug is malformed."""


def register_edition_feature(slug: str) -> None:
    """Switch on feature ``slug`` for this deployment.

    Idempotent: registering an already-registered slug changes nothing (a
    feature is on or off). A malformed slug raises ``EditionFeatureError``.
    """
    if not isinstance(slug, str) or not _FEATURE_PATTERN.match(slug):
        raise EditionFeatureError(
            f"Invalid edition feature {slug!r}: use a lower-case slug "
            "(letters, digits, underscores; starts with a letter)"
        )
    if slug not in EDITION_FEATURES:
        EDITION_FEATURES.append(slug)


def reset_edition_features() -> None:
    """Clear every registered feature (tests)."""
    EDITION_FEATURES.clear()


def load_configured_extensions(
    settings: Settings | None = None,
) -> tuple[HowdyBoxExtension, ...]:
    """Load the extensions named by ``Settings.enabled_extensions``."""
    return load_extensions((settings or config.settings).enabled_extensions)
