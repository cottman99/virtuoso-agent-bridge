"""Pure-stdlib Virtuoso SKILL/UDS addon installer and ``.cdsinit`` marker-block manager.

Follows the marker-block lifecycle pattern from ``ads-agent-bridge``: installs assets
into ``~/.virtuoso-agent/addon/``, prunes obsolete files on upgrade, creates a backup
before editing ``~/.cdsinit`` or ``cdsLibMgr.il``, and removes cleanly on uninstall.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import addon_dir
from .skill_assets import ASSETS_DIR

BEGIN_MARKER = "; >>> virtuoso-agent-bridge begin >>>"
END_MARKER = "; <<< virtuoso-agent-bridge end <<<"

_PKG_DIR = Path(__file__).resolve().parent

ADDON_ASSET_FILES: tuple[str, ...] = (
    "virtuoso_copy_for_ai.il",
    "vab_init.il",
    "vab_ipc.il",
    "vab_live.il",
    "cdsLibMgr.il",
    "virtuoso_agent_daemon.py",
    "uds_sidecar.py",
)

# Pure-stdlib runtime modules vendored alongside the daemon so system /usr/bin/python3
# (Python 3.9+ with zero third-party packages) runs `~/.virtuoso-agent/addon/` standalone.
ADDON_SUPPORT_MODULES: tuple[tuple[Path, str], ...] = (
    (_PKG_DIR / "transport" / "unix_socket.py", "vab_unix_socket.py"),
    (_PKG_DIR / "clipboard.py", "vab_clipboard.py"),
)

ALL_ADDON_FILES: tuple[str, ...] = ADDON_ASSET_FILES + tuple(
    dst_name for _, dst_name in ADDON_SUPPORT_MODULES
)

# Historical filenames that previous pre-release builds may have left in addon dir.
OBSOLETE_ADDON_FILES: tuple[str, ...] = (
    "virtuoso_copy_for_ai_v0.il",
    "ramic_bridge.py",
)


def default_cdsinit_path(*, home_dir: Path | None = None) -> Path:
    base = Path(home_dir) if home_dir is not None else Path.home()
    return base / ".cdsinit"


def default_libmgr_il_path(*, home_dir: Path | None = None) -> Path:
    base = Path(home_dir) if home_dir is not None else Path.home()
    return base / "cdsLibMgr.il"


def _skill_escape(text: str) -> str:
    return text.replace("\\", "/").replace('"', '\\"')


def _detect_sidecar_python(explicit_python: str | None = None) -> str:
    if explicit_python:
        return explicit_python
    env_py = os.environ.get("VIRTUOSO_AGENT_PYTHON", "").strip()
    if env_py:
        return env_py
    # Prefer /usr/bin/python3 on Linux because it runs without private LD_LIBRARY_PATH issues
    if os.name != "nt" and Path("/usr/bin/python3").is_file():
        return "/usr/bin/python3"
    return sys.executable


def render_cdsinit_block(target_addon_dir: Path, *, python_exe: str | None = None) -> str:
    """Render the managed ``.cdsinit`` load block guarded by idempotent markers."""
    eff_addon = _skill_escape(str(target_addon_dir.resolve()))
    eff_py = _skill_escape(_detect_sidecar_python(python_exe))
    return "\n".join(
        [
            BEGIN_MARKER,
            "let((_vabAddonDir _vabInitIl)",
            f'  _vabAddonDir = "{eff_addon}"',
            "  VAB_AddonDir = _vabAddonDir",
            f'  VAB_PythonExe = "{eff_py}"',
            '  VAB_DaemonScript = strcat(_vabAddonDir "/virtuoso_agent_daemon.py")',
            '  _vabInitIl = strcat(_vabAddonDir "/vab_init.il")',
            "  when(isFile(_vabInitIl) load(_vabInitIl))",
            ")",
            END_MARKER,
        ]
    )


def render_libmgr_block(
    target_addon_dir: Path,
    *,
    libmgr_path: Path | None = None,
    chain_csf: bool = True,
) -> str:
    """Render the managed ``cdsLibMgr.il`` include block with safe CSF chaining."""
    eff_file = _skill_escape(str((target_addon_dir / "cdsLibMgr.il").resolve()))
    eff_self = _skill_escape(str((libmgr_path or default_libmgr_il_path()).resolve()))
    lines = [BEGIN_MARKER]
    if chain_csf:
        lines.extend(
            [
                "; Preserve lower-priority site/PDK cdsLibMgr.il files under CSF lookup.",
                "unless(boundp('_vabLibMgrChaining) && _vabLibMgrChaining",
                "  let((_vabSelf _vabAddonLm _vabAll _vabSeenSelf",
                "       _vabAfter _vabSite _vabInst _vabCands)",
                "    _vabLibMgrChaining = t",
                f'    _vabSelf = simplifyFilename("{eff_self}")',
                f'    _vabAddonLm = simplifyFilename("{eff_file}")',
                "    unless(boundp('_vabLoadedLibMgrPaths) && listp(_vabLoadedLibMgrPaths)",
                "      _vabLoadedLibMgrPaths = list(_vabSelf _vabAddonLm)",
                "    )",
                "    _vabCands = '()",
                "    if(isCallable('ddGetStartupAll) then",
                '      _vabAll = car(errset(ddGetStartupAll("cdsLibMgr.il") nil))',
                "      when(listp(_vabAll)",
                "        _vabSeenSelf = nil",
                "        _vabAfter = '()",
                "        foreach(_vabP _vabAll",
                "          let((_vabNorm)",
                "            _vabNorm = simplifyFilename(_vabP)",
                "            cond(",
                "              (_vabNorm == _vabSelf _vabSeenSelf = t)",
                "              (_vabSeenSelf && _vabNorm != _vabAddonLm",
                "                _vabAfter = append(_vabAfter list(_vabNorm))",
                "              )",
                "            )",
                "          )",
                "        )",
                "        _vabCands = if(_vabSeenSelf _vabAfter _vabAll)",
                "      )",
                "    else",
                '      _vabSite = getShellEnvVar("CDS_SITE")',
                '      _vabInst = getShellEnvVar("CDS_INST_DIR")',
                "      when(stringp(_vabSite) && strlen(_vabSite) > 0",
                "        _vabCands = append(_vabCands list(",
                '          strcat(_vabSite "/cdsLibMgr.il")',
                '          strcat(_vabSite "/share/cdssetup/cdsLibMgr.il")',
                "        ))",
                "      )",
                "      when(stringp(_vabInst) && strlen(_vabInst) > 0",
                "        _vabCands = append(_vabCands list(",
                '          strcat(_vabInst "/cdsLibMgr.il")',
                '          strcat(_vabInst "/tools/dfII/local/cdsLibMgr.il")',
                '          strcat(_vabInst "/share/cdssetup/cdsLibMgr.il")',
                "        ))",
                "      )",
                "    )",
                "    foreach(_vabP _vabCands",
                "      let((_vabNorm)",
                "        _vabNorm = simplifyFilename(_vabP)",
                "        when(_vabNorm != _vabSelf && _vabNorm != _vabAddonLm &&",
                "             !member(_vabNorm _vabLoadedLibMgrPaths) && isFile(_vabNorm)",
                "          _vabLoadedLibMgrPaths = cons(_vabNorm _vabLoadedLibMgrPaths)",
                "          errset(load(_vabNorm) nil)",
                "        )",
                "      )",
                "    )",
                "    _vabLibMgrChaining = nil",
                "  )",
                ")",
            ]
        )
    lines.extend(
        [
            f'when(isFile("{eff_file}") errset(load("{eff_file}") nil))',
            END_MARKER,
        ]
    )
    return "\n".join(lines)


def detect_workspace_shadowing(
    *,
    cdsinit_path: Path | None = None,
    libmgr_path: Path | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Detect whether local ``./.cdsinit`` or ``./cdsLibMgr.il`` shadows user hooks."""
    eff_cwd = (Path(cwd) if cwd is not None else Path.cwd()).resolve()
    eff_cdsinit = (cdsinit_path or default_cdsinit_path()).resolve()
    eff_libmgr = (libmgr_path or default_libmgr_il_path()).resolve()

    warnings: list[str] = []
    cwd_cdsinit = eff_cwd / ".cdsinit"
    cwd_cdsinit_shadows = False
    if cwd_cdsinit.is_file() and cwd_cdsinit.resolve() != eff_cdsinit:
        text = cwd_cdsinit.read_text(encoding="utf-8", errors="replace")
        has_hook = (
            BEGIN_MARKER in text
            or "vab_init.il" in text
            or "virtuoso_copy_for_ai.il" in text
            or "~/.cdsinit" in text
        )
        if not has_hook:
            cwd_cdsinit_shadows = True
            warnings.append(
                f"Workspace {cwd_cdsinit} shadows {eff_cdsinit} without loading vab_init.il"
            )

    cwd_libmgr = eff_cwd / "cdsLibMgr.il"
    cwd_libmgr_shadows = False
    if cwd_libmgr.is_file() and cwd_libmgr.resolve() != eff_libmgr:
        text_lm = cwd_libmgr.read_text(encoding="utf-8", errors="replace")
        has_lm_hook = (
            BEGIN_MARKER in text_lm
            or "vabEdaAgentMenu" in text_lm
            or "ddGetStartupAll" in text_lm
            or "VabLibMgrCopyCB" in text_lm
        )
        if not has_lm_hook:
            cwd_libmgr_shadows = True
            warnings.append(f"Workspace {cwd_libmgr} shadows {eff_libmgr} under Cadence CSF lookup")

    return {
        "cwd": str(eff_cwd),
        "cwd_cdsinit": str(cwd_cdsinit) if cwd_cdsinit.is_file() else None,
        "cwd_cdsinit_shadows": cwd_cdsinit_shadows,
        "cwd_libmgr": str(cwd_libmgr) if cwd_libmgr.is_file() else None,
        "cwd_libmgr_shadows": cwd_libmgr_shadows,
        "warnings": warnings,
    }


def _upsert_marker_block(text: str, block: str) -> str:
    start_idx = text.find(BEGIN_MARKER)
    end_idx = text.find(END_MARKER)
    if start_idx != -1 and end_idx != -1 and end_idx >= start_idx:
        after = end_idx + len(END_MARKER)
        before_part = text[:start_idx].rstrip("\r\n")
        after_part = text[after:].lstrip("\r\n")
        parts = [p for p in (before_part, block, after_part) if p]
        return "\n\n".join(parts) + "\n"
    stripped = text.rstrip("\r\n")
    if not stripped:
        return block + "\n"
    return stripped + "\n\n" + block + "\n"


def _remove_marker_block(text: str) -> tuple[str, bool]:
    start_idx = text.find(BEGIN_MARKER)
    end_idx = text.find(END_MARKER)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        return text, False
    after = end_idx + len(END_MARKER)
    before_part = text[:start_idx].rstrip("\r\n")
    after_part = text[after:].lstrip("\r\n")
    if before_part and after_part:
        return before_part + "\n\n" + after_part + "\n", True
    remaining = before_part or after_part
    return (remaining + "\n") if remaining else "", True


def _backup_if_exists(path: Path) -> Path | None:
    if not path.is_file():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    bak = path.with_name(f"{path.name}.vab-backup-{stamp}")
    shutil.copy2(path, bak)
    return bak


def install_addon(
    *,
    target_addon_dir: Path | None = None,
    cdsinit_path: Path | None = None,
    libmgr_path: Path | None = None,
    with_libmgr: bool = False,
    update_cdsinit: bool = True,
    python_exe: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install SKILL & daemon assets and wire ``~/.cdsinit`` via managed markers."""
    dest_addon = Path(target_addon_dir) if target_addon_dir is not None else addon_dir(ensure=False)
    eff_cdsinit = cdsinit_path or default_cdsinit_path()
    eff_libmgr = libmgr_path or default_libmgr_il_path()

    copied: list[str] = []
    removed_obsolete: list[str] = []

    if dry_run:
        return {
            "dry_run": True,
            "addon_dir": str(dest_addon),
            "files": list(ALL_ADDON_FILES),
            "cdsinit_path": str(eff_cdsinit) if update_cdsinit else None,
            "libmgr_path": str(eff_libmgr) if with_libmgr else None,
        }

    dest_addon.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with suppress(OSError):
            os.chmod(dest_addon, 0o700)

    # Clean obsolete files from earlier releases or partial manifests
    manifest_file = dest_addon / "manifest.json"
    old_files: set[str] = set(OBSOLETE_ADDON_FILES)
    if manifest_file.is_file():
        with suppress(OSError, ValueError):
            old_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            if isinstance(old_manifest, dict):
                for fname in old_manifest.get("files", []):
                    if fname not in ALL_ADDON_FILES:
                        old_files.add(str(fname))
    for old_name in sorted(old_files):
        old_target = dest_addon / old_name
        if old_target.is_file():
            old_target.unlink()
            removed_obsolete.append(old_name)

    for rel in ADDON_ASSET_FILES:
        src = ASSETS_DIR / rel
        if not src.is_file():
            raise FileNotFoundError(f"Bundled addon asset missing: {src}")
        dst = dest_addon / rel
        shutil.copy2(src, dst)
        if rel.endswith(".py") and os.name != "nt":
            with suppress(OSError):
                os.chmod(dst, 0o755)
        copied.append(rel)

    for src_mod, dst_name in ADDON_SUPPORT_MODULES:
        if not src_mod.is_file():
            raise FileNotFoundError(f"Bundled addon support module missing: {src_mod}")
        dst = dest_addon / dst_name
        shutil.copy2(src_mod, dst)
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(dst, 0o755)
        copied.append(dst_name)

    manifest = {
        "schema": "virtuoso-agent-bridge.addon-manifest/v1",
        "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": copied,
    }
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    cdsinit_backup: Path | None = None
    if update_cdsinit:
        cdsinit_backup = _backup_if_exists(eff_cdsinit)
        existing = (
            eff_cdsinit.read_text(encoding="utf-8", errors="replace")
            if eff_cdsinit.is_file()
            else ""
        )
        updated = _upsert_marker_block(
            existing,
            render_cdsinit_block(dest_addon, python_exe=python_exe),
        )
        eff_cdsinit.parent.mkdir(parents=True, exist_ok=True)
        eff_cdsinit.write_text(updated, encoding="utf-8", newline="\n")

    libmgr_backup: Path | None = None
    if with_libmgr:
        libmgr_backup = _backup_if_exists(eff_libmgr)
        existing_lm = (
            eff_libmgr.read_text(encoding="utf-8", errors="replace") if eff_libmgr.is_file() else ""
        )
        updated_lm = _upsert_marker_block(
            existing_lm,
            render_libmgr_block(dest_addon, libmgr_path=eff_libmgr, chain_csf=True),
        )
        eff_libmgr.parent.mkdir(parents=True, exist_ok=True)
        eff_libmgr.write_text(updated_lm, encoding="utf-8", newline="\n")

    return {
        "ok": True,
        "addon_dir": str(dest_addon),
        "installed_files": copied,
        "removed_obsolete": removed_obsolete,
        "cdsinit_path": str(eff_cdsinit) if update_cdsinit else None,
        "cdsinit_backup": str(cdsinit_backup) if cdsinit_backup else None,
        "libmgr_path": str(eff_libmgr) if with_libmgr else None,
        "libmgr_backup": str(libmgr_backup) if libmgr_backup else None,
    }


def uninstall_addon(
    *,
    target_addon_dir: Path | None = None,
    cdsinit_path: Path | None = None,
    libmgr_path: Path | None = None,
) -> dict[str, Any]:
    """Remove managed marker blocks from ``.cdsinit`` / ``cdsLibMgr.il`` and purge addon files."""
    dest_addon = Path(target_addon_dir) if target_addon_dir is not None else addon_dir(ensure=False)
    eff_cdsinit = cdsinit_path or default_cdsinit_path()
    eff_libmgr = libmgr_path or default_libmgr_il_path()

    cdsinit_removed = False
    if eff_cdsinit.is_file():
        cleaned, changed = _remove_marker_block(
            eff_cdsinit.read_text(encoding="utf-8", errors="replace")
        )
        if changed:
            eff_cdsinit.write_text(cleaned, encoding="utf-8", newline="\n")
            cdsinit_removed = True

    libmgr_removed = False
    libmgr_file_deleted = False
    if eff_libmgr.is_file():
        cleaned_lm, changed_lm = _remove_marker_block(
            eff_libmgr.read_text(encoding="utf-8", errors="replace")
        )
        if changed_lm:
            if cleaned_lm.strip():
                eff_libmgr.write_text(cleaned_lm, encoding="utf-8", newline="\n")
            else:
                # Never leave an empty ~/cdsLibMgr.il behind (it would still shadow site CSF files).
                eff_libmgr.unlink()
                libmgr_file_deleted = True
            libmgr_removed = True

    addon_removed = False
    if dest_addon.is_dir():
        shutil.rmtree(dest_addon, ignore_errors=True)
        addon_removed = not dest_addon.exists()

    return {
        "ok": True,
        "addon_dir": str(dest_addon),
        "addon_removed": addon_removed,
        "cdsinit_block_removed": cdsinit_removed,
        "libmgr_block_removed": libmgr_removed,
        "libmgr_file_deleted": libmgr_file_deleted,
    }


def addon_status(
    *,
    target_addon_dir: Path | None = None,
    cdsinit_path: Path | None = None,
    libmgr_path: Path | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Inspect installed addon files and ``.cdsinit`` / ``cdsLibMgr.il`` marker state."""
    dest_addon = Path(target_addon_dir) if target_addon_dir is not None else addon_dir(ensure=False)
    eff_cdsinit = cdsinit_path or default_cdsinit_path()
    eff_libmgr = libmgr_path or default_libmgr_il_path()

    present = [name for name in ALL_ADDON_FILES if (dest_addon / name).is_file()]
    missing = [name for name in ALL_ADDON_FILES if name not in present]

    cdsinit_hooked = False
    if eff_cdsinit.is_file():
        text = eff_cdsinit.read_text(encoding="utf-8", errors="replace")
        cdsinit_hooked = BEGIN_MARKER in text and END_MARKER in text

    libmgr_hooked = False
    if eff_libmgr.is_file():
        text_lm = eff_libmgr.read_text(encoding="utf-8", errors="replace")
        libmgr_hooked = BEGIN_MARKER in text_lm and END_MARKER in text_lm

    shadowing = detect_workspace_shadowing(
        cdsinit_path=eff_cdsinit,
        libmgr_path=eff_libmgr,
        cwd=cwd,
    )

    return {
        "installed": dest_addon.is_dir() and not missing,
        "addon_dir": str(dest_addon),
        "present_files": present,
        "missing_files": missing,
        "cdsinit_path": str(eff_cdsinit),
        "cdsinit_hooked": cdsinit_hooked,
        "libmgr_path": str(eff_libmgr),
        "libmgr_hooked": libmgr_hooked,
        "shadowing": shadowing,
    }
