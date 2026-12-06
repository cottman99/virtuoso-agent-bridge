"""Read-only layout inspection reader."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...skill.codec import decode_skill_output
from .._exec import eval_skill_or_raise
from .ops import list_instances_skill, list_shapes_skill


@dataclass(frozen=True)
class LayoutSummary:
    lib: str
    cell: str
    view: str
    shapes: list[dict[str, Any]] = field(default_factory=list)
    instances: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lib": self.lib,
            "cell": self.cell,
            "view": self.view,
            "shape_count": len(self.shapes),
            "instance_count": len(self.instances),
            "shapes": self.shapes,
            "instances": self.instances,
        }


def read_layout_summary(executor: Any, lib: str, cell: str, view: str = "layout") -> LayoutSummary:
    """Read placed instances and shapes for one layout cellview."""
    shapes_raw = eval_skill_or_raise(executor, list_shapes_skill(lib, cell, view))
    insts_raw = eval_skill_or_raise(executor, list_instances_skill(lib, cell, view))

    shapes_dec = decode_skill_output(shapes_raw)
    shapes: list[dict[str, Any]] = []
    if isinstance(shapes_dec, list):
        for row in shapes_dec:
            if isinstance(row, list) and len(row) >= 4:
                shapes.append(
                    {
                        "obj_type": row[0],
                        "layer": row[1],
                        "purpose": row[2],
                        "net": row[3],
                        "bBox": row[4] if len(row) > 4 else None,
                    }
                )

    insts_dec = decode_skill_output(insts_raw)
    instances: list[dict[str, Any]] = []
    if isinstance(insts_dec, list):
        for row in insts_dec:
            if isinstance(row, list) and len(row) >= 4:
                instances.append(
                    {
                        "name": row[0],
                        "lib": row[1],
                        "cell": row[2],
                        "view": row[3],
                        "xy": row[4] if len(row) > 4 else None,
                        "orient": row[5] if len(row) > 5 else "R0",
                    }
                )
    return LayoutSummary(lib=lib, cell=cell, view=view, shapes=shapes, instances=instances)
