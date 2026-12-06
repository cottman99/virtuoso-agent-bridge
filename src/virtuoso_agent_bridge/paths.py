"""Filesystem layout helpers for ``virtuoso-agent-bridge``."""

from __future__ import annotations

import os
from contextlib import suppress
from pathlib import Path


def _ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with suppress(OSError):
            os.chmod(path, 0o700)
    return path


def agent_home(*, ensure: bool = False) -> Path:
    """Return ``~/.virtuoso-agent`` (honors ``VIRTUOSO_AGENT_DATA_DIR`` / ``HOME``)."""
    raw = (
        os.environ.get("VIRTUOSO_AGENT_DATA_DIR", "").strip()
        or os.environ.get("VIRTUOSO_AGENT_HOME", "").strip()
    )
    root = Path(raw).expanduser().resolve() if raw else (Path.home() / ".virtuoso-agent")
    if ensure:
        _ensure_private_dir(root)
    return root


def sessions_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/sessions`` storing ``<pid>.sock`` and ``<pid>.json``."""
    path = agent_home(ensure=ensure) / "sessions"
    if ensure:
        _ensure_private_dir(path)
    return path


def contexts_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/contexts`` storing atomic ``eda.context-ref/v1`` files."""
    path = agent_home(ensure=ensure) / "contexts"
    if ensure:
        _ensure_private_dir(path)
    return path


def runtime_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/runtime`` for Protocol v2 jobs, ledger, and patch state."""
    path = agent_home(ensure=ensure) / "runtime"
    if ensure:
        _ensure_private_dir(path)
    return path


def config_path() -> Path:
    """Return ``<agent_home>/config.json`` storing local bridge preferences."""
    return agent_home(ensure=False) / "config.json"


def addon_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/addon`` storing installed SKILL/daemon/LibMgr assets."""
    path = agent_home(ensure=ensure) / "addon"
    if ensure:
        _ensure_private_dir(path)
    return path


def cache_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/cache`` for local indexes and extracted docs caches."""
    path = agent_home(ensure=ensure) / "cache"
    if ensure:
        _ensure_private_dir(path)
    return path


def docs_cache_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/cache/docs`` storing SQLite Finder/TGF doc indexes."""
    path = cache_dir(ensure=ensure) / "docs"
    if ensure:
        _ensure_private_dir(path)
    return path


def runs_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/runs`` storing non-isolated background simulation runs."""
    path = agent_home(ensure=ensure) / "runs"
    if ensure:
        _ensure_private_dir(path)
    return path


def isolated_runs_dir(*, ensure: bool = False) -> Path:
    """Return ``<agent_home>/isolated_runs`` storing temporary copy-solve sandboxes."""
    path = agent_home(ensure=ensure) / "isolated_runs"
    if ensure:
        _ensure_private_dir(path)
    return path


def cdf_filters_override_path() -> Path:
    """Return optional user override ``<agent_home>/cdf_filters.json``."""
    return agent_home(ensure=False) / "cdf_filters.json"


def default_jobs_path() -> Path:
    return runtime_dir(ensure=True) / "jobs.sqlite3"


def default_ledger_path() -> Path:
    return runtime_dir(ensure=True) / "execution-ledger.sqlite3"


def patches_path() -> Path:
    return runtime_dir(ensure=True) / "patches.json"
