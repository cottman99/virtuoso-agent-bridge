---
name: virtuoso-agent-bridge
description: >-
  Operate an exact Cadence Virtuoso DFII, Maestro (ADE Explorer/Assembler), or ViVA session
  and execute Protocol v2 Fast Lane / Exec Lane operations via eda-bridge-runtime: Copy for AI
  context resolution (eda://c/context-id), disk-only context & SKILL docs lookup, live
  SKILL inspection/edits with explicit save policies, and isolated Spectre/OCEAN copy_solve or
  background simulations.
---

# Virtuoso Agent Bridge

Use `eda-bridge-runtime` Protocol v2 (`virtuoso-agent runtime serve`) by default when inspecting,
editing, or simulating Cadence Virtuoso / Maestro / Spectre targets.

## Execution Contract

1. **Resolve Context First (Fast Lane, `<30 ms`, zero CIW touch)**:
   - When the user pastes `[Virtuoso@...](eda://c/<id>)`, `[Maestro@...](eda://c/<id>)`, or
     `mcp-resource://...`, resolve it immediately with `eda.context(action="resolve")`;
     use `eda.context(action="recent")` to list captured contexts.
   - For unfamiliar or uncertain APIs, use `eda.docs` (actions `status`, `query`, `symbol`,
     or `get`) to check exact IC Finder (`.fnd`) signatures and manual pages.

2. **Pin Session Explicitly (Exec Lane)**:
   - Use `session.pid`, `session.sock`, and `session.display` from the resolved context when
     issuing `eda.inspect` or `eda.run(mode="live")`.
   - Never guess across multiple open Virtuoso sessions without pinning `(pid, sock)`.
   - Respect `stale_context` warnings when disk files changed after the user copied context.

3. **Live Edits and Saving**:
   - Follow the current connection's `save_policy`.
   - `save_policy="user_approval"` (default) and `"agent_decided"` never automatically call `dbSave`.
   - `save_policy="auto_save"` saves only after code and optional validation succeed and the
     current edit target is verified. Save failure is reported separately; code is never retried.
   - Read `source_disk_state` (`changed` / `unchanged` / `unknown`), `target_dirty`
     (boolean or null), and `save_result` (`saved` / `not_saved` / `failed` / `unknown`) independently.
   - Branches require a clean source and a new destination; the editor is bound to the branch
     before running user code. Failure preserves the branch and scene and reports
     `partial_mutation_possible` once user code starts.
   - In-place programmatic rollback is retired;
     `eda.job(action="rollback")` returns `unsupported_operation`.

4. **Background & Isolated Simulation (`copy_solve` vs `background`)**:
   - Choose isolation according to the task. Use `eda.run(mode="copy_solve")` for Spectre
     netlists or OCEAN scripts when isolation from user work directories is needed
     (retains up to 3 isolated sandboxes under `~/.virtuoso-agent/isolated_runs`).
   - Use `eda.run(mode="background")` (`isolate_copy=False`) when running explicitly in-place.
   - Cancel active simulation jobs with `eda.job(action="cancel")` to terminate the full
     process tree (`os.killpg`).

   - Pass `executor_ref="spectre"` or `"ocean"` with `code` to execute inline solver input.
     `solver` remains an alias; netlist/ocean_script paths and command lists are also supported.
     Code without a supported execution route returns `unsupported_execution`.
