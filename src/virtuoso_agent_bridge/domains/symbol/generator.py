"""Procedural rectangular box symbol generator (SKILL builder + non-saving execution)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .._exec import eval_skill_or_raise
from .ops import add_symbol_label, add_symbol_pin, draw_symbol_outline, open_symbol


def generate_box_symbol(
    lib: str,
    cell: str,
    pins: Sequence[tuple[str, str]],
    *,
    executor: Any | None = None,
    view: str = "symbol",
    save: bool = False,
) -> str | dict[str, Any]:
    """Build or execute SKILL to create a clean left/right pin box symbol."""
    inputs = [(n, d) for n, d in pins if "in" in d.lower() and "out" not in d.lower()]
    outputs = [(n, d) for n, d in pins if "out" in d.lower() or (n, d) not in inputs]
    rows = max(len(inputs), len(outputs), 2)
    step = 0.25
    height = max(0.75, rows * step + 0.25)
    stmts = [
        open_symbol(lib, cell, view=view, mode="w"),
        draw_symbol_outline((-0.5, 0.0), (0.5, height)),
        add_symbol_label(cell, (0.0, height + 0.125)),
    ]
    for i, (pin_name, pin_dir) in enumerate(inputs):
        y = height - (i + 1) * step
        stmts.append(add_symbol_pin(pin_name, (-0.75, y), direction=pin_dir))
    for i, (pin_name, pin_dir) in enumerate(outputs):
        y = height - (i + 1) * step
        stmts.append(add_symbol_pin(pin_name, (0.75, y), direction=pin_dir))
    if save:
        stmts.append("dbSave(cv)")
    skill = "progn(" + " ".join(stmts) + " t)"
    if executor is None:
        return skill
    raw = eval_skill_or_raise(executor, skill)
    return {"ok": True, "lib": lib, "cell": cell, "view": view, "saved": save, "raw": raw}
