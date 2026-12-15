# Virtuoso Agent Bridge

<p align="center">
  <img src="docs/assets/readme/logo.png" width="136" alt="Virtuoso Agent Bridge logo">
</p>

<p align="center">
  <strong>在 Cadence Virtuoso、Library Manager 或 Maestro 中右键点击 <em>Copy for AI</em>，粘贴一条紧凑 <code>eda://c/…</code> 短链接到任意 AI 客户端——按 <code>(pid, sock)</code> 精确锁定的只读 SKILL 检查、受 <code>save_policy</code> 管控的实时修改，以及可随时干净中止的 Spectre / OCEAN 后台仿真。</strong>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://pypi.org/project/virtuoso-agent-bridge/"><img alt="PyPI" src="https://img.shields.io/pypi/v/virtuoso-agent-bridge?include_prereleases"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue">
  <a href="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/virtuoso-agent-bridge/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/virtuoso-agent-bridge"></a>
</p>

<p align="center">
  <img src="docs/assets/readme/virtuoso-dsh-capsule.png" alt="DeepSeek Harness 输入框中同时展示 Virtuoso 原理图与 Maestro 仿真历史蓝色行内胶囊及绿色 EDA 控制台徽章" width="820">
</p>

**Virtuoso Agent Bridge（`v0.6.0a7`）** 是开源、零第三方依赖的 **Cadence Virtuoso Protocol v2 MCP 自动化桥接层**，完整覆盖 **IC25.1** 与 **IC6.1.8** 下的 **Schematic / Symbol**、**Layout L / XL / EXL**、**Library Manager**、**ADE Explorer / Assembler（Maestro）**、**ViVA** 以及 **Spectre / OCEAN**。

搭配 [EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime)（`>=0.6.0a7,<0.7`，Protocol v2），可将 **Windows、macOS 或 Linux** 笔记本上的 **11 款实机核验 AI 客户端**（涵盖 **Codex Desktop & VS Code**、**DeepSeek Harness**、**Claude Desktop / Code**、**Gemini CLI**、**OpenCode**、**VS Code Chat** 等）经免密 SSH 直连远程 Linux 服务器上已打开的 Virtuoso 会话——私有 PDK、OpenAccess 工程库与 Cadence SKILL Finder 官方文档始终留在 Linux 宿主机本地。

---

## 10 秒看懂核心工作流

```mermaid
flowchart LR
    A["1. 在 Virtuoso / LibMgr / Maestro 框选\n右键 Copy for AI 或按 Ctrl+Shift+C"] -->|"原子落盘 ~/.virtuoso-agent/contexts/id.json\n+ 双格式 X11 剪贴板 (plain + text/html)"| B["2. 在任意 AI 对话框粘贴或 @\n同一对话混排 Virtuoso / Maestro / ADS / HFSS"]
    B -->|"Protocol v2 (SSH / 本机)\n快通道(纯磁盘) + 执行通道(0o600 UDS)"| C["3. 受控 Virtuoso 执行\neda.inspect / eda.live_patch / eda.copy_solve"]
    C --> D["按 (pid, sock) 精确绑定 SKILL\n可配置 save_policy (默认 user_approval)\n独立 Spectre/OCEAN 进程组 + 本地 Finder 文档"]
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
>        执行只读 SKILL 检查（eda.inspect）→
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

---

## 快速上手

前置条件：Linux 宿主机已安装合法授权的 **Cadence Virtuoso**（**IC25.1** 或 **IC6.1.8**）、系统 `/usr/bin/python3`（`>= 3.9`）用于独立 UDS 侧车、Python `>= 3.10` 用于 Protocol v2 服务端。安装前确认所选 Python 支持 `venv`（Debian / Ubuntu 上通常需要 `python3-venv`）。

### 方案 A — 远程 Linux Cadence 服务器 + 本地笔记本 AI 客户端（推荐 SSH 模式）

1. **在远程 Linux Cadence 服务器上**：从 [PyPI](https://pypi.org/project/virtuoso-agent-bridge/) 安装 `virtuoso-agent-bridge`（会自动从 PyPI 解析安装 `eda-bridge-runtime>=0.6.0a7,<0.7`），并一键部署 SKILL 插件（`~/.virtuoso-agent/addon/`、`~/.cdsinit` 受管块与 `~/cdsLibMgr.il`）：

先在终端加载 Cadence 环境，用 `command -v virtuoso` 确认当前指向目标安装目录。

```console
pipx install --include-deps "virtuoso-agent-bridge==0.6.0a7"
virtuoso-agent setup --with-libmgr
virtuoso-agent --pretty doctor
```

如果项目目录中的 `./.cdsinit` 覆盖了用户配置，请在站点或项目 `.cdsinit` 中加载 `~/.virtuoso-agent/addon/vab_init.il`。

2. **在本地 Windows / macOS / Linux 笔记本上**：有免交互 SSH 权限后，在笔记本上创建并激活一个 Python 3.10+ 虚拟环境，把 Runtime 和 Virtuoso Bridge 装在同一个环境中。Runtime 会从这个环境打包 SSH Worker。

```console
python -m pip install "eda-bridge-runtime==0.6.0a7.post1" "virtuoso-agent-bridge==0.6.0a7"
eda-runtime connect --ssh user@cadence-host --display :2
eda-runtime doctor --probe
```

**验证 Copy for AI**　先运行下方的安装和连接命令。远程复制时，保持 `eda-runtime serve --mirror-remote-clipboard` 运行。选中设计内容，点击 **Copy for AI**，等镜像同步后在 Codex Desktop 按 Ctrl+V。核对蓝色引用或胶囊上的对象名再发送。若名称不符或镜像报错，先执行 `eda-runtime doctor --probe`，恢复连接后重新复制。

将 `:2` 换成 Virtuoso 会话的 X11 Display。若远程 Python 未正确发现，加 `--remote-python /path/to/python3.11`。在 `doctor` 的 JSON 中确认该连接的 `reachable` 为 `true`，并查看 `bridge_version`。

### 方案 B — 单台 Linux 工作站（AI 客户端与 Virtuoso 同机）

```console
pipx install --include-deps "virtuoso-agent-bridge==0.6.0a7"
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

## Protocol v2 操作与安全模型

Virtuoso Agent Bridge 在 5 个统一 MCP 工具（`eda.context`、`eda.docs`、`eda.inspect`、`eda.run`、`eda.job`）之下实现 **Protocol v2** 协议：

- **快通道（纯磁盘、绝不占用 CIW）**：`bridge.info`、`context.list`、`context.get`、`docs.status`、`docs.query`、`docs.get`、`docs.symbol`、`job.status`、`job.cancel`。
- **执行通道（经 `0o600` UDS + `SO_PEERCRED` + 会话 Token 按 `(pid, sock)` 精确绑定）**：`eda.inspect`、`eda.live_patch`、`eda.copy_solve`。通用程序化 `eda.rollback` 已退役并返回 `unsupported_operation`。

| 执行模式 | Virtuoso / Spectre 内部行为 | 文件安全与存盘策略契约 |
| :--- | :--- | :--- |
| **`eda.inspect`** | 对锁定的实时 `(pid, sock)` 执行只读 SKILL 或领域读取器（`schematic` / `layout` / `symbol` / `maestro` / `library`） | **严格只读**（零数据库修改、零存盘；兼容 SKILL 秒级与 Python 纳秒级 `stale_context` 检测） |
| **`eda.live_patch`** | 在绑定会话内存态执行 SKILL 修改；支持按需指定 `branch_name` 分支 cellview 副本 | **受持久化 `save_policy` 管控**：`user_approval`（默认，绝不调用 `dbSave`）、`agent_decided` 或 `auto_save`（支持在 CLI / `/ui` 中全局或按连接配置）；多会话未指定锚点时拒绝盲写（`ambiguous_session`） |
| **`eda.copy_solve`** | 独立后台 worker 运行 **Spectre**（含 PSF/日志解析）或 **OCEAN**，支持 `background` 原位后台或有界 `copy_solve` 隔离副本（`~/.virtuoso-agent/isolated_runs/` 最多保留 3 份自动轮转） | **整组进程干净中止**：`job.cancel` 通过 `os.killpg`（`SIGTERM` → `SIGKILL`）回收整个求解器进程树 |

### 安全与隐私边界

- **默认私有权限**：UDS socket（`~/.virtuoso-agent/sessions/<pid>.sock`）、会话清单（`<pid>.json`）与上下文文件（`~/.virtuoso-agent/contexts/<id>.json`）均为 `0o600` 权限（目录 `0o700`），并同时校验 Linux `SO_PEERCRED` UID 与每会话随机 Token。
- **严禁静默点弹窗**：非破坏性 X11 弹窗关闭（`host/x11_dialogs.py`）严格默认关闭（`allow_dialog_dismiss: false`），仅显式开启生效。
- **本地官方文档检索**：`docs.*` 直接解析 Cadence `.fnd`、`api_more_info.tgf` 与本地 HTML 手册构建带缓存的 SQLite FTS5 索引，私有厂商文档绝不出宿主机。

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
<p>默认绝不会。<code>eda.live_patch</code> 仅在锁定的 <code>(pid, sock)</code> 会话内存中修改对象，并严格遵循你的 <code>save_policy</code> 配置（默认 <code>user_approval</code>，绝不调用 <code>dbSave</code>；也可在 <code>/ui</code> 或 CLI 中按连接或全局切换为 <code>agent_decided</code> 或 <code>auto_save</code>）。</p>
</details>

### 配套 EDA Agent 生态（Protocol v2）

- **[EDA Bridge Runtime](https://github.com/cottman99/eda-bridge-runtime)**（`v0.6.0a7.post1`）— 统一 Protocol v2 MCP 服务端、`openai/mentions`、实时 MCP Resources、持久化 `save_policy`、SSH Worker Kernel 自动部署、自愈监护版 DeepSeek Harness 插件与 `/ui` 控制台
- **[Virtuoso Agent Bridge](https://github.com/cottman99/virtuoso-agent-bridge)**（`v0.6.0a7`）— Cadence Virtuoso、Maestro、ViVA、Library Manager 与 Spectre 桥接（本仓库）
- **[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge)**（`v0.6.0a7`）— Keysight ADS DE、DDS 与 Momentum EM 桥接
- **[AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge)**（`v0.6.0a7`）— Ansys AEDT（3D HFSS、HFSS 3D Layout、PyAEDT 与 PyEDB）桥接
- **[JLCEDA Agent Bridge](https://github.com/cottman99/jlceda-agent-bridge)**（`v0.6.0a7.post1`）— 嘉立创 EDA 专业版（原理图 / PCB / 立创库）桥接
- **文档与治理**：[能力与版本边界矩阵](docs/CAPABILITY_MATRIX.md) · [更新日志](CHANGELOG.md) · [第三方声明](THIRD_PARTY_NOTICES.md) · [安全策略](SECURITY.md) · [贡献指南](CONTRIBUTING.md)
