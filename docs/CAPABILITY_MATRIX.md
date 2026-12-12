# Virtuoso Agent Bridge — Capability, Version & Boundary Matrix (`v0.6.0a6.post1`)

This document is the single source of truth for **Cadence Virtuoso / Maestro / ViVA / Spectre** capabilities, version/OS coverage, `Copy for AI` surface precision, and confirmed vendor API boundaries. It is updated as Cadence IC versions and bridge capabilities evolve.

## Status Legend

- **`✅ Verified`**: Exercised and confirmed against a real Cadence Virtuoso installation on the listed version and OS.
- **`🟡 Partial / Degraded`**: Works with an explicit, honest degradation or narrower scope.
- **`🧪 Day-0 / Unverified`**: Implemented against official SKILL/API specs, pending live verification on that target version/OS.
- **`⛔ Vendor Limit`**: Confirmed upstream Cadence SKILL / UI boundary (with exact technical evidence below).
- **`➖ N/A`**: Not applicable to this version or platform.

---

## 1. Cadence IC Version × OS Support

| Cadence Version | Linux EDA Host | Windows / macOS Controller (SSH) | Notes |
| :--- | :---: | :---: | :--- |
| **Virtuoso Studio IC25.1** | ✅ Verified | ✅ Verified | Full UI hooks incl. IC25.1 Maestro Results cell right-click (`maeGetResultsViewSelectedCellsDetails`), `0o600` UDS sidecar, Spectre/OCEAN |
| **Virtuoso IC6.1.8** | ✅ Verified | ✅ Verified | Full Schematic/Symbol/Layout/LibMgr/ViVA/Maestro History hooks + Finder SKILL FTS5 docs (9,373 symbols) |
| **Windows Native Virtuoso** | ➖ N/A | ➖ N/A | Cadence Virtuoso runs on Linux; Windows/macOS laptops connect via SSH Worker Kernel |

---

## 2. `Copy for AI` Surface, Entry Point & Selection Precision

| Virtuoso Surface | Supported Entry Points | Extracted Elements & Precision | IC25.1 | IC6.1.8 |
| :--- | :--- | :--- | :---: | :---: |
| **Schematic & Symbol (Edit + Read-Only)** | Canvas right-click (18 edit + 10 read-only popups), Navigator right-click, `EDA Agent` menu, `Ctrl+Shift+C` | Selected instances, wires, pins, labels, hierarchy (`geGetSelSet` / `hsmGetSelectedSet`), Edit-in-Place context | ✅ Verified | ✅ Verified |
| **Layout L / XL / EXL (Edit + Read-Only)** | Canvas right-click (Menu Builder), Navigator right-click, `EDA Agent` menu, `Ctrl+Shift+C` | Shapes, instances, mosaics, vias, pins, nets (`geGetSelSet`), zero duplicate menu items | ✅ Verified | ✅ Verified |
| **Library Manager** | Library / Cell / View / Category / File right-click, `EDA Agent` menu | Exact 6-arg `(menuName lib cell view file cat)` via `cdsLibMgr.il` | ✅ Verified | ✅ Verified |
| **Maestro — History** | **History right-click**, `EDA Agent` menu, `Ctrl+Shift+C` | Exact clicked `historySDB` point, results path, checkpoint tests/corners, `maestro_session` | ✅ Verified | ✅ Verified |
| **Maestro — Results Table** | **Results cell right-click**, `EDA Agent` menu, `Ctrl+Shift+C` | Exact selected Results cells via `maeGetResultsViewSelectedCellsDetails`, `maestro_session` | ✅ Verified | 🟡 Partial / Degraded |
| **Maestro — Data View Left Tree** | `EDA Agent` menu, `Ctrl+Shift+C` | Session SetupDB summary (`Tests` / `Corners` / `Vars` / `Outputs`); does not guess Qt tree highlights | 🟡 Partial / Degraded | 🟡 Partial / Degraded |
| **ViVA (`vivaGraph` / `vivaBrowser` / `vivaCalculator`)** | **`EDA Agent` banner menu**, **`Ctrl+Shift+C`** | Selected traces (`awvGetSelectedTraceWaveforms`), selected markers, separate counts for visible waves and X/Y markers, Results Browser signals, Calculator buffer; auto-detects surface | ✅ Verified | ✅ Verified |
| **ViVA Waveform Canvas Right-Click** | — | Not available (use banner menu or `Ctrl+Shift+C`) | ⛔ Vendor Limit | ⛔ Vendor Limit |
| **CIW (Command Interpreter Window)** | `EDA Agent` menu, `Ctrl+Shift+C` | Active session PID, `DISPLAY`, version, working directory | ✅ Verified | ✅ Verified |

---

## 3. Execution, `save_policy`, Solvers & Docs (`Protocol v2`)

| Capability | Mechanism | Status | Boundary / Contract |
| :--- | :--- | :---: | :--- |
| **Read-Only Inspect (`eda.inspect`)** | Session-pinned `(pid, sock)` SKILL eval (`0o600` UDS + `SO_PEERCRED` + token) & structured domain readers (`schematic_summary`, `schematic_params`, `layout_summary`, `symbol_summary`, `maestro_snapshot`) | ✅ Verified | Strictly read-only; `maestro_snapshot` binds exact `maestro_session` from context metadata |
| **Live Edit (`eda.run mode="live"`)** | Session-pinned SKILL edit + optional conflict-guarded `branch_name` cellview copy | ✅ Verified | Governed by persistent 3-mode `save_policy`: `user_approval` (default, never calls `dbSave`), `agent_decided`, or `auto_save` (single-cellview save); refuses blind writes on `ambiguous_session` |
| **Programmatic Rollback (`eda.rollback`)** | Retired | ⛔ Vendor Limit | Explicitly returns `unsupported_operation`; engineers use native Virtuoso Undo or explicit `branch_name` / `copy_solve` |
| **Background / Isolated Solve (`eda.run`)** | Detached **Spectre** (`executor_ref="spectre"`, PSF/log parser) & **OCEAN** (`executor_ref="ocean"`) | ✅ Verified | Zero-copy `mode="background"` or bounded `mode="copy_solve"` (max 3 copies); `job.cancel` reaps process group via `os.killpg` |
| **Local Finder Docs (`eda.docs`)** | Hot-cached local SQLite FTS5 index built from `.fnd`, `api_more_info.tgf`, and local HTML manuals | ✅ Verified | Private Cadence docs never leave the Linux EDA host |

---

## 4. Confirmed Vendor Hard Limits

| Boundary | Status | Official Evidence |
| :--- | :---: | :--- |
| **ViVA Waveform Canvas Right-Click Menu** | ⛔ Vendor Limit | Official `vivaxlskill` documentation provides `awvInitWindowFunctionAdd` + `awvGetHiWindow` for banner menu (`hiInsertBannerMenu`) and BindKey (`Ctrl+Shift+C`) customization, with no public SKILL hook for ViVA graph canvas right-click popups. |
| **Maestro Data View Left-Tree Row Selection** | ⛔ Vendor Limit | Official `maeSKILLref` / `adexlSKILLref` exposes `axlGetDataViewHistoryUserMenu` (History), `axlGetCustomOutputResultMenu` (Results), and `maeGetResultsViewSelectedCellsDetails` (Results cells), but no public SKILL API to query highlighted rows in the Qt Data View left tree. Fragile Qt `LD_PRELOAD` injection is deliberately avoided. |
