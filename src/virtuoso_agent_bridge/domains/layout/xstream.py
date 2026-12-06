"""SKILL XStream GDSII/OASIS export & import builders.

Adapted from ``virtuoso_bridge.layout.xstream`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from pathlib import Path

from ...skill.ops import q


def build_xstream_out_skill(
    lib: str,
    cell: str,
    *,
    view: str = "layout",
    output_gds: str | Path = "output.gds",
    layer_map: str | Path | None = None,
    log_file: str | Path | None = None,
) -> str:
    """Build SKILL invoking ``xstSetField`` + ``xstOutDoTranslate`` in Virtuoso."""
    gds_str = str(Path(output_gds).expanduser())
    lines = [
        "xstOutSetDefaults()",
        f'xstSetField("library" {q(lib)})',
        f'xstSetField("topCell" {q(cell)})',
        f'xstSetField("view" {q(view)})',
        f'xstSetField("strmFile" {q(gds_str)})',
    ]
    if layer_map:
        lines.append(f'xstSetField("layerMap" {q(str(layer_map))})')
    if log_file:
        lines.append(f'xstSetField("logFile" {q(str(log_file))})')
    lines.append("xstOutDoTranslate()")
    return "progn(" + " ".join(lines) + ")"


def build_xstream_in_skill(
    lib: str,
    input_gds: str | Path,
    *,
    top_cell: str | None = None,
    view: str = "layout",
    layer_map: str | Path | None = None,
    log_file: str | Path | None = None,
) -> str:
    """Build SKILL invoking ``xstInSetDefaults`` + ``xstInDoTranslate``."""
    gds_str = str(Path(input_gds).expanduser())
    lines = [
        "xstInSetDefaults()",
        f'xstSetField("library" {q(lib)})',
        f'xstSetField("strmFile" {q(gds_str)})',
        f'xstSetField("view" {q(view)})',
    ]
    if top_cell:
        lines.append(f'xstSetField("topCell" {q(top_cell)})')
    if layer_map:
        lines.append(f'xstSetField("layerMap" {q(str(layer_map))})')
    if log_file:
        lines.append(f'xstSetField("logFile" {q(str(log_file))})')
    lines.append("xstInDoTranslate()")
    return "progn(" + " ".join(lines) + ")"
