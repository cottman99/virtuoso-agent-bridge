---
name: virtuoso-agent-bridge
description: >-
  Operate an exact Cadence Virtuoso DFII, Maestro (ADE Explorer/Assembler), or ViVA session
  and execute Protocol v2 Fast Lane / Exec Lane operations via eda-bridge-runtime: Copy for AI
  context resolution (eda://c/<id>), disk-only context & SKILL docs lookup, live non-saving
  SKILL inspection/edits with honest 3-way rollback, and isolated Spectre/OCEAN copy_solve or
  background simulations.
---

# Virtuoso Agent Bridge

Use `eda-bridge-runtime` Protocol v2 (`virtuoso-agent runtime serve`) by default when inspecting,
editing, or simulating Cadence Virtuoso / Maestro / Spectre targets.

## Execution Contract

1. **Resolve Context First (Fast Lane, `<30 ms`, zero CIW touch)**:
   - When the user pastes `[Virtuoso@...](eda://c/<id>)`, `[Maestro@...](eda://c/<id>)`, or
     `mcp-resource://...`, resolve it immediately with `context.list` / `context.get`.
   - Use `docs.status` / `docs.query` / `docs.symbol` / `docs.get` to inspect exact IC Finder
     (`.fnd`) signatures and manual pages before writing SKILL code.

2. **Pin Session Explicitly (Exec Lane)**:
   - Use `session.pid`, `session.sock`, and `session.display` from the resolved context when
     issuing `eda.inspect`, `eda.live_patch`, or `eda.rollback`.
   - Never guess across multiple open Virtuoso sessions without pinning `(pid, sock)`.
   - Respect `stale_context` warnings when disk files changed after the user copied context.

3. **Safety & Honest Rollback**:
   - **Never auto-`dbSave`** during `eda.run(mode="live")` or `eda.live_patch`.
   - **Ask before saving**: a step that writes the person's open workspace to disk (`mode="background"`, or live code that saves or solves in place) returns `needs_approval` from `eda-bridge-runtime`. Say what will be saved and why, wait for their yes, then call again with `save_approved=true`; a saved edit leaves the no-prompt rollback path, so say that too. Offer `mode="copy_solve"` when they want their files untouched. Maestro/ADE netlists the saved cellview, so a rerun after a live edit needs that approval first; offer `branch_name` as the alternative that leaves the original cellview unsaved.
   - Reversible rollbacks follow the strict 3-way contract:
     - `delete_branch`: close branch window, `dbPurge`, `ddDeleteObj`.
     - `revert_unsaved`: modal-free `dbReopen(cv "r")` (restoring mode if needed) or `dbRefreshCellView`.
     - `manual_undo`: honestly refuse auto-discard if the user already had unsaved edits or Maestro UI state.

4. **Background & Isolated Simulation (`copy_solve` vs `background`)**:
   - Use `eda.run(mode="copy_solve")` (`isolate_copy=True`) for Spectre netlists or OCEAN scripts
     without mutating user work directories (retains up to 3 isolated sandboxes under `~/.virtuoso-agent/isolated_runs`).
   - Use `eda.run(mode="background")` (`isolate_copy=False`) when running explicitly in-place.
   - Cancel active simulation jobs with `job.cancel` to terminate the full process tree (`os.killpg`).
