"""ViVA waveform viewer SKILL inspection & plotting helpers.

Adapted from ``virtuoso_bridge.maestro.waveform_viewer``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise


def list_viva_windows(executor: Any) -> list[dict[str, Any]]:
    """List open ViVA waveform plot windows."""
    skill = (
        "when(isCallable('awvGetWindowList) "
        "foreach(mapcar w awvGetWindowList() "
        'list(sprintf(nil "%L" w) '
        "car(errset(awvGetWindowTitle(w) nil)) "
        "car(errset(awvGetWaveNameList(w) nil)))))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    if not isinstance(dec, list):
        return []
    out: list[dict[str, Any]] = []
    for row in dec:
        if isinstance(row, list) and row:
            out.append(
                {
                    "window": row[0],
                    "title": row[1] if len(row) > 1 else None,
                    "waves": row[2] if len(row) > 2 else [],
                }
            )
    return out


def get_selected_traces(executor: Any) -> list[dict[str, Any]]:
    """Inspect traces currently selected in the active ViVA plot window."""
    skill = (
        "let((w waves strip) "
        "w = hiGetCurrentWindow() "
        "waves = when(w && isCallable('awvGetSelectedTraceWaveforms) "
        "car(errset(awvGetSelectedTraceWaveforms(w) nil))) "
        "strip = when(w && isCallable('awvGetStripNumberOfSelectedTrace) "
        "car(errset(awvGetStripNumberOfSelectedTrace(w) nil))) "
        "when(listp(waves) "
        'foreach(mapcar tr waves list(car(errset(tr~>waveName nil)) sprintf(nil "%L" tr) strip))))'
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    if not isinstance(dec, list):
        return []
    out: list[dict[str, Any]] = []
    for row in dec:
        if isinstance(row, list) and row:
            out.append(
                {
                    "name": row[0] or row[1],
                    "repr": row[1] if len(row) > 1 else None,
                    "strip": row[2] if len(row) > 2 else None,
                }
            )
    return out


def plot_waveform_expression(
    executor: Any,
    results_dir: str,
    expr_skill: str,
    *,
    label: str | None = None,
) -> dict[str, Any]:
    """Open results directory in OCEAN/ViVA and plot an expression."""
    lbl = f" ?expr {q(label)}" if label else ""
    skill = (
        "let((w) "
        f"openResults({q(results_dir)}) "
        "w = or(awvGetCurrentWindow() awvCreatePlotWindow()) "
        f"awvPlotWaveform(w list({expr_skill}){lbl}) "
        'sprintf(nil "%L" w))'
    )
    out = eval_skill_or_raise(executor, skill)
    return {"ok": True, "window": out.strip(), "results_dir": results_dir}
