"""Bundled SKILL, Library Manager, Agent Skill, and UDS daemon assets."""

from __future__ import annotations

from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent


def copy_for_ai_il_path() -> Path:
    return ASSETS_DIR / "virtuoso_copy_for_ai.il"


def vab_init_il_path() -> Path:
    return ASSETS_DIR / "vab_init.il"


def vab_ipc_il_path() -> Path:
    return ASSETS_DIR / "vab_ipc.il"


def vab_live_il_path() -> Path:
    return ASSETS_DIR / "vab_live.il"


def cds_lib_mgr_il_path() -> Path:
    return ASSETS_DIR / "cdsLibMgr.il"


def daemon_script_path() -> Path:
    return ASSETS_DIR / "virtuoso_agent_daemon.py"


def uds_sidecar_path() -> Path:
    return ASSETS_DIR / "uds_sidecar.py"


def agent_skill_dir() -> Path:
    return ASSETS_DIR / "virtuoso-agent-bridge"
