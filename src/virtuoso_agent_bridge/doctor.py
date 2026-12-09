"""Pure-stdlib environment & bridge health diagnostics (``virtuoso-agent doctor``)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from .addon_installer import addon_status
from .config import load_config
from .context_store import list_context_refs
from .discovery import (
    discover_docs_roots,
    discover_ic_installations,
    discover_ocean_binary,
    discover_spectre_binary,
)
from .docs_backend import VirtuosoDocsBackend
from .paths import addon_dir, agent_home, contexts_dir, sessions_dir
from .skill_assets import copy_for_ai_il_path, daemon_script_path
from .skill_installer import agent_skill_status
from .transport.unix_socket import list_sessions
from .uds_client import probe_session


def run_doctor(
    *,
    sessions_path: Path | None = None,
    contexts_path: Path | None = None,
    target_addon_dir: Path | None = None,
    cdsinit_path: Path | None = None,
    libmgr_path: Path | None = None,
    skill_target_dir: Path | None = None,
    explicit_docs_root: str | Path | None = None,
    probe_live_sessions: bool = True,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Run non-destructive health diagnostics across Cadence, addon, docs, and UDS sessions."""
    cfg = load_config()
    ic_installs = [inst.to_dict() for inst in discover_ic_installations()]
    spectre_bin = discover_spectre_binary()
    ocean_bin = discover_ocean_binary()
    docs_root, more_info_dir = discover_docs_roots(explicit_docs_root)
    docs_state = VirtuosoDocsBackend().status(explicit_docs_root=docs_root)
    addon_state = addon_status(
        target_addon_dir=target_addon_dir or addon_dir(ensure=False),
        cdsinit_path=cdsinit_path,
        libmgr_path=libmgr_path,
        cwd=cwd,
    )
    skill_state = agent_skill_status(target_dir=skill_target_dir)

    sdir = sessions_path or sessions_dir(ensure=False)
    cdir = contexts_path or contexts_dir(ensure=False)
    active_sessions = list_sessions(sdir, reap=True)
    probed_sessions: list[dict[str, Any]] = []
    for sess in active_sessions:
        entry = dict(sess)
        if probe_live_sessions and sess.get("sock"):
            probe = probe_session(sess["sock"], token=sess.get("token"), timeout_seconds=1.5)
            entry["reachable"] = probe["reachable"]
            entry["probe_error"] = probe["error"]
        probed_sessions.append(entry)

    ctx_summary = list_context_refs(limit=5, directory=cdir)
    has_sidecar_py = Path("/usr/bin/python3").is_file() or bool(shutil.which("python3"))

    runtime_ok = True
    try:
        import eda_bridge_runtime  # noqa: F401
    except ImportError:
        runtime_ok = False

    shadowing = addon_state.get("shadowing") or {}
    warnings = list(shadowing.get("warnings") or [])

    return {
        "status": "ready" if runtime_ok else "degraded",
        "ok": runtime_ok,
        "agent_home": str(agent_home()),
        "il_asset": str(copy_for_ai_il_path()),
        "daemon_asset": str(daemon_script_path()),
        "warnings": warnings,
        "python": {
            "executable": sys.executable,
            "version": (
                f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
            ),
            "sidecar_python3_available": has_sidecar_py,
            "eda_bridge_runtime_importable": runtime_ok,
        },
        "config": cfg,
        "installations": ic_installs,
        "spectre_bin": str(spectre_bin) if spectre_bin else None,
        "ocean_bin": str(ocean_bin) if ocean_bin else None,
        "docs": {
            **docs_state,
            "more_info_dir": str(more_info_dir) if more_info_dir else None,
        },
        "addon": addon_state,
        "agent_skill": skill_state,
        "sessions": {
            "count": len(probed_sessions),
            "items": probed_sessions,
        },
        "contexts": {
            "latest_id": ctx_summary.get("latest_id"),
            "recent_count": len(ctx_summary.get("contexts", [])),
        },
    }
