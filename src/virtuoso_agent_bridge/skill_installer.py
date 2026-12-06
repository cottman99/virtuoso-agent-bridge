"""Pure-stdlib Codex/Agents skill installer for ``virtuoso-agent-bridge``."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from .skill_assets import agent_skill_dir

SKILL_NAME = "virtuoso-agent-bridge"


def default_skill_target_dir(*, home_dir: Path | None = None) -> Path:
    env_dir = os.environ.get("VIRTUOSO_AGENT_SKILL_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    base = Path(home_dir) if home_dir is not None else Path.home()
    return base / ".codex" / "skills" / SKILL_NAME


def install_agent_skill(*, target_dir: Path | None = None) -> dict[str, Any]:
    """Copy the bundled ``SKILL.md`` + ``agents/openai.yaml`` into Codex skills dir."""
    src = agent_skill_dir()
    if not (src / "SKILL.md").is_file():
        raise FileNotFoundError(f"Bundled SKILL.md not found under {src}")
    dst = Path(target_dir) if target_dir is not None else default_skill_target_dir()
    dst.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for item in src.rglob("*"):
        if not item.is_file():
            continue
        rel = item.relative_to(src)
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, out)
        copied.append(rel.as_posix())
    return {
        "ok": True,
        "skill_name": SKILL_NAME,
        "target_dir": str(dst),
        "files": sorted(copied),
    }


def uninstall_agent_skill(*, target_dir: Path | None = None) -> dict[str, Any]:
    dst = Path(target_dir) if target_dir is not None else default_skill_target_dir()
    removed = False
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
        removed = not dst.exists()
    return {
        "ok": True,
        "skill_name": SKILL_NAME,
        "target_dir": str(dst),
        "removed": removed,
    }


def agent_skill_status(*, target_dir: Path | None = None) -> dict[str, Any]:
    dst = Path(target_dir) if target_dir is not None else default_skill_target_dir()
    skill_md = dst / "SKILL.md"
    yaml_file = dst / "agents" / "openai.yaml"
    return {
        "installed": skill_md.is_file(),
        "skill_name": SKILL_NAME,
        "target_dir": str(dst),
        "has_skill_md": skill_md.is_file(),
        "has_openai_yaml": yaml_file.is_file(),
    }
