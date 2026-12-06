"""Pure-stdlib configuration loader and writer for ``virtuoso-agent-bridge``."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from .paths import agent_home, config_path

DEFAULT_COPY_LINK_FORMAT = "mcp-resource"
VALID_COPY_LINK_FORMATS: tuple[str, ...] = ("mcp-resource", "eda", "at")
VALID_MAESTRO_HOOK_POLICIES: tuple[str, ...] = ("chain", "preserve", "override", "off")


def _parse_bool(raw: Any, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        clean = raw.strip().lower()
        if clean in {"1", "true", "yes", "on"}:
            return True
        if clean in {"0", "false", "no", "off"}:
            return False
    if isinstance(raw, int):
        return raw != 0
    return default


def default_config() -> dict[str, Any]:
    """Return baseline default configuration."""
    return {
        "schema": "virtuoso-agent-bridge.config/v1",
        "virtuoso_home": None,
        "spectre_home": None,
        "docs_root": None,
        "copy_link_format": DEFAULT_COPY_LINK_FORMAT,
        "copy_html": True,
        "maestro_hook_policy": "chain",
        "allow_dialog_dismiss": False,
        "max_isolated_runs": 3,
    }


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load config merged with defaults and environment overrides."""
    cfg = default_config()
    cfg_file = Path(path) if path is not None else config_path()
    if cfg_file.is_file():
        with suppress(OSError, ValueError):
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(raw, Mapping):
                for key, val in raw.items():
                    if key in cfg or val is not None:
                        cfg[key] = val

    env_virtuoso = os.environ.get("VIRTUOSO_AGENT_IC_HOME", "").strip()
    if env_virtuoso:
        cfg["virtuoso_home"] = env_virtuoso
    env_spectre = os.environ.get("VIRTUOSO_AGENT_SPECTRE_HOME", "").strip()
    if env_spectre:
        cfg["spectre_home"] = env_spectre
    env_docs = os.environ.get("VIRTUOSO_AGENT_DOCS_ROOT", "").strip()
    if env_docs:
        cfg["docs_root"] = env_docs

    fmt = (
        os.environ.get("EDA_COPY_LINK_FORMAT", str(cfg.get("copy_link_format") or ""))
        .strip()
        .lower()
    )
    cfg["copy_link_format"] = fmt if fmt in VALID_COPY_LINK_FORMATS else DEFAULT_COPY_LINK_FORMAT

    env_html = os.environ.get("EDA_COPY_HTML", "").strip()
    if env_html:
        cfg["copy_html"] = _parse_bool(env_html, True)
    else:
        cfg["copy_html"] = _parse_bool(cfg.get("copy_html"), True)

    policy = (
        os.environ.get(
            "VIRTUOSO_AGENT_MAESTRO_HOOK_POLICY", str(cfg.get("maestro_hook_policy") or "")
        )
        .strip()
        .lower()
    )
    cfg["maestro_hook_policy"] = policy if policy in VALID_MAESTRO_HOOK_POLICIES else "chain"

    env_dismiss = os.environ.get("VIRTUOSO_AGENT_ALLOW_DIALOG_DISMISS", "").strip()
    if env_dismiss:
        cfg["allow_dialog_dismiss"] = _parse_bool(env_dismiss, False)
    else:
        cfg["allow_dialog_dismiss"] = _parse_bool(cfg.get("allow_dialog_dismiss"), False)

    try:
        cfg["max_isolated_runs"] = max(1, int(cfg.get("max_isolated_runs") or 3))
    except (TypeError, ValueError):
        cfg["max_isolated_runs"] = 3
    return cfg


def save_config(updates: Mapping[str, Any], path: Path | None = None) -> Path:
    """Persist updated configuration atomically under ``~/.virtuoso-agent/config.json``."""
    agent_home(ensure=True)
    cfg_file = Path(path) if path is not None else config_path()
    current = load_config(cfg_file)
    for key, val in updates.items():
        current[key] = val
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cfg_file.parent / f"{cfg_file.name}.tmp.{os.getpid()}"
    encoded = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, cfg_file)
    finally:
        if tmp_path.exists():
            with suppress(OSError):
                tmp_path.unlink()
    return cfg_file
