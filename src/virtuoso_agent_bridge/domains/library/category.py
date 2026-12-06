"""Library category (``.TopCat``) management helpers via SKILL ``ddCat*`` APIs.

Adapted from ``virtuoso_bridge.library.category`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise


def list_categories(executor: Any, lib: str) -> list[str]:
    """List category names inside library ``lib``."""
    skill = f"let((l) l = ddGetObj({q(lib)}) if(l then ddCatGetLibCats(l) else nil))"
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return [str(x) for x in dec if x] if isinstance(dec, list) else []


def list_category_cells(executor: Any, lib: str, category: str) -> list[str]:
    """List member cell names in ``lib/category``."""
    skill = (
        "let((l cat) "
        f"l = ddGetObj({q(lib)}) "
        f'cat = when(l ddCatOpen(l {q(category)} "r")) '
        "prog1(when(cat ddCatGetCatMembers(cat)) when(cat ddCatClose(cat))))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    if not isinstance(dec, list):
        return []
    cells: list[str] = []
    for item in dec:
        if isinstance(item, list) and item:
            cells.append(str(item[0]))
        elif isinstance(item, str):
            cells.append(item)
    return cells


def create_category(executor: Any, lib: str, category: str) -> bool:
    """Create a category in library ``lib``."""
    skill = (
        "let((l cat) "
        f"l = ddGetObj({q(lib)}) "
        f'cat = when(l ddCatOpen(l {q(category)} "w")) '
        "when(cat ddCatSave(cat) ddCatClose(cat) t))"
    )
    return bool(decode_skill_output(eval_skill_or_raise(executor, skill)))


def add_cells_to_category(
    executor: Any,
    lib: str,
    category: str,
    cells: Sequence[str],
) -> bool:
    """Add cell names to library ``category``."""
    adds = " ".join(f'ddCatAddItem(cat {q(str(c))} "cell")' for c in cells)
    skill = (
        "let((l cat) "
        f"l = ddGetObj({q(lib)}) "
        f'cat = when(l ddCatOpen(l {q(category)} "a")) '
        f"when(cat {adds} ddCatSave(cat) ddCatClose(cat) t))"
    )
    return bool(decode_skill_output(eval_skill_or_raise(executor, skill)))


def delete_category(executor: Any, lib: str, category: str) -> bool:
    """Delete library ``category``."""
    skill = f"let((l) l = ddGetObj({q(lib)}) when(l ddCatDestroy(l {q(category)})))"
    return bool(decode_skill_output(eval_skill_or_raise(executor, skill)))
