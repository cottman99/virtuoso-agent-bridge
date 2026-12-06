"""Shared SKILL operation builders for ``virtuoso-agent-bridge``.

Adapted from ``virtuoso_bridge.virtuoso.ops`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License; see THIRD_PARTY_NOTICES.md), extended with modal-free revert and
branch lifecycle builders for Protocol v2.
"""

from __future__ import annotations

from collections.abc import Iterable


def escape_skill_string(value: str) -> str:
    """Escape a Python string for use inside a SKILL string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def q(value: str) -> str:
    """Wrap a Python string as a quoted and escaped SKILL literal."""
    return f'"{escape_skill_string(value)}"'


def default_view_type_for(view: str) -> str:
    """Map a logical Virtuoso view name to its Cadence viewType."""
    normalized = (view or "").strip().lower()
    if normalized.startswith("layout"):
        return "maskLayout"
    if normalized == "schematic":
        return "schematic"
    if normalized == "symbol":
        return "schematicSymbol"
    if normalized == "maestro":
        return "maestro"
    return view


def skill_point(x: float, y: float) -> str:
    """Render a SKILL 2D point literal."""
    return f"'({x:.3f} {y:.3f})"


def skill_point_list(points: Iterable[tuple[float, float]]) -> str:
    """Render a SKILL list of 2D point literals."""
    rendered = " ".join(f"({x:.3f} {y:.3f})" for x, y in points)
    return f"'({rendered})"


def open_cell_view(
    lib: str,
    cell: str,
    *,
    view: str = "layout",
    view_type: str | None = None,
    mode: str = "a",
) -> str:
    """Build SKILL to open and bind a target cellview to ``cv``."""
    resolved_view_type = view_type or default_view_type_for(view)
    return (
        f"cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} {q(resolved_view_type)} {q(mode)})"
    )


def open_window(
    lib: str,
    cell: str,
    *,
    view: str = "layout",
    view_type: str | None = None,
    mode: str = "a",
) -> str:
    """Build SKILL to open or focus an existing Virtuoso window for one cellview."""
    elib = q(lib)
    ecell = q(cell)
    eview = q(view)
    evtype = q(view_type or default_view_type_for(view))
    emode = q(mode)
    return (
        "let((existing window) "
        "existing = nil "
        "foreach(w hiGetWindowList() "
        "let((cv) cv = w~>cellView "
        f"when(cv && cv~>libName == {elib} && cv~>cellName == {ecell} && cv~>viewName == {eview} "
        "existing = w))) "
        "if(existing then hiRaiseWindow(existing) window = existing "
        f"else window = geOpen(?lib {elib} ?cell {ecell} ?view {eview} "
        f"?viewType {evtype} ?mode {emode})) "
        "window)"
    )


def save_current_cellview() -> str:
    """Build SKILL to save the bound or active edit cellview."""
    return (
        "let((rbCv) "
        "rbCv = if(boundp('cv) && cv then cv else geGetEditCellView()) "
        "if(rbCv then dbSave(rbCv) else nil))"
    )


def close_current_cellview() -> str:
    """Build SKILL to close the bound or active edit cellview."""
    return (
        "let((rbCv) "
        "rbCv = if(boundp('cv) && cv then cv else geGetEditCellView()) "
        "if(rbCv then dbClose(rbCv) else nil))"
    )


def clear_current_layout() -> str:
    """Build SKILL to delete all visible shapes in the active layout editor."""
    return (
        'progn(pteSetAllVisible(?mode "All" ?panel "Layers") '
        "selectedFigs = geSelectAllFig() "
        "when(selectedFigs leHiDelete()) "
        "when(hiGetCurrentWindow() errset(hiRedraw(hiGetCurrentWindow()) nil)) "
        '"Deleted all shapes")'
    )


def inspect_cellview_state(lib: str, cell: str, view: str) -> str:
    """Return a DPL-like SKILL snapshot inspecting one cellview's live memory state."""
    return (
        "let((win cv mod fileName instCount netCount shapeCount) "
        "win = hiGetCurrentWindow() "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        "when(!cv && win && win~>cellView "
        f"when(win~>cellView~>libName == {q(lib)} && win~>cellView~>cellName == {q(cell)} "
        f"&& win~>cellView~>viewName == {q(view)} cv = win~>cellView)) "
        f'when(!cv cv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r")) '
        "if(cv then "
        "mod = dbIsCellViewModified(cv) "
        "fileName = cv~>fileName "
        "instCount = length(cv~>instances) "
        "netCount = length(cv~>nets) "
        "shapeCount = length(cv~>shapes) "
        "list(nil 'found t 'lib cv~>libName 'cell cv~>cellName 'view cv~>viewName "
        "'mode cv~>mode 'modified mod 'file fileName "
        "'instances instCount 'nets netCount 'shapes shapeCount) "
        "else list(nil 'found nil)))"
    )


def revert_cellview_unsaved(lib: str, cell: str, view: str) -> str:
    """Modal-free revert of unsaved edits via ``dbReopen(cv \"r\")`` + ``dbRefreshCellView``.

    Reopening in ``"r"`` before ``dbRefreshCellView`` discards dirty memory cleanly without
    modal dialogs, then restores ``"a"`` editability when originally writable.
    """
    return (
        "let((cv origMode ok method newCv) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        "if(!cv then list(nil 'ok nil 'reason \"cellview_not_open\") "
        "else "
        "origMode = cv~>mode "
        'method = "dbReopen+dbRefreshCellView" '
        'errset(dbReopen(cv "r") t) '
        "ok = car(errset(dbRefreshCellView(cv) t)) "
        f"newCv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(view)}) "
        "when(!ok && cv car(errset(dbPurge(cv) t)) "
        f'newCv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(view)} nil "r") '
        'ok = (if newCv t nil) method = "dbPurge+reopen") '
        'when(newCv && member(origMode \'("a" "w")) '
        'errset(dbReopen(newCv "a") t)) '
        "when(hiGetCurrentWindow() errset(hiRedraw(hiGetCurrentWindow()) nil)) "
        "list(nil 'ok (if ok t nil) 'method method 'origMode origMode)))"
    )


def create_branch_cellview(
    lib: str,
    cell: str,
    src_view: str,
    branch_view: str,
    *,
    view_type: str | None = None,
) -> str:
    """Copy a cellview into ``branch_view`` for isolated editing without clobbering base."""
    vtype = q(view_type or default_view_type_for(src_view))
    return (
        "let((srcCv dstObj dstCv) "
        f'srcCv = dbOpenCellViewByType({q(lib)} {q(cell)} {q(src_view)} {vtype} "r") '
        "if(!srcCv then list(nil 'ok nil 'reason \"source_not_found\") "
        "else "
        f"dstCv = dbCopyCellView(srcCv {q(lib)} {q(cell)} {q(branch_view)} nil nil t) "
        "if(dstCv then dbSave(dstCv) list(nil 'ok t 'branchView dstCv~>viewName) "
        "else list(nil 'ok nil 'reason \"copy_failed\"))))"
    )


def delete_branch_cellview(lib: str, cell: str, branch_view: str) -> str:
    """Close windows, purge memory, and delete an agent-created branch cellview."""
    return (
        "let((cv ddObj closed purged deleted) "
        "closed = 0 "
        "foreach(w hiGetWindowList() "
        "when(w~>cellView && w~>cellView~>libName == "
        f"{q(lib)} && w~>cellView~>cellName == {q(cell)} "
        f"&& w~>cellView~>viewName == {q(branch_view)} "
        "errset(hiCloseWindow(w) t) closed = closed + 1)) "
        f"cv = dbFindOpenCellView(ddGetObj({q(lib)}) {q(cell)} {q(branch_view)}) "
        "when(cv errset(dbPurge(cv) t) purged = t) "
        f"ddObj = ddGetObj({q(lib)} {q(cell)} {q(branch_view)}) "
        "when(ddObj deleted = errset(ddDeleteObj(ddObj) t)) "
        "list(nil 'ok (if deleted || !ddObj then t else nil) "
        "'closed closed 'purged (if purged then t else nil) "
        "'deleted (if deleted then t else nil)))"
    )
