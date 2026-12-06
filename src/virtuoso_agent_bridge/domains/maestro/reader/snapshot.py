"""Filtered pure-stdlib Maestro SetupDB snapshot generator.

Adapted from ``virtuoso_bridge.maestro.reader.snapshot``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .session import read_maestro_session

_DEFAULT_FILTER_FILE = Path(__file__).resolve().parents[1] / "snapshot_filter.json"


@dataclass(frozen=True)
class MaestroSnapshot:
    """Bounded, redacted snapshot of Maestro tests, corners, vars, and outputs."""

    session: str | None = None
    modified: bool = False
    tests: list[dict[str, Any]] = field(default_factory=list)
    corners: list[dict[str, Any]] = field(default_factory=list)
    global_vars: list[dict[str, Any]] = field(default_factory=list)
    outputs: list[dict[str, Any]] = field(default_factory=list)
    histories: list[dict[str, Any]] = field(default_factory=list)
    raw_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session": self.session,
            "modified": self.modified,
            "tests": self.tests,
            "corners": self.corners,
            "global_vars": self.global_vars,
            "outputs": self.outputs,
            "histories": self.histories,
            "raw_meta": self.raw_meta,
        }


def load_snapshot_filter(path: Path | None = None) -> dict[str, Any]:
    target = path or _DEFAULT_FILTER_FILE
    return json.loads(target.read_text(encoding="utf-8"))


def _redact(obj: Any, redact_keys: set[str]) -> Any:
    if isinstance(obj, Mapping):
        return {
            k: ("***" if k.lower() in redact_keys else _redact(v, redact_keys))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(item, redact_keys) for item in obj]
    return obj


def snapshot_maestro(
    *,
    sdb_path: str | Path | None = None,
    executor: Any | None = None,
    session_name: str | None = None,
    filter_config: Mapping[str, Any] | None = None,
) -> MaestroSnapshot:
    """Produce a filtered :class:`MaestroSnapshot` from live SKILL and/or disk SetupDB."""
    cfg = dict(filter_config or load_snapshot_filter())
    redact_keys = {str(k).lower() for k in cfg.get("redact_keys", [])}
    max_vars = int(cfg.get("max_vars_per_scope") or 200)
    max_outputs = int(cfg.get("max_outputs") or 300)
    max_corners = int(cfg.get("max_corners") or 128)
    drop_test_keys = set(cfg.get("drop_test_keys", []))

    data = read_maestro_session(sdb_path=sdb_path, executor=executor, session_name=session_name)
    live = data.get("live") or {}
    sdb = data.get("sdb") or {}

    raw_tests = sdb.get("tests") or [
        {"name": name, "enabled": True} for name in (live.get("tests") or []) if name
    ]
    cleaned_tests = [
        _redact({k: v for k, v in t.items() if k not in drop_test_keys}, redact_keys)
        for t in raw_tests
    ]

    raw_corners = (
        sdb.get("corners")
        or [{"name": name, "enabled": True} for name in (live.get("corners") or []) if name]
    )[:max_corners]
    raw_vars = (
        sdb.get("global_vars")
        or [{"name": name, "enabled": True} for name in (live.get("vars") or []) if name]
    )[:max_vars]
    raw_outputs = (sdb.get("outputs") or [])[:max_outputs]
    histories = sdb.get("histories") or []

    return MaestroSnapshot(
        session=str(live.get("session") or session_name or "") or None,
        modified=bool(live.get("modified", False)),
        tests=cleaned_tests,
        corners=[_redact(c, redact_keys) for c in raw_corners],
        global_vars=[_redact(v, redact_keys) for v in raw_vars],
        outputs=[_redact(o, redact_keys) for o in raw_outputs],
        histories=[_redact(h, redact_keys) for h in histories],
        raw_meta={"setup_file": live.get("setupFile") or sdb.get("path")},
    )
