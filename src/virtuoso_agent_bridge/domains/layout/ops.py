"""SKILL operation builders for Virtuoso layout geometry and hierarchy.

Adapted from ``virtuoso_bridge.layout.ops`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from ...skill.ops import open_cell_view, q, skill_point, skill_point_list


def open_layout(lib: str, cell: str, *, view: str = "layout", mode: str = "r") -> str:
    """Build SKILL to open a maskLayout cellview and bind ``cv``."""
    return open_cell_view(lib, cell, view=view, view_type="maskLayout", mode=mode)


def add_rect(
    layer: str,
    purpose: str,
    bbox: tuple[tuple[float, float], tuple[float, float]],
    *,
    net_name: str | None = None,
) -> str:
    """Build SKILL calling ``dbCreateRect`` on bound ``cv``."""
    pts = skill_point_list([bbox[0], bbox[1]])
    base = f"r = dbCreateRect(cv list({q(layer)} {q(purpose)}) {pts})"
    if net_name:
        return (
            f"let((r n) {base} n = dbMakeNet(cv {q(net_name)}) when(r && n dbAddFigToNet(r n)) r)"
        )
    return f"let((r) {base} r)"


def place_instance(
    master_lib: str,
    master_cell: str,
    *,
    master_view: str = "layout",
    inst_name: str = "",
    xy: tuple[float, float] = (0.0, 0.0),
    orient: str = "R0",
) -> str:
    """Build SKILL calling ``dbCreateInst`` in layout on bound ``cv``."""
    return (
        "let((master) "
        f'master = dbOpenCellViewByType({q(master_lib)} {q(master_cell)} {q(master_view)} nil "r") '
        'unless(master error("Master cellview not found")) '
        f"dbCreateInst(cv master {q(inst_name)} {skill_point(*xy)} {q(orient)}))"
    )


def create_via(
    via_def_name: str,
    origin: tuple[float, float],
    *,
    orient: str = "R0",
    rows: int = 1,
    cols: int = 1,
) -> str:
    """Build SKILL calling ``dbCreateVia`` via loaded technology file."""
    return (
        "let((tf vd) "
        "tf = techGetTechFile(cv) "
        f"vd = techFindViaDefByName(tf {q(via_def_name)}) "
        'unless(vd error("ViaDef not found")) '
        f"dbCreateVia(cv vd {skill_point(*origin)} {q(orient)} "
        f'list(list("cutRows" {int(rows)}) list("cutColumns" {int(cols)}))))'
    )


def add_pin(
    pin_name: str,
    layer: str,
    purpose: str,
    bbox: tuple[tuple[float, float], tuple[float, float]],
    *,
    direction: str = "inputOutput",
) -> str:
    """Build SKILL creating a layout figure, terminal, and pin."""
    pts = skill_point_list([bbox[0], bbox[1]])
    return (
        "let((fig net term) "
        f"fig = dbCreateRect(cv list({q(layer)} {q(purpose)}) {pts}) "
        f"net = dbMakeNet(cv {q(pin_name)}) "
        f"term = or(dbFindTermByName(cv {q(pin_name)}) "
        f"dbCreateTerm(net {q(pin_name)} {q(direction)})) "
        "dbCreatePin(net fig nil term))"
    )


def add_label(
    layer: str,
    purpose: str,
    xy: tuple[float, float],
    text: str,
    *,
    height: float = 0.2,
    orient: str = "R0",
) -> str:
    """Build SKILL calling ``dbCreateLabel`` on bound ``cv``."""
    return (
        f"dbCreateLabel(cv list({q(layer)} {q(purpose)}) {skill_point(*xy)} "
        f'{q(text)} "centerCenter" {q(orient)} "stick" {height:.4f})'
    )


def delete_by_name(inst_name: str) -> str:
    """Build SKILL deleting one layout instance by name."""
    return (
        "let((inst) "
        f"inst = dbFindAnyInstByName(cv {q(inst_name)}) "
        "if(inst then dbDeleteObject(inst) t else nil))"
    )


def list_shapes_skill(lib: str, cell: str, view: str = "layout") -> str:
    """Build read-only SKILL listing shape types, layer/purpose, and bBoxes."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        "foreach(mapcar shp cv~>shapes "
        "list(shp~>objType shp~>layerName shp~>purpose shp~>net~>name shp~>bBox))))"
    )


def list_instances_skill(lib: str, cell: str, view: str = "layout") -> str:
    """Build read-only SKILL listing placed instances in layout."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        "foreach(mapcar inst cv~>instances "
        "list(inst~>name inst~>libName inst~>cellName inst~>viewName inst~>xy inst~>orient))))"
    )
