"""Slim local XStream CLI ``strmout`` runner using ``eda_bridge_runtime`` owned execution.

Adapted from ``virtuoso_bridge.layout.streamout`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License); replaces legacy SSH/Docker logic with direct local ``run_owned_process``.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from eda_bridge_runtime.kernel import run_owned_process


def build_strmout_command(
    *,
    library: str,
    top_cell: str,
    strm_file: str | Path,
    view: str = "layout",
    run_dir: str | Path = ".",
    layer_map: str | Path | None = None,
    tech_lib: str | None = None,
    cds_lib: str | Path | None = None,
    strmout_bin: str | Path | None = None,
) -> list[str]:
    """Assemble ``strmout`` command line for local GDSII export."""
    exe = str(strmout_bin) if strmout_bin else (shutil.which("strmout") or "strmout")
    cmd = [
        exe,
        "-library",
        library,
        "-topCell",
        top_cell,
        "-view",
        view,
        "-strmFile",
        str(Path(strm_file)),
        "-runDir",
        str(Path(run_dir)),
    ]
    if layer_map:
        cmd.extend(["-layerMap", str(layer_map)])
    if tech_lib:
        cmd.extend(["-techLib", tech_lib])
    if cds_lib:
        cmd.extend(["-cdslib", str(cds_lib)])
    return cmd


def run_local_streamout(
    *,
    library: str,
    top_cell: str,
    strm_file: str | Path,
    view: str = "layout",
    run_dir: str | Path = ".",
    layer_map: str | Path | None = None,
    tech_lib: str | None = None,
    cds_lib: str | Path | None = None,
    strmout_bin: str | Path | None = None,
    timeout_seconds: float = 300.0,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run local ``strmout`` via :func:`run_owned_process` and return output artifact metadata."""
    out_gds = Path(strm_file).expanduser().resolve()
    work_dir = Path(run_dir).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_strmout_command(
        library=library,
        top_cell=top_cell,
        strm_file=out_gds,
        view=view,
        run_dir=work_dir,
        layer_map=layer_map,
        tech_lib=tech_lib,
        cds_lib=cds_lib,
        strmout_bin=strmout_bin,
    )
    proc = run_owned_process(
        cmd,
        cwd=work_dir,
        timeout=timeout_seconds,
        progress_callback=progress_callback,
        watch_paths=[out_gds, work_dir],
        kill_tree=True,
    )
    return {
        "returncode": proc.returncode,
        "strm_file": str(out_gds),
        "exists": out_gds.is_file(),
        "size_bytes": out_gds.stat().st_size if out_gds.is_file() else 0,
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
    }
