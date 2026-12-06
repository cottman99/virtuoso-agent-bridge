# virtuoso-agent-bridge

Zero-dependency Cadence Virtuoso, Maestro, ViVA, Library Manager, and Spectre Protocol v2 bridge implementing `eda-bridge-runtime`.

## Architecture

- **Pure-stdlib Core + `eda-bridge-runtime` Kernel Boundary**: Zero third-party runtime dependencies (`>= 3.10` server, `>= 3.9` UDS daemon sidecar), compatible with `eda-bridge-runtime`'s remote SSH `build_stdlib_bundle()` kernel subset.
- **UI & `Copy for AI` SKILL Integration (`skill_assets/`)**:
  - **Schematic & Symbol** (edit + read-only): `deRegUserTriggers` (`postInstallTrigger`) + `schGetPopUpMenu`/`schGetViewPopUpMenu` deduplicated by `hiMenu` handle across 18 categories, plus Menu Builder Navigator entries and `"Schematics"`/`"Symbol"` BindKeys.
  - **Layout L/XL/EXL**: Official Menu Builder (`mbRegisterAction` + `mbSetContextData` on `"maskLayout"` `"Navigator Canvas"` only) + `"Layout"` / `"Virtuoso XL"` / `"VLS-EXL"` / `"VLS-MXL"` BindKeys.
  - **ADE Explorer / Assembler (Maestro)**: Non-destructive anti-overwrite History (`axlGetDataViewHistoryUserMenu`) & Results (`axlGetCustomOutputResultMenu`) hooks (`chain` / `preserve` / `override` / `off`), `maeGetResultsViewSelectedCellsDetails`, `"EDA Agent"` banner, and `"adexl"` BindKey (`eda = "maestro"`).
  - **ViVA & Library Manager & CIW**: `awvInitWindowFunctionAdd` + `awvGetHiWindow`, `"vivaGraph"` / `"vivaBrowser"` / `"vivaCalculator"` BindKeys, flat `cdsLibMgr.il` (`LCVltcv` -> `VabLibMgrCopyCB`), CIW `Copy Session Context for AI`, and dual X11 clipboard (`hiSetClipboard` + async `text/html` sidecar).
- **Protocol v2 13 Operations**:
  - **Fast Lane (9 ops, `<30 ms`, disk-only)**: `bridge.info`, `context.list`, `context.get`, `docs.status`, `docs.query`, `docs.get`, `docs.symbol`, `job.status`, `job.cancel`.
  - **Exec Lane (4 ops, session-pinned `(pid, sock)`)**: `eda.inspect`, `eda.live_patch` (never auto-`dbSave`), `eda.rollback` (honest `delete_branch` / modal-free `dbReopen("r")` `revert_unsaved` / `manual_undo`), and `eda.copy_solve` (`copy_solve` isolated runs + `background` runs for Spectre/OCEAN via `run_owned_process` + `os.killpg` cancellation).

## Quick Start

```powershell
# Inspect environment, Cadence installations, docs, addon, and active sessions
virtuoso-agent doctor --pretty

# Install SKILL addon + managed ~/.cdsinit block + Codex skill (dry-run first)
virtuoso-agent setup --dry-run
virtuoso-agent setup --with-libmgr

# Serve Protocol v2 over stdio
virtuoso-agent runtime serve
```
