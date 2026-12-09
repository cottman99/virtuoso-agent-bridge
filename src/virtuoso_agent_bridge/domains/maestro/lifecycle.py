"""Maestro session lifecycle helpers (pure SKILL, zero X11 window-closing hacks).

Adapted from ``virtuoso_bridge.maestro.lifecycle`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License).
"""

from __future__ import annotations

from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise
from .ops import axl_run_simulation_skill


def list_maestro_windows(executor: Any) -> list[dict[str, Any]]:
    """Return active Virtuoso windows attached to an ADE/Maestro session."""
    skill = (
        "let((out) out = '() "
        "foreach(w hiGetWindowList() "
        "let((s sdb lib cell view) "
        "s = or(car(errset(axlGetWindowSession(w) nil)) car(errset(w~>davSession nil))) "
        "when(s "
        "sdb = when(isCallable('axlGetMainSetupDB) car(errset(axlGetMainSetupDB(s) nil))) "
        "lib = or(when(isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(sdb) nil)))) "
        "cell = or(when(isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(sdb) nil)))) "
        "view = or(when(isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(sdb) nil)))) "
        'out = cons(list(sprintf(nil "%L" w) s lib cell view '
        "car(errset(maeIsSetupModified(?session s) nil))) out)))) "
        "reverse(out))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    if not isinstance(dec, list):
        return []
    wins: list[dict[str, Any]] = []
    for row in dec:
        if isinstance(row, list) and len(row) >= 2:
            wins.append(
                {
                    "window": row[0],
                    "session": row[1],
                    "lib": row[2] if len(row) > 2 else None,
                    "cell": row[3] if len(row) > 3 else None,
                    "view": row[4] if len(row) > 4 else None,
                    "modified": bool(row[5]) if len(row) > 5 else False,
                }
            )
    return wins


def get_active_maestro_session(executor: Any) -> str | None:
    """Return active current window's Maestro session name, or None."""
    skill = (
        "let((w) w = hiGetCurrentWindow() "
        "when(w or(car(errset(axlGetWindowSession(w) nil)) car(errset(w~>davSession nil)))))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return str(dec) if isinstance(dec, str) and dec else None


def open_maestro_view(
    executor: Any,
    lib: str,
    cell: str,
    *,
    view: str = "maestro",
    mode: str = "r",
) -> dict[str, Any]:
    """Open or focus a Maestro cellview and return its session handle."""
    skill = (
        "let((existing w s) "
        "existing = nil "
        "foreach(win hiGetWindowList() "
        "let((s2 sdb2 l2 c2 v2) "
        "s2 = or(car(errset(axlGetWindowSession(win) nil)) car(errset(win~>davSession nil))) "
        "when(s2 "
        "sdb2 = when(isCallable('axlGetMainSetupDB) car(errset(axlGetMainSetupDB(s2) nil))) "
        "l2 = or(when(isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(s2) nil))) "
        "when(sdb2 && isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(sdb2) nil)))) "
        "c2 = or(when(isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(s2) nil))) "
        "when(sdb2 && isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(sdb2) nil)))) "
        "v2 = or(when(isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(s2) nil))) "
        "when(sdb2 && isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(sdb2) nil)))) "
        f"when(l2 == {q(lib)} && c2 == {q(cell)} "
        f"&& v2 == {q(view)} existing = win)))) "
        "if(existing then hiRaiseWindow(existing) w = existing "
        f"else w = geOpen(?lib {q(lib)} ?cell {q(cell)} ?view {q(view)} "
        f'?viewType "maestro" ?mode {q(mode)})) '
        "s = when(w or(car(errset(axlGetWindowSession(w) nil)) car(errset(w~>davSession nil)))) "
        "list(nil 'window (when w sprintf(nil \"%L\" w)) 'session s))"
    )
    raw = eval_skill_or_raise(executor, skill, timeout_seconds=45.0)
    return {"ok": True, "raw": decode_skill_output(raw)}


def run_maestro_simulation(
    executor: Any,
    session_name: str,
    *,
    wait: bool = False,
    history_prefix: str | None = None,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    """Start a Maestro run via ``axlRunSimulation``."""
    skill = axl_run_simulation_skill(session_name, wait=wait, history_prefix=history_prefix)
    raw = eval_skill_or_raise(executor, skill, timeout_seconds=timeout_seconds)
    return {"ok": True, "session": session_name, "waited": wait, "raw": decode_skill_output(raw)}


def save_maestro_setup(executor: Any, session_name: str) -> bool:
    """Explicit opt-in save of a Maestro SetupDB (never called implicitly)."""
    skill = f"let((sdb) sdb = axlGetMainSetupDB({q(session_name)}) when(sdb axlSaveSetup(sdb) t))"
    return bool(decode_skill_output(eval_skill_or_raise(executor, skill)))


def close_maestro_session(
    executor: Any, session_name: str, *, force_window_close: bool = False
) -> bool:
    """Gracefully close Maestro windows matching ``session_name`` cleanly via SKILL."""
    close_win = (
        "foreach(w hiGetWindowList() "
        "when(or(car(errset(axlGetWindowSession(w) nil)) car(errset(w~>davSession nil))) == s "
        "errset(hiCloseWindow(w) t))) "
        if force_window_close
        else ""
    )
    skill = f"let((s) s = {q(session_name)} " + close_win + "car(errset(axlCloseSession(s) nil)))"
    return bool(decode_skill_output(eval_skill_or_raise(executor, skill)))
