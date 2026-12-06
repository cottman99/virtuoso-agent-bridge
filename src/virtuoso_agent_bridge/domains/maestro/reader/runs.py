"""Local Maestro history & simulation run artifact discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._parse_sdb import parse_maestro_sdb


def inspect_maestro_runs(maestro_dir_or_sdb: str | Path) -> dict[str, Any]:
    """Inspect Maestro ``maestro.sdb`` histories and local results/PSF directories."""
    root = Path(maestro_dir_or_sdb).expanduser().resolve()
    sdb_path = root / "maestro.sdb" if root.is_dir() else root
    base_dir = root if root.is_dir() else root.parent

    histories: list[dict[str, Any]] = []
    if sdb_path.is_file():
        parsed = parse_maestro_sdb(sdb_path)
        for hist in parsed.histories:
            entry = dict(hist)
            res = entry.get("results_dir")
            if isinstance(res, str) and res:
                res_path = Path(res)
                if not res_path.is_absolute():
                    res_path = base_dir / res_path
                entry["exists"] = res_path.exists()
                entry["resolved_path"] = str(res_path)
            histories.append(entry)

    results_dirs: list[str] = []
    results_root = base_dir / "results"
    if results_root.is_dir():
        for child in sorted(results_root.iterdir()):
            if child.is_dir():
                results_dirs.append(str(child))

    return {
        "sdb_path": str(sdb_path) if sdb_path.is_file() else None,
        "histories": histories,
        "results_dirs": results_dirs,
    }
