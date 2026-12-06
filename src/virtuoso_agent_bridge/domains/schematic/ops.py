"""SKILL operation builders for Virtuoso schematic inspection and editing.

Adapted from ``virtuoso_bridge.schematic.ops`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from collections.abc import Iterable

from ...skill.ops import open_cell_view, q, skill_point, skill_point_list


def open_schematic(lib: str, cell: str, *, view: str = "schematic", mode: str = "r") -> str:
    """Build SKILL to open a schematic cellview and bind it to ``cv``."""
    return open_cell_view(lib, cell, view=view, view_type="schematic", mode=mode)


def add_instance(
    master_lib: str,
    master_cell: str,
    *,
    master_view: str = "symbol",
    inst_name: str = "",
    xy: tuple[float, float] = (0.0, 0.0),
    orient: str = "R0",
) -> str:
    """Build SKILL calling ``schCreateInst`` on bound ``cv``."""
    return (
        "let((master) "
        f'master = dbOpenCellViewByType({q(master_lib)} {q(master_cell)} {q(master_view)} nil "r") '
        'unless(master error("Master cellview not found")) '
        f"schCreateInst(cv master {q(inst_name)} {skill_point(*xy)} {q(orient)}))"
    )


def add_wire(
    points: Iterable[tuple[float, float]],
    *,
    width: float = 0.0,
    route_method: str = "full",
) -> str:
    """Build SKILL calling ``schCreateWire`` on bound ``cv``."""
    return (
        f'schCreateWire(cv "route" {q(route_method)} '
        f"{skill_point_list(points)} 0.0625 0.0625 {width:.4f})"
    )


def add_label(
    text: str,
    xy: tuple[float, float],
    *,
    wire_id_var: str | None = None,
    orient: str = "R0",
    height: float = 0.0625,
) -> str:
    """Build SKILL to attach or create a schematic wire label."""
    if wire_id_var:
        return (
            f"schCreateWireLabel(cv {wire_id_var} {skill_point(*xy)} {q(text)} "
            f'"centerCenter" {q(orient)} "stick" {height:.4f} nil)'
        )
    return (
        f"let((w) w = car(errset(dbGetOverlaps(cv list({skill_point(*xy)} "
        f"{skill_point(*xy)}) t) nil)) "
        f'schCreateNoteLabel(cv {skill_point(*xy)} {q(text)} "lowerLeft" {q(orient)} '
        f'"roman" {height:.4f} "normalLabel"))'
    )


def add_pin(
    pin_name: str,
    xy: tuple[float, float],
    *,
    direction: str = "inputOutput",
    master_lib: str = "basic",
    master_cell: str | None = None,
    orient: str = "R0",
) -> str:
    """Build SKILL to create a schematic pin via ``schCreatePin``."""
    dir_map = {
        "input": "ipin",
        "output": "opin",
        "inputoutput": "iopin",
        "switch": "iopin",
    }
    cell_name = master_cell or dir_map.get(direction.strip().lower(), "iopin")
    return (
        "let((pinMaster) "
        f'pinMaster = dbOpenCellViewByType({q(master_lib)} {q(cell_name)} "symbol" nil "r") '
        f"schCreatePin(cv pinMaster {q(pin_name)} {q(direction)} nil "
        f"{skill_point(*xy)} {q(orient)}))"
    )


def delete_by_name(inst_name: str) -> str:
    """Build SKILL to delete an instance by name in bound ``cv``."""
    return (
        "let((inst) "
        f"inst = dbFindAnyInstByName(cv {q(inst_name)}) "
        "if(inst then dbDeleteObject(inst) t else nil))"
    )


def check_and_save() -> str:
    """Explicit opt-in schematic check and save on bound ``cv`` (never called automatically)."""
    return "progn(schCheck(cv) dbSave(cv))"


def list_instances_skill(lib: str, cell: str, view: str = "schematic") -> str:
    """Build SKILL expression returning structured instance tuples without mutating state."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        "foreach(mapcar inst cv~>instances "
        "list(inst~>name inst~>libName inst~>cellName inst~>viewName inst~>xy inst~>orient))))"
    )


def list_nets_skill(lib: str, cell: str, view: str = "schematic") -> str:
    """Build SKILL expression returning ``(netName termNames)`` for bound/opened schematic."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        "foreach(mapcar net cv~>nets "
        "list(net~>name net~>term~>name length(net~>instTerms)))))"
    )


def list_wires_skill(lib: str, cell: str, view: str = "schematic") -> str:
    """Build SKILL expression returning wire bounding boxes and net names."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        'foreach(mapcar shp setof(s cv~>shapes member(s~>objType \'("line" "path"))) '
        "list(shp~>objType shp~>net~>name shp~>bBox))))"
    )


def list_pins_skill(lib: str, cell: str, view: str = "schematic") -> str:
    """Build SKILL expression returning schematic terminal names, directions, and coordinates."""
    return (
        "let((cv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(!cv then nil else "
        "foreach(mapcar trm cv~>terminals "
        "list(trm~>name trm~>direction length(trm~>pins)))))"
    )
