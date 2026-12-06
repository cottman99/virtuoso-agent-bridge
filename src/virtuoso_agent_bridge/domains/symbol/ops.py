"""SKILL operation builders for Virtuoso symbol cellviews.

Adapted from ``virtuoso_bridge.symbol.ops`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from ...skill.ops import open_cell_view, q, skill_point, skill_point_list


def open_symbol(lib: str, cell: str, *, view: str = "symbol", mode: str = "r") -> str:
    """Build SKILL opening a symbol cellview bound to ``cv``."""
    return open_cell_view(lib, cell, view=view, view_type="schematicSymbol", mode=mode)


def draw_symbol_outline(
    ll: tuple[float, float],
    ur: tuple[float, float],
    *,
    layer: str = "device",
    purpose: str = "drawing",
) -> str:
    """Build SKILL drawing a symbol rectangle outline on bound ``cv``."""
    return f"dbCreateRect(cv list({q(layer)} {q(purpose)}) {skill_point_list([ll, ur])})"


def add_symbol_pin(
    pin_name: str,
    xy: tuple[float, float],
    *,
    direction: str = "inputOutput",
    master_lib: str = "basic",
    master_cell: str = "sympin",
) -> str:
    """Build SKILL creating a symbol pin and terminal on bound ``cv``."""
    return (
        "let((fig net term) "
        'fig = dbCreateRect(cv list("pin" "drawing") '
        f"list({skill_point(xy[0] - 0.025, xy[1] - 0.025)} "
        f"{skill_point(xy[0] + 0.025, xy[1] + 0.025)})) "
        f"net = dbMakeNet(cv {q(pin_name)}) "
        f"term = or(dbFindTermByName(cv {q(pin_name)}) "
        f"dbCreateTerm(net {q(pin_name)} {q(direction)})) "
        "dbCreatePin(net fig nil term))"
    )


def add_symbol_label(
    text: str,
    xy: tuple[float, float],
    *,
    layer: str = "annotate",
    purpose: str = "drawing7",
    height: float = 0.0625,
) -> str:
    """Build SKILL adding a symbol text label."""
    return (
        f'schCreateSymbolLabel(cv {skill_point(*xy)} "logical label" '
        f'{q(text)} "lowerLeft" "R0" "stick" {height:.4f} "normalLabel")'
    )
