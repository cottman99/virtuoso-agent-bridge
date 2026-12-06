"""Library Manager library/cell/view query and copy operations via SKILL.

Adapted from ``virtuoso_bridge.library.management`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License).
"""

from __future__ import annotations

from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise


def list_libraries(executor: Any) -> list[dict[str, Any]]:
    """Return list of configured DFII libraries ``{name, readPath}``."""
    skill = "foreach(mapcar lib ddGetLibList() list(lib~>name ddGetObjReadPath(lib)))"
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    if not isinstance(dec, list):
        return []
    return [
        {"name": str(row[0] or ""), "read_path": row[1]}
        for row in dec
        if isinstance(row, list) and len(row) >= 2
    ]


def list_cells(executor: Any, lib: str) -> list[str]:
    """Return sorted cell names in library ``lib``."""
    skill = f"let((l) l = ddGetObj({q(lib)}) if(l then sort(l~>cells~>name 'alphalessp) else nil))"
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return [str(c) for c in dec if c] if isinstance(dec, list) else []


def list_cellviews(executor: Any, lib: str, cell: str) -> list[str]:
    """Return view names for ``lib/cell``."""
    skill = (
        f"let((c) c = ddGetObj({q(lib)} {q(cell)}) "
        "if(c then sort(c~>views~>name 'alphalessp) else nil))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return [str(v) for v in dec if v] if isinstance(dec, list) else []


def copy_cellview(
    executor: Any,
    src_lib: str,
    src_cell: str,
    src_view: str,
    dst_lib: str,
    dst_cell: str,
    dst_view: str,
    *,
    overwrite: bool = False,
) -> bool:
    """Copy a cellview via ``dbCopyCellView`` + ``dbSave`` on destination."""
    ov = "t" if overwrite else "nil"
    skill = (
        "let((src dst) "
        f'src = dbOpenCellViewByType({q(src_lib)} {q(src_cell)} {q(src_view)} nil "r") '
        'unless(src error("Source cellview not found")) '
        f"dst = dbCopyCellView(src {q(dst_lib)} {q(dst_cell)} {q(dst_view)} nil nil {ov}) "
        "if(dst then dbSave(dst) t else nil))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return bool(dec)


def delete_cellview(executor: Any, lib: str, cell: str, view: str) -> bool:
    """Close/purge open memory copy and delete one cellview via ``ddDeleteObj``."""
    skill = (
        "let((cv obj) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        "when(cv dbPurge(cv)) "
        f"obj = ddGetObj({q(lib)} {q(cell)} {q(view)}) "
        "if(obj then ddDeleteObj(obj) else nil))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return bool(dec)
