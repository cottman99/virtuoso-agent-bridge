"""Pure-stdlib CDF parameter filter loading, reading, and non-saving updates.

Adapted from ``virtuoso_bridge.schematic.params``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from ...paths import cdf_filters_override_path
from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise

_DEFAULT_FILTERS_FILE = Path(__file__).resolve().with_name("cdf_param_filters.json")


def load_cdf_filters(override_path: Path | None = None) -> dict[str, Any]:
    """Load generic JSON CDF filters merged with optional user override file."""
    data = json.loads(_DEFAULT_FILTERS_FILE.read_text(encoding="utf-8"))
    user_file = override_path or cdf_filters_override_path()
    if user_file.is_file():
        with suppress(OSError, ValueError):
            custom = json.loads(user_file.read_text(encoding="utf-8"))
            if isinstance(custom, Mapping):
                if custom.get("fallback"):
                    data["fallback"] = custom["fallback"]
                custom_libs = custom.get("libraries")
                if isinstance(custom_libs, Mapping):
                    libs = data.setdefault("libraries", {})
                    for lib_name, cell_map in custom_libs.items():
                        if isinstance(cell_map, Mapping):
                            libs.setdefault(lib_name, {}).update(cell_map)
    return data


def filter_cdf_params(
    params: Mapping[str, Any],
    *,
    lib: str = "",
    cell: str = "",
    filters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Filter CDF parameters using allowlists for known libs or configured fallback."""
    cfg = filters or load_cdf_filters()
    libs = cfg.get("libraries") if isinstance(cfg, Mapping) else {}
    lib_cfg = libs.get(lib) if isinstance(libs, Mapping) else None
    allowed: list[str] | None = None
    if isinstance(lib_cfg, Mapping):
        if isinstance(lib_cfg.get(cell), list):
            allowed = [str(k) for k in lib_cfg[cell]]
        elif isinstance(lib_cfg.get("*"), list):
            allowed = [str(k) for k in lib_cfg["*"]]
    if allowed is not None:
        return {k: v for k, v in params.items() if k in allowed}
    return dict(params)


def read_instance_params(
    executor: Any,
    lib: str,
    cell: str,
    inst_name: str,
    *,
    view: str = "schematic",
    apply_filter: bool = True,
) -> dict[str, Any]:
    """Read live CDF parameter ``name -> value`` mapping for an instance."""
    skill = (
        "let((cv inst cdf) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        f'unless(cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        'unless(cv error("Cellview not found")) '
        f"inst = dbFindAnyInstByName(cv {q(inst_name)}) "
        'unless(inst error("Instance not found")) '
        "cdf = cdfGetInstCDF(inst) "
        "list(inst~>libName inst~>cellName "
        "foreach(mapcar p cdf~>parameters list(p~>name p~>value))))"
    )
    raw = eval_skill_or_raise(executor, skill)
    decoded = decode_skill_output(raw)
    if not isinstance(decoded, list) or len(decoded) < 3:
        return {}
    master_lib = str(decoded[0] or "")
    master_cell = str(decoded[1] or "")
    pairs = decoded[2] if isinstance(decoded[2], list) else []
    params: dict[str, Any] = {}
    for row in pairs:
        if isinstance(row, list) and len(row) >= 2 and row[0]:
            params[str(row[0])] = row[1]
    if apply_filter:
        return filter_cdf_params(params, lib=master_lib, cell=master_cell)
    return params


def update_instance_params(
    executor: Any,
    lib: str,
    cell: str,
    inst_name: str,
    updates: Mapping[str, Any],
    *,
    view: str = "schematic",
    save: bool = False,
) -> dict[str, Any]:
    """Update CDF instance parameters in Virtuoso memory; NEVER auto-saves unless ``save=True``."""
    assigns: list[str] = []
    for k, v in updates.items():
        if isinstance(v, bool):
            val_lit = "t" if v else "nil"
        elif isinstance(v, (int, float)):
            val_lit = repr(v)
        else:
            val_lit = q(str(v))
        assigns.append(
            f"let((p) p = cdfFindParamByName(cdf {q(str(k))}) "
            f"when(p p~>value = {val_lit} "
            "when(p~>callback errset(evalstring(p~>callback) nil))))"
        )
    save_expr = "dbSave(cv)" if save else "nil"
    skill = (
        "let((cv inst cdf) "
        f'cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} "schematic" "a") '
        'unless(cv error("Cellview not writable")) '
        f"inst = dbFindAnyInstByName(cv {q(inst_name)}) "
        'unless(inst error("Instance not found")) '
        "cdf = cdfGetInstCDF(inst) "
        + " ".join(assigns)
        + f" {save_expr} list(nil 'ok t 'modified dbIsCellViewModified(cv)))"
    )
    raw = eval_skill_or_raise(executor, skill)
    decoded = decode_skill_output(raw)
    return {
        "updated": list(updates.keys()),
        "saved": bool(save),
        "raw": decoded,
    }
