# Virtuoso Agent Bridge

<p align="center">
  <img src="docs/assets/readme/logo.png" width="136" alt="Virtuoso Agent Bridge logo">
</p>

<p align="center">
  <strong>Right-click <em>Copy for AI</em> inside Cadence Virtuoso, Library Manager, or Maestro, paste one short <code>eda://c/…</code> link into any AI agent, and finish with session-pinned SKILL inspection, modal-free reversible live edits, or isolated Spectre &amp; OCEAN runs.</strong>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://github.com/cottman99/virtuoso-agent-bridge/releases/tag/v0.6.0a1"><img alt="GitHub Release" src="https://img.shields.io/github/v/release/cottman99/virtuoso-agent-bridge?include_prereleases&label=release"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue">
  <a href="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/virtuoso-agent-bridge"></a>
</p>

<p align="center">
  <img src="docs/assets/readme/virtuoso-dsh-capsule.png" alt="DeepSeek Harness composer showing native Virtuoso and Maestro blue inline capsules with green live EDA console pill" width="820">
</p>

**Virtuoso Agent Bridge (`v0.6.0a1`)** is an open-source, zero-dependency **Protocol v2 MCP automation bridge for Cadence Virtuoso**—covering **Schematic / Symbol**, **Layout L / XL / EXL**, **Library Manager**, **ADE Explorer / Assembler (Maestro)**, **ViVA**, and **Spectre / OCEAN** on **IC25.1** and **IC6.1.8**.

Paired with [EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime) (`>=0.6.0a1,<0.7`, Protocol v2), it connects **11 verified AI clients** (including **Codex Desktop & VS Code**, **DeepSeek Harness**, **Claude Desktop / Code**, **Gemini CLI**, **OpenCode**, and **VS Code Chat**) on **Windows, macOS, or Linux** laptops directly to your remote Linux Cadence Virtuoso sessions over passwordless SSH—while private PDKs, OpenAccess libraries, and Cadence SKILL Finder documentation stay strictly on the Linux EDA host.

---

## How It Works in 10 Seconds

```mermaid
flowchart LR
    A["1. Select in Virtuoso / LibMgr / Maestro\nRight-click: Copy for AI or Ctrl+Shift+C"] -->|"Atomic ~/.virtuoso-agent/contexts/id.json\n+ Dual X11 Clipboard (plain + text/html)"| B["2. Paste or @ in Any AI Client\nMix Virtuoso, Maestro, ADS & HFSS in one prompt"]
    B -->|"Protocol v2 over SSH / Local\nFast Lane (disk) + Exec Lane (0o600 UDS)"| C["3. Governed Virtuoso Execution\neda.inspect / eda.live_patch / eda.copy_solve"]
    C --> D["Session-Pinned (pid, sock) SKILL\nNever Auto-dbSave · Honest 3-Way Rollback\nIsolated Spectre / OCEAN + Local Finder Docs"]
```

- **Zero third-party dependencies**: Pure Python standard library (`>= 3.10` server, `>= 3.9` standalone UDS sidecar inside `~/.virtuoso-agent/addon/` running cleanly under system `/usr/bin/python3 -I` with `LD_LIBRARY_PATH` stripped so Cadence libs never clash).
- **Non-destructive UI hooks across every Cadence editor**: Appends **`Copy for AI`** cleanly without overwriting vendor menus, native `_mapCallback` handlers, or user `.cdsinit` callbacks (`chain` / `preserve` / `override` / `off` policy).
- **Dual-format X11 clipboard (`UTF8_STRING` + `text/html`)**: Instant pure-SKILL `hiSetClipboard` plus an async pure-stdlib `ctypes libX11` clipboard helper serving `text/html` simultaneously—turning pastes straight into native clickable cards in **Codex** and blue inline chips in **DeepSeek Harness (`DSH`)**.

---

## Visual Showcase

### 1. Native Cadence Virtuoso Studio IC25.1 Right-Click & Menu Bar Integration

| Schematic Editor L — Multi-Select Right-Click (`Copy for AI   Ctrl+Shift+C`) | Library Manager — `EDA Agent` Banner & Right-Click (`Copy for AI`) |
| :---: | :---: |
| ![Native Cadence Virtuoso Studio IC25.1 Schematic Editor showing EDA Agent menu bar and multi-select right-click Copy for AI Ctrl+Shift+C](docs/assets/readme/virtuoso-schematic-rightclick.png) | ![Native Cadence Virtuoso Studio IC25.1 Library Manager showing EDA Agent top menu and demo_rf_lib right-click Copy for AI](docs/assets/readme/virtuoso-libmgr-rightclick.png) |

> **Example engineering turn:**
> ```text
> You:   Inspect [Virtuoso@lab-ic · lna_demo · R1,C1](eda://c/e9f47650) and verify
>        the CDF parameters and netlist connectivity without saving.
> Agent: Resolves eda://c/e9f47650 via Fast Lane (zero CIW round-trip) →
>        pins exact (pid, sock) → runs read-only SKILL inspection (eda.inspect, ~1 ms) →
>        reports R1 (50 Ω), C1 (1.2 pF), L1 (4.7 nH), and full net connectivity.
> ```

### 2. Empirically Verified UI & Selection Surface Matrix (`IC25.1` & `IC6.1.8`)

Every hook below was verified directly on live `IC25.1` sessions and `IC6.1.8` metadata—no fragile Qt `LD_PRELOAD` hacks, no destructive menu replacement:

| Virtuoso Surface | `Copy for AI` Entry Point | Native Selection Readback | Implementation Mechanism |
| :--- | :--- | :--- | :--- |
| **Schematic & Symbol (Edit + Read-Only)** | Canvas right-click + Navigator right-click + `EDA Agent` menu + `Ctrl+Shift+C` | Selected instances, wires, pins, labels, hierarchy (`geGetSelSet` / `hsmGetSelectedSet`) | `deRegUserTriggers` (`postInstallTrigger`) + `schGetPopUpMenu` / `schGetViewPopUpMenu` deduplicated across **18 edit + 10 read-only** handles via `hiInsertMenuItem` (100% `_mapCallback` intact) + Menu Builder Navigator |
| **Layout L / XL / EXL (Edit + Read-Only)** | Canvas right-click + Navigator right-click + `EDA Agent` menu + `Ctrl+Shift+C` | Shapes, instances, pins, nets (`geGetSelSet`) | Official **Menu Builder** registered once on `"maskLayout"` (`"Navigator Canvas"`), inherited automatically by XL / EXL / read-only with zero duplicates |
| **Library Manager** | Library / Cell / View / Category / File right-click + `EDA Agent` menu | Exact 6-arg `(menuName lib cell view file cat)` | Official `cdsLibMgr.il` (`lmgrCreateMenu("vabEdaAgentMenu")` + `lmgrAddMenuItems("vabEdaAgentMenu" "LCVltcv" ...)`) calling `VabLibMgrCopyCB` |
| **ADE Explorer / Assembler (Maestro)** | **History** right-click + **IC25.1 Results** right-click + `EDA Agent` menu + `Ctrl+Shift+C` | History point (`historySDB`), IC25.1 Results cells (`maeGetResultsViewSelectedCellsDetails`), and honest setup DB summary (`Tests` / `Corners` / `Vars`) | Anti-overwrite hooks on `axlGetDataViewHistoryUserMenu` & `axlGetCustomOutputResultMenu` (`chain` default); never guesses Qt Data View row highlights |
| **ViVA Waveform Viewer** | `EDA Agent` banner menu + `Ctrl+Shift+C` (`vivaGraph` / `vivaBrowser` / `vivaCalculator`) | Selected traces, markers & RDB signals | `awvInitWindowFunctionAdd` + `awvGetHiWindow` |
| **CIW (Command Interpreter Window)** | `EDA Agent → Copy Session Context for AI` + `Ctrl+Shift+C` | Active session PID, `DISPLAY`, version, working directory | Deferred `VAB_EnsureCIWMenu()` after `.cdsinit` completes |

<p align="center">
  <img src="docs/assets/readme/v05-runtime-console.png" alt="EDA Bridge Runtime /ui management web console showing Connections, Active Jobs and Patches, and Recent Copies" width="760">
</p>

---

## Quick Start

Prerequisites: licensed **Cadence Virtuoso** (**IC25.1** or **IC6.1.8**) on Linux, system `/usr/bin/python3` (`>= 3.9`) for the UDS sidecar, Python `>= 3.10` for the Protocol v2 server. For pipx, make sure the chosen Python supports `venv` (typically `python3-venv` on Debian or Ubuntu).

### Option A — Remote Linux Cadence Server + Laptop AI Client (Recommended SSH Flow)

1. **On the Linux Cadence server**: install `virtuoso-agent-bridge` from the verified [GitHub Release wheel](https://github.com/cottman99/virtuoso-agent-bridge/releases/tag/v0.6.0a1) (which resolves `eda-bridge-runtime>=0.6.0a1,<0.7` automatically from PyPI) and wire the SKILL addon (`~/.virtuoso-agent/addon/`, managed `~/.cdsinit` block, and `~/cdsLibMgr.il`):

```console
pipx install --include-deps "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
virtuoso-agent setup --with-libmgr
virtuoso-agent doctor --pretty
```

*(Note: `v0.6.0a1` is distributed via GitHub Releases with [`SHA256SUMS`](https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/SHA256SUMS) until initial PyPI Trusted Publishing is enabled; `eda-bridge-runtime==0.6.0a1` is already published on PyPI. If a project workspace contains its own local `./.cdsinit`, include or load `~/.virtuoso-agent/addon/vab_init.il` once from your site or workspace `.cdsinit`.)*

2. **On your Windows, macOS, or Linux laptop**: With non-interactive SSH access in place, create and activate a Python 3.10+ virtual environment. Install the Runtime and Virtuoso bridge into the same environment so the Runtime can bundle the SSH Worker.

```console
python -m pip install "eda-bridge-runtime==0.6.0a1" "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
eda-runtime connect --ssh user@cadence-host --display :2
eda-runtime doctor --probe
```

Use the X11 display for your Virtuoso session in place of `:2`. If discovery does not select the intended Python, add `--remote-python /path/to/python3.11`. Check the connection for `reachable: true` and `bridge_version` in the `doctor` JSON output.

### Option B — Single Linux Workstation (AI Client + Virtuoso on One Machine)

```console
pipx install --include-deps "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
virtuoso-agent setup --with-libmgr
eda-runtime connect --local
eda-runtime doctor --probe
```

### Connect Any MCP Client

Add to **Codex**, **DeepSeek Harness**, **Claude Code / Desktop**, **VS Code Copilot**, **Cursor**, **Antigravity**, or any MCP host:

```json
{
  "mcpServers": {
    "eda-bridge-runtime": {
      "command": "eda-runtime",
      "args": ["mcp", "serve"]
    }
  }
}
```

### Clean Upgrades & CLI Utilities

```console
virtuoso-agent --pretty doctor
virtuoso-agent --pretty sessions list
virtuoso-agent --pretty contexts list
virtuoso-agent --pretty docs symbol dbReopen
virtuoso-agent addon status
virtuoso-agent addon uninstall
```

---

## Protocol v2 Operations & Safety Model

Virtuoso Agent Bridge implements all 13 canonical **Protocol v2** operations behind the 5 unified MCP tools (`eda.context`, `eda.docs`, `eda.inspect`, `eda.run`, `eda.job`):

- **Fast Lane (9 ops, `< 30 ms`, strictly disk-only — never touches CIW)**: `bridge.info`, `context.list`, `context.get`, `docs.status`, `docs.query`, `docs.get`, `docs.symbol`, `job.status`, `job.cancel`.
- **Exec Lane (4 ops, session-pinned `(pid, sock)` over `0o600` UDS with `SO_PEERCRED` + per-session token)**: `eda.inspect`, `eda.live_patch`, `eda.copy_solve`, `eda.rollback`.

| Execution Mode | What Happens in Virtuoso / Spectre | File Safety & Rollback Contract |
| :--- | :--- | :--- |
| **`eda.inspect`** | Read-only SKILL evaluation or domain reader (`schematic`, `layout`, `symbol`, `maestro`, `library`) on the pinned live `(pid, sock)` | **Strictly read-only** (zero DB edits, zero saves, detects `stale_context` accurately at 1s/ns mtime precision) |
| **`eda.live_patch`** | Executes in-memory SKILL edit on the pinned session **without ever calling `dbSave`**; supports optional `branch_name` cellview copy | **Honest 3-way rollback**: `delete_branch` (deletes branch copy), `revert_unsaved` (modal-free `dbReopen("r")` with `dbRefreshCellView` fallback when clean before edit), or `manual_undo` (reported honestly when cellview was already dirty—never destroys prior user edits) |
| **`eda.copy_solve`** | Detached worker runs **Spectre** (`spectre` + PSF/log parser) or **OCEAN** in `background` or bounded `copy_solve` isolated workspace (max 3 auto-pruned copies under `~/.virtuoso-agent/isolated_runs/`) | **Process-group clean cancel**: `job.cancel` sends `os.killpg` (`SIGTERM` → `SIGKILL`) to reap the full solver process tree cleanly |
| **`eda.rollback`** | Executes verified `revert_unsaved` or `delete_branch` recovery by `patch_id` | Refuses destructive discard whenever `rollback_mode == "manual_undo"` or when multiple live sessions exist without a pin (`ambiguous_session`) |

### Security & Privacy Boundaries

- **Private by design**: UDS sockets (`~/.virtuoso-agent/sessions/<pid>.sock`), session metadata (`<pid>.json`), and context snapshots (`~/.virtuoso-agent/contexts/<id>.json`) are created with `0o600` permissions inside `0o700` directories, guarded by Linux `SO_PEERCRED` UID verification and per-session random auth tokens.
- **No silent dialog clicking**: Non-destructive X11 dialog dismissal (`host/x11_dialogs.py`) is **strictly opt-in** (`allow_dialog_dismiss: false` by default).
- **Local SKILL Finder Docs**: `docs.*` parses Cadence `.fnd` + `api_more_info.tgf` + local HTML manuals into a local SQLite FTS5 cache—zero vendor docs ever leave the EDA host.

---

## Observed IC25.1 Verification Evidence

> **Scope note:** All measurements below come from real `IC25.1-64b.ISR6.31` + `SPECTRE2510` verification runs on disposable synthetic `/tmp` workspaces (`demo_rf_lib:lna_demo`), not universal performance guarantees.

| Verified Capability | Observed Result (`IC25.1-64b.ISR6.31`) |
| :--- | :--- |
| Cold graphical Virtuoso auto-load (`vab_init.il` + UDS sidecar) | **5 s** to `0o600` socket ready (zero SKILL errors) |
| Live `eda.inspect` over SSH from Windows to graphical Virtuoso | **1 ms** server SKILL eval (`400 ms` total SSH RTT) |
| `VAB_CopyForAI()` end-to-end capture (`R1, C1` selection + dual X11 clipboard) | **11–68 ms** (`UTF8_STRING` + `text/html` live on X11) |
| Fast Lane (`context.list` + `context.get` + `docs.status`, zero CIW touch) | **5.86 ms** combined |
| Local Cadence SKILL Finder FTS5 index | **10,363** symbols indexed (`IC25.1`) / **9,373** (`IC6.1.8`) |
| Modal-free `eda.rollback` (`dbReopen("r")` + `dbRefreshCellView`) | **Verified** in-memory revert with zero popups |
| Real `SPECTRE2510` detached solve + `os.killpg` cancellation | **Verified** PSF output parsing + clean PID-group reap |

---

## FAQ & Ecosystem

<details>
<summary><strong>1. Does installing the addon touch my existing <code>~/.cdsinit</code> or Cadence site hooks?</strong></summary>
<p><code>virtuoso-agent addon install</code> creates a timestamped backup before inserting a single idempotent <code>; &gt;&gt;&gt; virtuoso-agent-bridge begin &gt;&gt;&gt;</code> marker block in <code>~/.cdsinit</code> (and optionally <code>~/cdsLibMgr.il</code> with <code>--with-libmgr</code>). <code>virtuoso-agent addon uninstall</code> removes the block cleanly while keeping all of your original lines intact. Maestro hooks default to <code>chain</code> mode so existing customer <code>axlGetDataViewHistoryUserMenu</code> / <code>axlGetCustomOutputResultMenu</code> callbacks continue working.</p>
</details>

<details>
<summary><strong>2. Why does the UDS daemon run under system <code>/usr/bin/python3</code> instead of Cadence's Python?</strong></summary>
<p>Cadence's runtime environment sets <code>LD_LIBRARY_PATH</code> to internal shared libraries that often break external Python environments. <code>virtuoso-agent-bridge</code> vendors its pure-stdlib socket &amp; X11 clipboard modules directly inside <code>~/.virtuoso-agent/addon/</code> and spawns <code>/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD /usr/bin/python3 -u ...</code> so the sidecar starts cleanly in <code>&lt; 100 ms</code> on any RHEL/Rocky/Ubuntu EDA server with Python 3.9+.</p>
</details>

<details>
<summary><strong>3. Can AI edits silently save over my open Schematic or Layout?</strong></summary>
<p>Never. <code>eda.live_patch</code> modifies only the in-memory cellview on the exact pinned <code>(pid, sock)</code> and never calls <code>dbSave</code>. If the cellview had no prior unsaved changes, <code>eda.rollback</code> reverts cleanly via modal-free <code>dbReopen("r")</code>; if it already had unsaved edits before the patch, the bridge reports <code>rollback_mode="manual_undo"</code> honestly and refuses destructive discard.</p>
</details>

### Companion EDA Agent Ecosystem (Protocol v2)

- **[EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime)** (`v0.6.0a1`) — Unified Protocol v2 MCP server, `openai/mentions`, live MCP Resources, SSH Worker Kernel provisioner, self-healing DeepSeek Harness plugin, and `/ui` console
- **[Virtuoso Agent Bridge](https://github.com/cottman99/virtuoso-agent-bridge)** (`v0.6.0a1`) — Cadence Virtuoso, Maestro, ViVA, Library Manager & Spectre bridge *(this repo)*
- **[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge)** (`v0.6.0a1`) — Keysight ADS DE, DDS & Momentum EM bridge
- **[AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge)** (`v0.6.0a1`) — Ansys AEDT (3D HFSS, HFSS 3D Layout, PyAEDT & PyEDB) bridge
- **History & Policies**: [Changelog](CHANGELOG.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)
