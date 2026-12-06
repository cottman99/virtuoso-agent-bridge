"""Schematic domain inspection, CDF parameter editing, and netlist generation."""

from __future__ import annotations

from .netlist import generate_spectre_netlist
from .ops import (
    add_instance,
    add_label,
    add_pin,
    add_wire,
    check_and_save,
    delete_by_name,
    list_instances_skill,
    list_nets_skill,
    list_pins_skill,
    list_wires_skill,
    open_schematic,
)
from .params import (
    filter_cdf_params,
    load_cdf_filters,
    read_instance_params,
    update_instance_params,
)
from .reader import (
    InstanceRecord,
    NetRecord,
    PinRecord,
    SchematicSummary,
    WireRecord,
    read_schematic_summary,
)

__all__ = [
    "InstanceRecord",
    "NetRecord",
    "PinRecord",
    "SchematicSummary",
    "WireRecord",
    "add_instance",
    "add_label",
    "add_pin",
    "add_wire",
    "check_and_save",
    "delete_by_name",
    "filter_cdf_params",
    "generate_spectre_netlist",
    "list_instances_skill",
    "list_nets_skill",
    "list_pins_skill",
    "list_wires_skill",
    "load_cdf_filters",
    "open_schematic",
    "read_instance_params",
    "read_schematic_summary",
    "update_instance_params",
]
