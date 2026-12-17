# Changelog

## 0.6.0a8 - 2026-12-17

- Combine schematic instances and ViVA traces in one question. Install the matching 0.6.0a8 Runtime on the controller and use the updated JLCEDA companion guide.

## 0.6.0a7 - 2026-12-15

- Use the updated Runtime for remote Copy for AI and reconnects. Confirm the selected schematic instances or ViVA trace before sending.

## 0.6.0a6.post1 - 2026-12-13

- Capture a selected IC25.1 point marker from the active waveform window. Verified with one selected marker and 51 visible traces. The shared runtime stays at 0.6.0a6.

## 0.6.0a6 - 2026-12-12

- Resolve the ViVA menu frame to its own waveform window before copying selected traces. Verified on IC25.1 with two visible signals and one selected trace. Correct the doctor command in both READMEs.

## 0.6.0a5 - 2026-12-12

- Separate selected ViVA traces and markers from visible plots. Preserve browser and calculator context, and bind Maestro inspection to the intended session.

## 0.6.0a4 - 2026-12-10

- **Bilingual README alignment & stale benchmark removal**: Align `README.md` and `README.zh-CN.md` with `v0.6.0a4` (`save_policy`, retired programmatic `eda.rollback`, cached Finder FTS5 docs index, JLCEDA companion link), remove outdated IC25.1 benchmark numbers pending re-benchmarking, and bump `eda-bridge-runtime>=0.6.0a4,<0.7`.

## 0.6.0a3 - 2026-12-10

- **Hot docs query caching**: Cache Finder `.fnd` index per `docs_root` in memory so warm queries skip full directory walks (with explicit `refresh=True` support) and eliminate double walks in `status()`.
- **Public MCP SKILL/YAML alignment**: Align `SKILL.md` and `agents/openai.yaml` to public MCP tool names (`eda.context`/`eda.docs`/`eda.run`/`eda.job`) and `save_policy`; depend on `eda-bridge-runtime>=0.6.0a3,<0.7`.

## 0.6.0a2 - 2026-12-09

- **Eliminate fake-success `eda.copy_solve` & wire `executor_ref`**: Route `executor_ref="spectre"|"ocean"` to real `SpectreRunner` / `run_ocean_script` execution and raise explicit `unsupported_execution` instead of writing `solve_task.il` without running a solver.
- **Fix `branch_name` context binding & conflict/dirty guards**: Conflict-fail on existing branch cellviews, refuse silent disk-copy on dirty source cellviews, verify edit-context binding before executing SKILL, and preserve failed branches instead of auto-deleting.
- **Retire in-place programmatic rollback & add 3-mode `save_policy`**: Support single-cellview `auto_save`, report `source_disk_state` / `target_dirty` / `save_result` / `partial_mutation_possible`, and depend on `eda-bridge-runtime>=0.6.0a2,<0.7`.

## 0.6.0a1 - 2026-12-06

Initial public pre-release of **Virtuoso Agent Bridge** implementing **EDA Bridge Runtime Protocol v2** (`eda-bridge.protocol/v2`) for **Cadence Virtuoso IC25.1 & IC6.1.8**.

### Highlights
- **Pure-stdlib Protocol v2 Server & Standalone Python 3.9+ UDS Sidecar**: Zero third-party runtime dependencies; `virtuoso-agent addon install` vendors pure-stdlib `vab_unix_socket.py` and `vab_clipboard.py` into `~/.virtuoso-agent/addon/` so `/usr/bin/python3 -I` runs cleanly with `LD_LIBRARY_PATH` / `LD_PRELOAD` stripped, serving a `0o600` Unix Domain Socket protected by Linux `SO_PEERCRED` UID checks and per-session auth tokens.
- **Empirically Verified Non-Destructive UI Integration (`skill_assets/`)**:
  - **Schematic & Symbol (Edit + Read-Only)**: `deRegUserTriggers` (`postInstallTrigger`) + `schGetPopUpMenu` / `schGetViewPopUpMenu` deduplicated across all 18 edit + 10 read-only popup handles via `hiInsertMenuItem` (preserving 100% of native `_mapCallback` handlers), plus official Menu Builder Navigator entries and `Ctrl+Shift+C` BindKeys.
  - **Layout L / XL / EXL (Edit + Read-Only)**: Single official Menu Builder registration on `"maskLayout"` (`"Navigator Canvas"`), inherited cleanly by XL/EXL with zero duplicate items.
  - **Library Manager**: Official `cdsLibMgr.il` (`vabEdaAgentMenu` on `menuBar` + `"LCVltcv"` flat right-click popups calling `VabLibMgrCopyCB`).
  - **ADE Explorer / Assembler (Maestro)**: Anti-overwrite hooks on `axlGetDataViewHistoryUserMenu` and IC25.1 `axlGetCustomOutputResultMenu` (`chain` / `preserve` / `override` / `off`), `maeGetResultsViewSelectedCellsDetails`, and honest Setup DB context capture.
  - **ViVA & CIW**: `awvInitWindowFunctionAdd` + `awvGetHiWindow`, deferred `VAB_EnsureCIWMenu()`, and async dual-format X11 clipboard (`UTF8_STRING` + `text/html`).
- **13 Protocol v2 Operations & Honest Rollback**:
  - **Fast Lane (9 ops, zero CIW round-trip)**: `bridge.info`, `context.list`, `context.get` (1s/ns mtime staleness accuracy), `docs.status`, `docs.query`, `docs.get`, `docs.symbol` (local Cadence SKILL Finder SQLite FTS5 + HTML manual extraction), `job.status`, `job.cancel`.
  - **Exec Lane (4 ops, session-pinned `(pid, sock)`)**: Read-only `eda.inspect`, in-memory `eda.live_patch` (never auto-`dbSave`), honest 3-way `eda.rollback` (`delete_branch` / modal-free `dbReopen("r")` `revert_unsaved` / `manual_undo`), and detached `eda.copy_solve` (`background` / bounded isolated copies for Spectre & OCEAN with `os.killpg` cancellation).
- **Domain Readers & Spectre Runner**: Pure-stdlib domain modules for Schematic (CDF filtering & netlist), Layout (streamout/XStream), Symbol, Library, Maestro (SDB/runs/waveforms), and Spectre PSF/log parsing.
