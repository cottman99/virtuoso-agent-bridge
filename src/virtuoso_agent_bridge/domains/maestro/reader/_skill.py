"""SKILL SetupDB queries for live Maestro state."""

from __future__ import annotations

from ....skill.ops import q


def inspect_maestro_session_skill(session_name: str | None = None) -> str:
    """Return SKILL evaluating active Maestro tests, corners, vars, and history."""
    sess_expr = (
        q(session_name)
        if session_name
        else (
            "let((w) w = hiGetCurrentWindow() "
            "when(w or(car(errset(axlGetWindowSession(w) nil)) car(errset(w~>davSession nil)))))"
        )
    )
    return (
        "let((sess sdb tests corners vars hist) "
        f"sess = {sess_expr} "
        "if(!sess then list(nil 'found nil) else "
        "sdb = car(errset(axlGetMainSetupDB(sess) nil)) "
        "tests = when(sdb car(errset(axlGetTests(sdb) nil))) "
        "corners = when(sdb car(errset(axlGetCorners(sdb) nil))) "
        "vars = when(sdb car(errset(axlGetVars(sdb) nil))) "
        "hist = car(errset(axlGetCurrentHistory(sess) nil)) "
        "list(nil 'found t 'session sess "
        "'modified car(errset(maeIsSetupModified(?session sess) nil)) "
        "'setupFile (when sdb car(errset(axlGetSessionSetupDBFile(sdb) nil))) "
        "'tests (when listp(tests) cadr(tests)) "
        "'corners (when listp(corners) cadr(corners)) "
        "'vars (when listp(vars) cadr(vars)) "
        "'history (when hist car(errset(axlGetHistoryName(hist) nil))))))"
    )
