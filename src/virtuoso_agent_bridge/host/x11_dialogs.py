"""Pure-stdlib X11 window inspection and strictly opt-in non-destructive dialog helper.

Inspired by diagnostic patterns in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License),
refactored for Python 3.10+ with strict opt-in gating: modal dialog dismissal is
OFF by default and never closes save, discard, overwrite, delete, or exit prompts.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from ..config import load_config

_XWININFO_LINE_RE = re.compile(r'^\s*(0x[0-9a-fA-F]+)\s+(?:"(.*?)"|\(has no name\)):\s+(.*)$')

# Conservative allowlist of informational/blocking notification titles eligible for
# dismissal ONLY when ``allow_dialog_dismiss`` is explicitly enabled.
DEFAULT_SAFE_DISMISS_TITLES: tuple[str, ...] = (
    "Virtuoso Information",
    "License Check",
    "CDS Information",
)

# Never automatically dismiss data-loss / save-confirmation dialogs.
PROTECTED_TITLE_KEYWORDS: tuple[str, ...] = (
    "save",
    "discard",
    "overwrite",
    "delete",
    "exit",
    "quit",
    "close",
    "confirm",
    "checkout",
    "checkin",
)


@dataclass(frozen=True)
class X11WindowInfo:
    """One top-level X11 window reported by ``xwininfo -tree -root``."""

    window_id: str
    title: str
    raw_info: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_id": self.window_id,
            "title": self.title,
            "raw_info": self.raw_info,
        }


def list_x11_windows(display: str | None = None) -> list[X11WindowInfo]:
    """Return read-only list of visible X11 top-level windows via ``xwininfo``."""
    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    xwininfo = shutil.which("xwininfo")
    if not eff_display or not xwininfo:
        return []
    env = dict(os.environ)
    env["DISPLAY"] = eff_display
    try:
        proc = subprocess.run(
            [xwininfo, "-root", "-tree"],
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []

    windows: list[X11WindowInfo] = []
    for line in proc.stdout.splitlines():
        match = _XWININFO_LINE_RE.match(line)
        if not match:
            continue
        wid = match.group(1)
        title = match.group(2) or ""
        info = match.group(3).strip()
        if title:
            windows.append(X11WindowInfo(window_id=wid, title=title, raw_info=info))
    return windows


def _is_protected_title(title: str) -> bool:
    lowered = title.lower()
    return any(keyword in lowered for keyword in PROTECTED_TITLE_KEYWORDS)


def dismiss_non_destructive_dialog(
    title_pattern: str,
    *,
    display: str | None = None,
    allow_dialog_dismiss: bool | None = None,
    key: str = "Return",
) -> dict[str, Any]:
    """Dismiss an explicitly matched non-destructive X11 popup ONLY when opted in.

    By default (``allow_dialog_dismiss=False`` and no config/env override),
    this function performs read-only detection and refuses to send any key/click.
    """
    opted_in = (
        bool(allow_dialog_dismiss)
        if allow_dialog_dismiss is not None
        else bool(load_config().get("allow_dialog_dismiss", False))
    )
    if not opted_in:
        return {
            "dismissed": False,
            "reason": "opt_in_required",
            "matched_windows": [],
        }

    pattern = (title_pattern or "").strip()
    if not pattern:
        return {
            "dismissed": False,
            "reason": "empty_title_pattern",
            "matched_windows": [],
        }

    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        return {
            "dismissed": False,
            "reason": f"invalid_regex: {exc}",
            "matched_windows": [],
        }

    windows = list_x11_windows(display=display)
    matches = [w for w in windows if regex.search(w.title)]
    if not matches:
        return {
            "dismissed": False,
            "reason": "no_matching_window",
            "matched_windows": [],
        }

    safe_matches = [w for w in matches if not _is_protected_title(w.title)]
    if not safe_matches:
        return {
            "dismissed": False,
            "reason": "protected_dialog_blocked",
            "matched_windows": [w.to_dict() for w in matches],
        }

    xdotool = shutil.which("xdotool")
    if not xdotool:
        return {
            "dismissed": False,
            "reason": "xdotool_not_found",
            "matched_windows": [w.to_dict() for w in safe_matches],
        }

    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    env = dict(os.environ)
    if eff_display:
        env["DISPLAY"] = eff_display

    target = safe_matches[0]
    try:
        proc = subprocess.run(
            [xdotool, "key", "--window", target.window_id, key],
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "dismissed": False,
            "reason": f"xdotool_error: {exc}",
            "matched_windows": [w.to_dict() for w in safe_matches],
        }

    return {
        "dismissed": proc.returncode == 0,
        "reason": "ok" if proc.returncode == 0 else f"xdotool_exit_{proc.returncode}",
        "matched_windows": [w.to_dict() for w in safe_matches],
    }
