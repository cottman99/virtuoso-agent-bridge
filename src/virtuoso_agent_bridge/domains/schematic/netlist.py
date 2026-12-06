"""Local Spectre netlist generation via CIW ``asiCreateNetlist`` or ``ocean`` / ``si``.

Adapted from ``virtuoso_bridge.schematic.netlist``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from eda_bridge_runtime.kernel import run_owned_process

from ...discovery import discover_ocean_binary
from ...skill.ops import q
from .._exec import eval_skill_or_raise


def generate_spectre_netlist(
    lib: str,
    cell: str,
    view: str = "schematic",
    output_dir: str | Path = ".",
    *,
    executor: Any | None = None,
    timeout_seconds: float = 120.0,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> Path:
    """Generate a Spectre netlist (``input.scs``) locally via SKILL or ``ocean -nograph``."""
    out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if executor is not None:
        skill = (
            "let((sess netlistOk) "
            f'sess = asiCreateSession("spectre" ?name "vabNetlist_{cell}") '
            f"asiSetDesign(sess ?lib {q(lib)} ?cell {q(cell)} ?view {q(view)}) "
            f"asiSetNetlistDir(sess {q(str(out_dir))}) "
            "netlistOk = car(errset(createNetlist(?session sess) nil)) "
            "netlistOk)"
        )
        eval_skill_or_raise(executor, skill, timeout_seconds=timeout_seconds)
        netlist_file = out_dir / "input.scs"
        if not netlist_file.is_file():
            raise FileNotFoundError(f"Expected netlist not produced at {netlist_file}")
        return netlist_file

    ocean_bin = discover_ocean_binary()
    if ocean_bin is None:
        raise FileNotFoundError("Cannot generate netlist offline: 'ocean' binary not found.")

    ocn_script = out_dir / "_vab_netlist.ocn"
    ocn_script.write_text(
        "\n".join(
            [
                "simulator('spectre)",
                f"design({q(lib)} {q(cell)} {q(view)})",
                f"resultsDir({q(str(out_dir))})",
                "createNetlist(?recreateAll t)",
                "exit()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    run_owned_process(
        [str(ocean_bin), "-nograph", "-restore", str(ocn_script)],
        cwd=out_dir,
        timeout=timeout_seconds,
        progress_callback=progress_callback,
        watch_paths=[out_dir],
        kill_tree=True,
    )
    netlist_file = out_dir / "netlist" / "input.scs"
    if not netlist_file.is_file():
        netlist_file = out_dir / "input.scs"
    if not netlist_file.is_file():
        raise FileNotFoundError(f"OCEAN did not produce input.scs under {out_dir}")
    return netlist_file
