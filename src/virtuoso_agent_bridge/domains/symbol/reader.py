"""Read-only symbol terminal and outline inspection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise


@dataclass(frozen=True)
class SymbolPin:
    name: str
    direction: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "direction": self.direction}


@dataclass(frozen=True)
class SymbolSummary:
    lib: str
    cell: str
    view: str
    pins: list[SymbolPin] = field(default_factory=list)
    shape_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "lib": self.lib,
            "cell": self.cell,
            "view": self.view,
            "pins": [p.to_dict() for p in self.pins],
            "shape_count": self.shape_count,
        }


def read_symbol_summary(executor: Any, lib: str, cell: str, view: str = "symbol") -> SymbolSummary:
    """Inspect terminals and shape count for one symbol cellview."""
    skill = (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} "schematicSymbol" "r")) '
        "if(!cv then nil else "
        "list(length(cv~>shapes) foreach(mapcar t cv~>terminals list(t~>name t~>direction)))))"
    )
    raw = eval_skill_or_raise(executor, skill)
    dec = decode_skill_output(raw)
    if not isinstance(dec, list) or len(dec) < 2:
        return SymbolSummary(lib=lib, cell=cell, view=view)
    try:
        shape_count = int(dec[0] or 0)
    except (TypeError, ValueError):
        shape_count = 0
    pins: list[SymbolPin] = []
    if isinstance(dec[1], list):
        for row in dec[1]:
            if isinstance(row, list) and len(row) >= 2:
                pins.append(
                    SymbolPin(name=str(row[0] or ""), direction=str(row[1] or "inputOutput"))
                )
    return SymbolSummary(lib=lib, cell=cell, view=view, pins=pins, shape_count=shape_count)
