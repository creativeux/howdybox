"""Locate core's Alembic migrations, in a source checkout or an install.

In this repository the migrations live at ``backend/alembic/``. In an
installed distribution (``pip install howdybox-backend``) they ship inside the
package as ``app/alembic/``. A deployment that consumes core as a dependency
runs core's migrations first, then its own extension environment::

    from alembic import command
    from alembic.config import Config

    from app.migrations import core_script_location

    cfg = Config()
    cfg.set_main_option("script_location", str(core_script_location()))
    command.upgrade(cfg, "head")  # uses DATABASE_URL via app.config

Core's version table stays ``alembic_version``; an extension's environment
uses ``alembic_version_<slug>`` (see
``product-knowledge/standards/extension-architecture.md``).
"""

from pathlib import Path

_PACKAGE_DIR = Path(__file__).resolve().parent


def core_script_location() -> Path:
    """Return the directory holding core's Alembic ``env.py``."""
    for candidate in (_PACKAGE_DIR / "alembic", _PACKAGE_DIR.parent / "alembic"):
        if (candidate / "env.py").is_file():
            return candidate
    raise FileNotFoundError("Core Alembic migrations not found")
