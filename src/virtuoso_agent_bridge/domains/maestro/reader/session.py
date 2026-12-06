"""Combined disk/live Maestro session state reader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..._exec import eval_skill_or_raise
from ._parse_sdb import parse_maestro_sdb
from ._parse_skill import decode_maestro_status
from ._skill import inspect_maestro_session_skill


def read_maestro_session(
    *,
    sdb_path: str | Path | None = None,
    executor: Any | None = None,
    session_name: str | None = None,
) -> dict[str, Any]:
    """Read Maestro state from live SKILL session and/or disk ``maestro.sdb``."""
    live: dict[str, Any] = {}
    if executor is not None:
        raw = eval_skill_or_raise(executor, inspect_maestro_session_skill(session_name))
        live = decode_maestro_status(raw)

    resolved_sdb = Path(sdb_path) if sdb_path else None
    if resolved_sdb is None and isinstance(live.get("setupFile"), str) and live["setupFile"]:
        resolved_sdb = Path(live["setupFile"])

    parsed = (
        parse_maestro_sdb(resolved_sdb).to_dict()
        if resolved_sdb and resolved_sdb.exists()
        else None
    )
    return {
        "live": live,
        "sdb": parsed,
    }
