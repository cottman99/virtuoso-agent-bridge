"""SKILL operation builders for ADE Explorer / Assembler (Maestro) ``axl*`` APIs.

Adapted from ``virtuoso_bridge.maestro.ops`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from ...skill.ops import q


def axl_main_setup_db_skill(session_name: str | None = None) -> str:
    """Return SKILL returning main SetupDB handle for named or active Maestro window."""
    if session_name:
        return f"axlGetMainSetupDB({q(session_name)})"
    return (
        "let((w s) w = hiGetCurrentWindow() "
        "s = when(w or(axlGetWindowSession(w) w~>davSession)) "
        "when(s axlGetMainSetupDB(s)))"
    )


def axl_session_setup_file_skill(session_name: str | None = None) -> str:
    """Return SKILL returning filesystem path to ``maestro.sdb`` for a Maestro session."""
    sess_expr = (
        q(session_name)
        if session_name
        else "or(axlGetWindowSession(hiGetCurrentWindow()) hiGetCurrentWindow()~>davSession)"
    )
    return (
        "let((s sdb lib cell view ddObj baseDir cand) "
        f"s = {sess_expr} "
        "sdb = when(s car(errset(axlGetMainSetupDB(s) nil))) "
        "lib = or(when(s && isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionLibName) "
        "car(errset(axlGetSessionLibName(sdb) nil)))) "
        "cell = or(when(s && isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionCellName) "
        "car(errset(axlGetSessionCellName(sdb) nil)))) "
        "view = or(when(s && isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(s) nil))) "
        "when(sdb && isCallable('axlGetSessionViewName) "
        "car(errset(axlGetSessionViewName(sdb) nil)))) "
        "ddObj = when(lib && cell && view car(errset(ddGetObj(lib cell view) nil))) "
        "baseDir = or(when(ddObj car(errset(ddGetObjReadPath(ddObj) nil))) "
        "when(sdb && isCallable('axlGetSetupDBDir) car(errset(axlGetSetupDBDir(sdb) nil)))) "
        'cand = when(stringp(baseDir) strcat(baseDir "/maestro.sdb")) '
        "if(cand && isFile(cand) then cand else baseDir))"
    )


def axl_run_simulation_skill(
    session_name: str,
    *,
    wait: bool = False,
    history_prefix: str | None = None,
) -> str:
    """Return SKILL starting Maestro simulation via ``axlRunSimulation``."""
    opts = []
    if history_prefix:
        opts.append(f"?historyName {q(history_prefix)}")
    opt_str = (" " + " ".join(opts)) if opts else ""
    base = f"axlRunSimulation(?session {q(session_name)}{opt_str})"
    if wait:
        return f"progn({base} axlWaitUntilDone({q(session_name)}))"
    return base


def axl_wait_until_done_skill(session_name: str) -> str:
    return f"axlWaitUntilDone({q(session_name)})"
