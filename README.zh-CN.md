# Virtuoso Agent Bridge

<p align="center">
  <img src="docs/assets/readme/logo.png" width="136" alt="Virtuoso Agent Bridge logo">
</p>

<p align="center">
  <strong>在 Cadence Virtuoso、Library Manager 或 Maestro 中右键点击 <em>Copy for AI</em>，粘贴一条紧凑 <code>eda://c/…</code> 短链接到任意 AI 客户端——按 <code>(pid, sock)</code> 精确锁定的只读 SKILL 检查、绝不隐式存盘的可回滚实时修改，以及可随时干净中止的 Spectre / OCEAN 后台仿真。</strong>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://github.com/cottman99/virtuoso-agent-bridge/releases/tag/v0.6.0a1"><img alt="GitHub Release" src="https://img.shields.io/github/v/release/cottman99/virtuoso-agent-bridge?include_prereleases&label=release"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue">
  <a href="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/virtuoso-agent-bridge"></a>
</p>

<p align="center">
  <img src="docs/assets/readme/virtuoso-dsh-capsule.png" alt="DeepSeek Harness 输入框中同时展示 Virtuoso 原理图与 Maestro 仿真历史蓝色行内胶囊及绿色 EDA 控制台徽章" width="820">
</p>

**Virtuoso Agent Bridge（`v0.6.0a1`）** 是开源、零第三方依赖的 **Cadence Virtuoso Protocol v2 MCP 自动化桥接层**，完整覆盖 **IC25.1** 与 **IC6.1.8** 下的 **Schematic / Symbol**、**Layout L / XL / EXL**、**Library Manager**、**ADE Explorer / Assembler（Maestro）**、**ViVA** 以及 **Spectre / OCEAN**。

搭配 [EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime)（`>=0.6.0a1,<0.7`，Protocol v2），可将 **Windows、macOS 或 Linux** 笔记本上的 **11 款实机核验 AI 客户端**（涵盖 **Codex Desktop & VS Code**、**DeepSeek Harness**、**Claude Desktop / Code**、**Gemini CLI**、**OpenCode**、**VS Code Chat** 等）经免密 SSH 直连远程 Linux 服务器上已打开的 Virtuoso 会话——私有 PDK、OpenAccess 工程库与 Cadence SKILL Finder 官方文档始终留在 Linux 宿主机本地。

---

## 10 秒看懂核心工作流

```mermaid
flowchart LR
    A["1. 在 Virtuoso / LibMgr / Maestro 框选\n右键 Copy for AI 或按 Ctrl+Shift+C"] -->|"原子落盘 ~/.virtuoso-agent/contexts/id.json\n+ 双格式 X11 剪贴板 (plain + text/html)"| B["2. 在任意 AI 对话框粘贴或 @\n同一对话混排 Virtuoso / Maestro / ADS / HFSS"]
    B -->|"Protocol v2 (SSH / 本机)\n快通道(纯磁盘) + 执行通道(0o600 UDS)"| C["3. 受控 Virtuoso 执行\neda.inspect / eda.live_patch / eda.copy_solve"]
    C --> D["按 (pid, sock) 精确绑定 SKILL\n绝不自动 dbSave · 诚实三态回滚\n独立 Spectre/OCEAN 进程组 + 本地 Finder 文档"]
```

- **零第三方运行时依赖**：纯 Python 标准库实现（服务端 `>= 3.10`，独立 UDS 侧车 `>= 3.9`）；安装器会将纯 stdlib 的 socket 与 X11 剪贴板模块一并打入 `~/.virtuoso-agent/addon/`，启动时自动剥离 `LD_LIBRARY_PATH` / `LD_PRELOAD` 并由系统 `/usr/bin/python3` 独立运行，彻底避免与 Cadence 动态库冲突。
- **全编辑器零破坏 UI 注入**：绝不覆盖厂商右键菜单、原生 `_mapCallback` 或用户既有 `.cdsinit` 回调（Maestro 钩子默认 `chain` 链式共存，支持 `chain` / `preserve` / `override` / `off` 策略）。
- **双格式 X11 剪贴板（`UTF8_STRING` + `text/html`）**：SKILL 侧毫秒级 `hiSetClipboard` 配合异步纯 stdlib `ctypes libX11` 剪贴板守护进程，同时输出纯文本与 HTML，支持 **Codex** 卡片与 **DeepSeek Harness（`DSH`）** 蓝色行内胶囊无缝折叠。

---

## 实景效果与界面覆盖

### 1. Cadence Virtuoso Studio IC25.1 原生右键与顶栏实拍

| Schematic Editor L — 多选器件右键（`Copy for AI   Ctrl+Shift+C`） | Library Manager — 顶栏 `EDA Agent` 与右键（`Copy for AI`） |
| :---: | :---: |
| ![Cadence Virtuoso Studio IC25.1 原理图编辑器显示顶栏 EDA Agent 及多选右键菜单 Copy for AI Ctrl+Shift+C](docs/assets/readme/virtuoso-schematic-rightclick.png) | ![Cadence Virtuoso Studio IC25.1 Library Manager 显示顶栏 EDA Agent 及 demo_rf_lib 右键菜单 Copy for AI](docs/assets/readme/virtuoso-libmgr-rightclick.png) |

> **典型工程对话示例：**
> ```text
> 你：   检查 [Virtuoso@lab-ic · lna_demo · R1,C1](eda://c/e9f47650) 的 CDF 参数
>        和当前原理图连线关系，不要存盘。
> Agent：快通道解析 eda://c/e9f47650（零 CIW 往返）→ 精确锁定 (pid, sock) →
>        执行只读 SKILL 检查（eda.inspect，服务端 ~1 ms）→
>        返回 R1 (50 Ω)、C1 (1.2 pF)、L1 (4.7 nH) 及完整网络连通信息。
> ```

### 2. 实机核验的 Virtuoso 全界面与选区能力矩阵（`IC25.1` & `IC6.1.8`）

以下全部钩子均已在真机 `IC25.1` 图形会话与 `IC6.1.8` 元数据上实测验证，严禁采用脆弱的 Qt `LD_PRELOAD` 注入或破坏性菜单覆盖：

| Virtuoso 界面 | `Copy for AI` 触发入口 | 实时选区回读粒度 | 底层官方/半公开机制 |
| :--- | :--- | :--- | :--- |
| **Schematic / Symbol（编辑 + 只读）** | 画布右键 + Navigator 右键 + 顶栏 `EDA Agent` + `Ctrl+Shift+C` | 选中器件、连线、引脚、标注及层次路径（`geGetSelSet` / `hsmGetSelectedSet`） | `deRegUserTriggers` (`postInstallTrigger`) + `schGetPopUpMenu` / `schGetViewPopUpMenu` 按句柄去重后 `hiInsertMenuItem` 无损追加至全部 **18 个编辑态 + 10 个只读态**弹窗（完整保留 `_mapCallback`），搭配 Menu Builder Navigator |
| **Layout L / XL / EXL（编辑 + 只读）** | 画布右键 + Navigator 右键 + 顶栏 `EDA Agent` + `Ctrl+Shift+C` | 图形、器件、引脚与网络（`geGetSelSet`） | 官方 **Menu Builder** 仅对 `"maskLayout"` 注册一次（`"Navigator Canvas"`），XL / EXL / 只读模式自动继承且零重复项 |
| **Library Manager** | Library / Cell / View / Category / File 全右键 + 顶栏 `EDA Agent` | 原生 6 参数 `(menuName lib cell view file cat)` | 官方 `cdsLibMgr.il`（`lmgrCreateMenu("vabEdaAgentMenu")` + `lmgrAddMenuItems("vabEdaAgentMenu" "LCVltcv" ...)`），回调 CIW `VabLibMgrCopyCB` |
| **ADE Explorer / Assembler（Maestro）** | **History** 右键 + **IC25.1 Results** 右键 + 顶栏 `EDA Agent` + `Ctrl+Shift+C` | 历史节点（`historySDB`）、IC25.1 Results 框选单元格（`maeGetResultsViewSelectedCellsDetails`）及诚实的 Setup DB 状态（`Tests` / `Corners` / `Vars`） | 防覆盖链式钩子 `axlGetDataViewHistoryUserMenu` 与 `axlGetCustomOutputResultMenu`（默认 `chain`）；绝不猜测 Qt Data View 树行高亮 |
| **ViVA 波形查看器** | 顶栏 `EDA Agent` + `Ctrl+Shift+C`（`vivaGraph` / `vivaBrowser` / `vivaCalculator`） | 选中波形曲线、Marker 与 RDB 信号 | `awvInitWindowFunctionAdd` + `awvGetHiWindow` |
| **CIW 主控窗口** | `EDA Agent → Copy Session Context for AI` + `Ctrl+Shift+C` | 当前会话 PID、`DISPLAY`、版本与工作目录 | `.cdsinit` 完成后通过 `VAB_EnsureCIWMenu()` 延迟注入 |

<p align="center">
  <img src="docs/assets/readme/v05-runtime-console.png" alt="EDA Bridge Runtime /ui 管理网页展示 Connections、Active Jobs & Patches 与 Recent Copies" width="760">
</p>

---

## 快速上手

前置条件：Linux 宿主机已安装合法授权的 **Cadence Virtuoso**（**IC25.1** 或 **IC6.1.8**）、系统 `/usr/bin/python3`（`>= 3.9`）用于独立 UDS 侧车、Python `>= 3.10` 用于 Protocol v2 服务端。安装前确认所选 Python 支持 `venv`（Debian / Ubuntu 上通常需要 `python3-venv`）。

### 方案 A — 远程 Linux Cadence 服务器 + 本地笔记本 AI 客户端（推荐 SSH 模式）

1. **在远程 Linux Cadence 服务器上**：从 [GitHub Release wheel](https://github.com/cottman99/virtuoso-agent-bridge/releases/tag/v0.6.0a1) 安装 `virtuoso-agent-bridge`（会自动从 PyPI 解析安装 `eda-bridge-runtime>=0.6.0a1,<0.7`），并一键部署 SKILL 插件（`~/.virtuoso-agent/addon/`、`~/.cdsinit` 受管块与 `~/cdsLibMgr.il`）：

```console
pipx install --include-deps "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
virtuoso-agent setup --with-libmgr
virtuoso-agent doctor --pretty
```

*（说明：`v0.6.0a1` 在首次 PyPI Trusted Publishing 生效前通过 GitHub Releases 分发，附带 [`SHA256SUMS`](https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/SHA256SUMS) 校验；其依赖 `eda-bridge-runtime==0.6.0a1` 已发布于 PyPI。若工程工作目录自带本地 `./.cdsinit` 屏蔽了 `~/.cdsinit`，可在站点或工程 `.cdsinit` 末尾按 `!boundp('VAB_AddonDir)` 条件加载 `~/.virtuoso-agent/addon/vab_init.il`。）*

2. **在本地 Windows / macOS / Linux 笔记本上**：有免交互 SSH 权限后，在笔记本上创建并激活一个 Python 3.10+ 虚拟环境，把 Runtime 和 Virtuoso Bridge 装在同一个环境中。Runtime 会从这个环境打包 SSH Worker。

```console
python -m pip install "eda-bridge-runtime==0.6.0a1" "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
eda-runtime connect --ssh user@cadence-host --display :2
eda-runtime doctor --probe
```

将 `:2` 换成 Virtuoso 会话的 X11 Display。若远程 Python 未正确发现，加 `--remote-python /path/to/python3.11`。在 `doctor` 的 JSON 中确认该连接的 `reachable` 为 `true`，并查看 `bridge_version`。

### 方案 B — 单台 Linux 工作站（AI 客户端与 Virtuoso 同机）

```console
pipx install --include-deps "https://github.com/cottman99/virtuoso-agent-bridge/releases/download/v0.6.0a1/virtuoso_agent_bridge-0.6.0a1-py3-none-any.whl"
virtuoso-agent setup --with-libmgr
eda-runtime connect --local
eda-runtime doctor --probe
```

### 接入任意 MCP 客户端

将以下配置加入 **Codex**、**DeepSeek Harness**、**Claude Code / Desktop**、**VS Code Copilot**、**Cursor**、**Antigravity** 或任意 MCP 宿主：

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

### 常用 CLI 与干净卸载

```console
virtuoso-agent --pretty doctor
virtuoso-agent --pretty sessions list
virtuoso-agent --pretty contexts list
virtuoso-agent --pretty docs symbol dbReopen
virtuoso-agent addon status
virtuoso-agent addon uninstall
```

---

## Protocol v2 13 个规范操作与安全模型

Virtuoso Agent Bridge 完整实现 **Protocol v2** 全部 13 个规范操作，向上统一暴露为 5 个 MCP 工具（`eda.context`、`eda.docs`、`eda.inspect`、`eda.run`、`eda.job`）：

- **快通道（9 个操作，`< 30 ms`，纯磁盘、绝不占用 CIW）**：`bridge.info`、`context.list`、`context.get`、`docs.status`、`docs.query`、`docs.get`、`docs.symbol`、`job.status`、`job.cancel`。
- **执行通道（4 个操作，经 `0o600` UDS + `SO_PEERCRED` + 会话 Token 按 `(pid, sock)` 精确绑定）**：`eda.inspect`、`eda.live_patch`、`eda.copy_solve`、`eda.rollback`。

| 执行模式 | Virtuoso / Spectre 内部行为 | 文件安全与回滚契约 |
| :--- | :--- | :--- |
| **`eda.inspect`** | 对锁定的实时 `(pid, sock)` 执行只读 SKILL 或领域读取器（`schematic` / `layout` / `symbol` / `maestro` / `library`） | **严格只读**（零数据库修改、零存盘；兼容 SKILL 秒级与 Python 纳秒级 `stale_context` 检测） |
| **`eda.live_patch`** | 在绑定会话内存态执行 SKILL 修改，**绝不调用 `dbSave`**；支持按需指定 `branch_name` 分支 cellview 副本 | **诚实三态回滚**：`delete_branch`（删分支副本）、`revert_unsaved`（改前干净时走无弹窗 `dbReopen("r")` + `dbRefreshCellView` 回退）或 `manual_undo`（改前已有未保存编辑时诚实上报，绝不暴力丢弃用户原改动） |
| **`eda.copy_solve`** | 独立后台 worker 运行 **Spectre**（含 PSF/日志解析）或 **OCEAN**，支持 `background` 原位后台或有界 `copy_solve` 隔离副本（`~/.virtuoso-agent/isolated_runs/` 最多保留 3 份自动轮转） | **整组进程干净中止**：`job.cancel` 通过 `os.killpg`（`SIGTERM` → `SIGKILL`）回收整个求解器进程树 |
| **`eda.rollback`** | 按 `patch_id` 执行可验证的 `revert_unsaved` 或 `delete_branch` 恢复 | 遇到 `rollback_mode == "manual_undo"` 拒绝破坏性丢弃；多会话未指定锚点时拒绝盲写（`ambiguous_session`） |

### 安全与隐私边界

- **默认私有权限**：UDS socket（`~/.virtuoso-agent/sessions/<pid>.sock`）、会话清单（`<pid>.json`）与上下文文件（`~/.virtuoso-agent/contexts/<id>.json`）均为 `0o600` 权限（目录 `0o700`），并同时校验 Linux `SO_PEERCRED` UID 与每会话随机 Token。
- **严禁静默点弹窗**：非破坏性 X11 弹窗关闭（`host/x11_dialogs.py`）严格默认关闭（`allow_dialog_dismiss: false`），仅显式开启生效。
- **本地官方文档检索**：`docs.*` 直接解析 Cadence `.fnd`、`api_more_info.tgf` 与本地 HTML 手册构建 SQLite FTS5 索引，私有厂商文档绝不出宿主机。

---

## `IC25.1` 实机核验数据

> **范围说明：** 以下数据均来自一次性合成测试库（`/tmp` 下 `demo_rf_lib:lna_demo`）在 `IC25.1-64b.ISR6.31` 与 `SPECTRE2510` 上的实测记录，不构成通用速度承诺。

| 实机核验项 | 实测结果（`IC25.1-64b.ISR6.31`） |
| :--- | :--- |
| 全新图形界面冷启动自动载入（`vab_init.il` + UDS 侧车） | **`5 s`** 上线 `0o600` socket（零 SKILL 报错） |
| 本地 Windows 经 SSH 实时 `eda.inspect` 回读图形界面原理图 | 服务端 SKILL 执行 **`1 ms`**（跨机 SSH 往返 `400 ms`） |
| `VAB_CopyForAI()` 端到端捕获（`R1, C1` 选区 + X11 双格式剪贴板） | **`11–68 ms`**（实测 X11 同时暴露 `UTF8_STRING` 与 `text/html`） |
| 快通道组合查询（`context.list` + `context.get` + `docs.status`，零 CIW 触碰） | **`5.86 ms`** |
| 本地 Cadence SKILL Finder FTS5 文档索引 | **`10,363`** 符号（`IC25.1`） / **`9,373`** 符号（`IC6.1.8`） |
| 无弹窗 `eda.rollback`（`dbReopen("r")` + `dbRefreshCellView`） | **已实机验证** 内存态回滚零弹窗 |
| 真实 `SPECTRE2510` 后台仿真 + `os.killpg` 中止 | **已实机验证** PSF 解析与整组进程清理 |

---

## 常见问题（FAQ）与配套生态

<details>
<summary><strong>1. 安装插件会破坏我原有的 <code>~/.cdsinit</code> 或公司/课题组 Maestro 回调吗？</strong></summary>
<p>不会。<code>virtuoso-agent addon install</code> 修改前会自动生成带时间戳的备份文件，仅在 <code>~/.cdsinit</code>（以及开启 <code>--with-libmgr</code> 时的 <code>~/cdsLibMgr.il</code>）中维护一对幂等的 <code>; &gt;&gt;&gt; virtuoso-agent-bridge begin &gt;&gt;&gt;</code> 标记块；<code>virtuoso-agent addon uninstall</code> 会干净移除标记块并原样保留你所有自定义内容。Maestro 钩子默认走 <code>chain</code> 链式调用，不会覆盖已有的 <code>axlGetDataViewHistoryUserMenu</code> / <code>axlGetCustomOutputResultMenu</code>。</p>
</details>

<details>
<summary><strong>2. 为什么 UDS 守护进程使用系统 <code>/usr/bin/python3</code> 而不是 Cadence 自带环境？</strong></summary>
<p>Cadence 运行环境会注入私有 <code>LD_LIBRARY_PATH</code>，常导致外部 Python 扩展或虚拟环境崩溃。本插件把纯标准库的 socket 与 X11 剪贴板模块随插件一并安装至 <code>~/.virtuoso-agent/addon/</code>，通过 <code>/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD /usr/bin/python3 -u ...</code> 独立拉起，在任意 Python 3.9+ 的 RHEL / Rocky / Ubuntu 服务器上均可 <code>&lt; 100 ms</code> 稳定启动。</p>
</details>

<details>
<summary><strong>3. AI 修改会悄悄覆盖保存我正打开的原理图或版图吗？</strong></summary>
<p>绝不会。<code>eda.live_patch</code> 仅在锁定的 <code>(pid, sock)</code> 会话内存中修改对象，从不调用 <code>dbSave</code>。若修改前 cellview 干净，<code>eda.rollback</code> 走无弹窗 <code>dbReopen("r")</code> 精确回退；若修改前已有未保存编辑，桥接层会诚实返回 <code>rollback_mode="manual_undo"</code> 并拒绝破坏性丢弃。</p>
</details>

### 配套 EDA Agent 生态（Protocol v2）

- **[EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime)**（`v0.6.0a1`）— 统一 Protocol v2 MCP 服务端、`openai/mentions`、实时 MCP Resources、SSH Worker Kernel 自动部署、自愈监护版 DeepSeek Harness 插件与 `/ui` 控制台
- **[Virtuoso Agent Bridge](https://github.com/cottman99/virtuoso-agent-bridge)**（`v0.6.0a1`）— Cadence Virtuoso、Maestro、ViVA、Library Manager 与 Spectre 桥接（本仓库）
- **[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge)**（`v0.6.0a1`）— Keysight ADS DE、DDS 与 Momentum EM 桥接
- **[AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge)**（`v0.6.0a1`）— Ansys AEDT（3D HFSS、HFSS 3D Layout、PyAEDT 与 PyEDB）桥接
- **文档与治理**：[更新日志](CHANGELOG.md) · [第三方声明](THIRD_PARTY_NOTICES.md) · [安全策略](SECURITY.md) · [贡献指南](CONTRIBUTING.md)
