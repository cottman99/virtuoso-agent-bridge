"""Read-only schematic topology and symbol instance extraction.

Adapted from ``virtuoso_bridge.schematic.reader``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...skill.codec import decode_skill_output, parse_skill_int
from .._exec import eval_skill_or_raise
from .ops import list_instances_skill, list_nets_skill, list_pins_skill, list_wires_skill


@dataclass(frozen=True)
class InstanceRecord:
    name: str
    lib_name: str
    cell_name: str
    view_name: str
    xy: tuple[float, float] | None = None
    orient: str = "R0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "lib": self.lib_name,
            "cell": self.cell_name,
            "view": self.view_name,
            "xy": list(self.xy) if self.xy else None,
            "orient": self.orient,
        }


@dataclass(frozen=True)
class NetRecord:
    name: str
    terminal: str | None = None
    inst_term_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "terminal": self.terminal,
            "inst_term_count": self.inst_term_count,
        }


@dataclass(frozen=True)
class PinRecord:
    name: str
    direction: str
    pin_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "direction": self.direction,
            "pin_count": self.pin_count,
        }


@dataclass(frozen=True)
class WireRecord:
    obj_type: str
    net_name: str | None = None
    bbox: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "obj_type": self.obj_type,
            "net": self.net_name,
            "bbox": self.bbox,
        }


@dataclass(frozen=True)
class SchematicSummary:
    lib: str
    cell: str
    view: str
    instances: list[InstanceRecord] = field(default_factory=list)
    nets: list[NetRecord] = field(default_factory=list)
    pins: list[PinRecord] = field(default_factory=list)
    wires: list[WireRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lib": self.lib,
            "cell": self.cell,
            "view": self.view,
            "instances": [item.to_dict() for item in self.instances],
            "nets": [item.to_dict() for item in self.nets],
            "pins": [item.to_dict() for item in self.pins],
            "wires": [item.to_dict() for item in self.wires],
        }


def _to_xy(raw: Any) -> tuple[float, float] | None:
    if isinstance(raw, list) and len(raw) == 2:
        try:
            return (float(raw[0]), float(raw[1]))
        except (TypeError, ValueError):
            return None
    return None


def _to_bbox(raw: Any) -> list[float] | None:
    if (
        isinstance(raw, list)
        and len(raw) == 2
        and all(isinstance(pt, list) and len(pt) == 2 for pt in raw)
    ):
        try:
            return [float(raw[0][0]), float(raw[0][1]), float(raw[1][0]), float(raw[1][1])]
        except (TypeError, ValueError):
            return None
    return None


def list_instances(
    executor: Any, lib: str, cell: str, view: str = "schematic"
) -> list[InstanceRecord]:
    raw = eval_skill_or_raise(executor, list_instances_skill(lib, cell, view))
    decoded = decode_skill_output(raw)
    if not isinstance(decoded, list):
        return []
    out: list[InstanceRecord] = []
    for row in decoded:
        if not isinstance(row, list) or len(row) < 4:
            continue
        out.append(
            InstanceRecord(
                name=str(row[0] or ""),
                lib_name=str(row[1] or ""),
                cell_name=str(row[2] or ""),
                view_name=str(row[3] or ""),
                xy=_to_xy(row[4] if len(row) > 4 else None),
                orient=str(row[5] or "R0") if len(row) > 5 else "R0",
            )
        )
    return out


def list_nets(executor: Any, lib: str, cell: str, view: str = "schematic") -> list[NetRecord]:
    raw = eval_skill_or_raise(executor, list_nets_skill(lib, cell, view))
    decoded = decode_skill_output(raw)
    if not isinstance(decoded, list):
        return []
    out: list[NetRecord] = []
    for row in decoded:
        if not isinstance(row, list) or not row:
            continue
        out.append(
            NetRecord(
                name=str(row[0] or ""),
                terminal=str(row[1]) if len(row) > 1 and row[1] else None,
                inst_term_count=parse_skill_int(row[2] if len(row) > 2 else 0) or 0,
            )
        )
    return out


def list_pins(executor: Any, lib: str, cell: str, view: str = "schematic") -> list[PinRecord]:
    raw = eval_skill_or_raise(executor, list_pins_skill(lib, cell, view))
    decoded = decode_skill_output(raw)
    if not isinstance(decoded, list):
        return []
    out: list[PinRecord] = []
    for row in decoded:
        if not isinstance(row, list) or len(row) < 2:
            continue
        out.append(
            PinRecord(
                name=str(row[0] or ""),
                direction=str(row[1] or "inputOutput"),
                pin_count=parse_skill_int(row[2] if len(row) > 2 else 0) or 0,
            )
        )
    return out


def list_wires(executor: Any, lib: str, cell: str, view: str = "schematic") -> list[WireRecord]:
    raw = eval_skill_or_raise(executor, list_wires_skill(lib, cell, view))
    decoded = decode_skill_output(raw)
    if not isinstance(decoded, list):
        return []
    out: list[WireRecord] = []
    for row in decoded:
        if not isinstance(row, list) or not row:
            continue
        out.append(
            WireRecord(
                obj_type=str(row[0] or "line"),
                net_name=str(row[1]) if len(row) > 1 and row[1] else None,
                bbox=_to_bbox(row[2] if len(row) > 2 else None),
            )
        )
    return out


def read_schematic_summary(
    executor: Any,
    lib: str,
    cell: str,
    view: str = "schematic",
) -> SchematicSummary:
    """Read instances, nets, pins, and wires for one schematic cellview."""
    return SchematicSummary(
        lib=lib,
        cell=cell,
        view=view,
        instances=list_instances(executor, lib, cell, view),
        nets=list_nets(executor, lib, cell, view),
        pins=list_pins(executor, lib, cell, view),
        wires=list_wires(executor, lib, cell, view),
    )
