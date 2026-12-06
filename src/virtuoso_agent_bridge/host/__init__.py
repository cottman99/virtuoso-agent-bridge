"""Host-side optional UI/X11 diagnostic helpers (disabled unless explicitly opted in)."""

from __future__ import annotations

from .x11_dialogs import X11WindowInfo, dismiss_non_destructive_dialog, list_x11_windows

__all__ = [
    "X11WindowInfo",
    "dismiss_non_destructive_dialog",
    "list_x11_windows",
]
