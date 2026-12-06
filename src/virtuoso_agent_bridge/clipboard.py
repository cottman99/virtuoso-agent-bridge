"""Pure-stdlib link formatting, HTML snippet generation, and async X11 dual-format clipboard."""

from __future__ import annotations

import argparse
import ctypes
import html
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

if __package__:
    from .config import load_config
    from .context_store import format_copy_link
else:  # Standalone execution via ``python3 vab_clipboard.py --serve-json``

    def load_config() -> dict[str, Any]:
        return {"copy_html": True}

    def format_copy_link(
        context_id: str,
        label: str,
        *,
        fmt: str | None = None,
    ) -> str:
        _ = fmt
        return f"[{label}](eda://c/{context_id})"


__all__ = [
    "build_copy_html",
    "copy_html_enabled",
    "format_copy_link",
    "push_x11_clipboard_text",
    "serve_x11_clipboard_owner",
    "spawn_async_clipboard_owner",
]


def copy_html_enabled() -> bool:
    """Return True when HTML clipboard enhancement (``text/html``) is enabled."""
    return bool(load_config().get("copy_html", True))


def build_copy_html(
    plain_text: str,
    *,
    label: str | None = None,
    uri: str | None = None,
    fmt: str | None = None,
) -> str:
    """Render a compact HTML anchor/span payload for rich editors and Electron clients."""
    eff_label = (label or plain_text).strip() or plain_text
    eff_uri = (uri or "").strip()
    if not eff_uri and "](" in plain_text and plain_text.endswith(")"):
        eff_uri = plain_text.rsplit("](", 1)[1][:-1].strip()
    esc_text = html.escape(eff_label, quote=True)
    if eff_uri:
        esc_href = html.escape(eff_uri, quote=True)
        return (
            f'<a href="{esc_href}" data-eda-uri="{esc_href}" '
            f'data-eda-copy-format="{html.escape((fmt or "mcp-resource"), quote=True)}">'
            f"{esc_text}</a>"
        )
    return f"<span>{html.escape(plain_text, quote=True)}</span>"


def push_x11_clipboard_text(
    plain_text: str,
    *,
    display: str | None = None,
) -> bool:
    """Fallback one-shot clipboard write via ``xclip`` or ``xsel`` when available."""
    env = dict(os.environ)
    if display:
        env["DISPLAY"] = display
    xclip = shutil.which("xclip")
    if xclip:
        ok_all = True
        for sel in ("clipboard", "primary"):
            try:
                proc = subprocess.run(
                    [xclip, "-selection", sel, "-i"],
                    input=plain_text.encode("utf-8"),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    check=False,
                )
                if proc.returncode != 0:
                    ok_all = False
            except (OSError, subprocess.SubprocessError):
                ok_all = False
        return ok_all
    xsel = shutil.which("xsel")
    if xsel:
        try:
            proc = subprocess.run(
                [xsel, "--clipboard", "--input"],
                input=plain_text.encode("utf-8"),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return False


# Minimal ctypes structs for X11 SelectionRequest event handling
class _XSelectionRequestEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("owner", ctypes.c_ulong),
        ("requestor", ctypes.c_ulong),
        ("selection", ctypes.c_ulong),
        ("target", ctypes.c_ulong),
        ("property", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
    ]


class _XSelectionEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("requestor", ctypes.c_ulong),
        ("selection", ctypes.c_ulong),
        ("target", ctypes.c_ulong),
        ("property", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xselectionrequest", _XSelectionRequestEvent),
        ("xselection", _XSelectionEvent),
        ("pad", ctypes.c_long * 24),
    ]


_SELECTION_CLEAR = 29
_SELECTION_REQUEST = 30
_PROP_MODE_REPLACE = 0
_XA_ATOM = 4


def _load_x11() -> ctypes.CDLL | None:
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return None
    for name in ("libX11.so.6", "libX11.so"):
        with suppress(OSError):
            return ctypes.CDLL(name)
    return None


def serve_x11_clipboard_owner(
    plain_text: str,
    html_text: str | None = None,
    *,
    display: str | None = None,
    timeout_seconds: float = 90.0,
) -> bool:
    """Serve X11 CLIPBOARD ownership for ``UTF8_STRING``/``text/plain`` and ``text/html``.

    Exits cleanly once another application claims CLIPBOARD ownership or after
    ``timeout_seconds`` elapses. Returns False if X11 cannot be opened.
    """
    libx11 = _load_x11()
    if libx11 is None:
        return push_x11_clipboard_text(plain_text, display=display)

    libx11.XOpenDisplay.restype = ctypes.c_void_p
    libx11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    libx11.XDefaultRootWindow.restype = ctypes.c_ulong
    libx11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    libx11.XCreateSimpleWindow.restype = ctypes.c_ulong
    libx11.XCreateSimpleWindow.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_ulong,
        ctypes.c_ulong,
    ]
    libx11.XInternAtom.restype = ctypes.c_ulong
    libx11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    libx11.XSetSelectionOwner.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
    ]
    libx11.XGetSelectionOwner.restype = ctypes.c_ulong
    libx11.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    libx11.XPending.restype = ctypes.c_int
    libx11.XPending.argtypes = [ctypes.c_void_p]
    libx11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(_XEvent)]
    libx11.XChangeProperty.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    libx11.XSendEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_long,
        ctypes.POINTER(_XEvent),
    ]
    libx11.XDestroyWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    libx11.XCloseDisplay.argtypes = [ctypes.c_void_p]

    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    if not eff_display:
        return False
    dpy = libx11.XOpenDisplay(eff_display.encode("utf-8"))
    if not dpy:
        return False

    win = 0
    try:
        root = libx11.XDefaultRootWindow(dpy)
        win = libx11.XCreateSimpleWindow(dpy, root, -10, -10, 1, 1, 0, 0, 0)
        atom_clipboard = libx11.XInternAtom(dpy, b"CLIPBOARD", 0)
        atom_targets = libx11.XInternAtom(dpy, b"TARGETS", 0)
        atom_utf8 = libx11.XInternAtom(dpy, b"UTF8_STRING", 0)
        atom_text_plain = libx11.XInternAtom(dpy, b"text/plain;charset=utf-8", 0)
        atom_text = libx11.XInternAtom(dpy, b"TEXT", 0)
        atom_string = libx11.XInternAtom(dpy, b"STRING", 0)
        atom_html = libx11.XInternAtom(dpy, b"text/html", 0)

        libx11.XSetSelectionOwner(dpy, atom_clipboard, win, 0)
        if libx11.XGetSelectionOwner(dpy, atom_clipboard) != win:
            return False

        plain_bytes = plain_text.encode("utf-8")
        html_bytes = html_text.encode("utf-8") if html_text else b""
        targets_list = [atom_targets, atom_utf8, atom_text_plain, atom_text, atom_string]
        if html_bytes:
            targets_list.append(atom_html)
        targets_array = (ctypes.c_ulong * len(targets_list))(*targets_list)
        targets_raw = bytes(targets_array)

        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        ev = _XEvent()
        while time.monotonic() < deadline:
            while libx11.XPending(dpy) > 0:
                libx11.XNextEvent(dpy, ctypes.byref(ev))
                if ev.type == _SELECTION_CLEAR:
                    return True
                if ev.type == _SELECTION_REQUEST:
                    req = ev.xselectionrequest
                    reply = _XEvent()
                    reply.xselection.type = 31  # SelectionNotify
                    reply.xselection.serial = req.serial
                    reply.xselection.send_event = 1
                    reply.xselection.display = req.display
                    reply.xselection.requestor = req.requestor
                    reply.xselection.selection = req.selection
                    reply.xselection.target = req.target
                    reply.xselection.time = req.time
                    prop = req.property or req.target
                    fulfilled = False
                    if req.target == atom_targets:
                        libx11.XChangeProperty(
                            dpy,
                            req.requestor,
                            prop,
                            _XA_ATOM,
                            32,
                            _PROP_MODE_REPLACE,
                            targets_raw,
                            len(targets_list),
                        )
                        fulfilled = True
                    elif html_bytes and req.target == atom_html:
                        libx11.XChangeProperty(
                            dpy,
                            req.requestor,
                            prop,
                            atom_html,
                            8,
                            _PROP_MODE_REPLACE,
                            html_bytes,
                            len(html_bytes),
                        )
                        fulfilled = True
                    elif req.target in (atom_utf8, atom_text_plain, atom_text, atom_string):
                        libx11.XChangeProperty(
                            dpy,
                            req.requestor,
                            prop,
                            req.target,
                            8,
                            _PROP_MODE_REPLACE,
                            plain_bytes,
                            len(plain_bytes),
                        )
                        fulfilled = True
                    reply.xselection.property = prop if fulfilled else 0
                    libx11.XSendEvent(dpy, req.requestor, 0, 0, ctypes.byref(reply))
            time.sleep(0.05)
        return True
    finally:
        if win:
            with suppress(Exception):
                libx11.XDestroyWindow(dpy, win)
        with suppress(Exception):
            libx11.XCloseDisplay(dpy)


def spawn_async_clipboard_owner(
    plain_text: str,
    html_text: str | None = None,
    *,
    display: str | None = None,
    timeout_seconds: float = 90.0,
) -> subprocess.Popen[bytes] | None:
    """Spawn a detached subprocess hosting X11 ``text/plain`` + ``text/html`` clipboard."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return None
    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    if not eff_display:
        return None
    payload = json.dumps(
        {
            "plain": plain_text,
            "html": html_text,
            "display": eff_display,
            "timeout_seconds": float(timeout_seconds),
        },
        ensure_ascii=False,
    )
    env = dict(os.environ)
    env["DISPLAY"] = eff_display
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "virtuoso_agent_bridge.clipboard", "--serve-json"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except OSError:
        return None
    if proc.stdin is not None:
        with suppress(OSError, ValueError):
            proc.stdin.write(payload.encode("utf-8"))
            proc.stdin.close()
    return proc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Async X11 dual-format clipboard helper")
    parser.add_argument("--serve-json", action="store_true")
    parser.add_argument("--plain", default="")
    parser.add_argument("--html", default="")
    parser.add_argument("--display", default="")
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args(list(argv) if argv is not None else None)

    plain = args.plain
    html_payload = args.html or None
    display = args.display or None
    timeout = args.timeout
    if args.serve_json:
        raw = sys.stdin.read()
        data: dict[str, Any] = json.loads(raw) if raw.strip() else {}
        plain = str(data.get("plain") or "")
        html_payload = str(data.get("html")) if data.get("html") else None
        display = str(data.get("display")) if data.get("display") else None
        timeout = float(data.get("timeout_seconds") or 90.0)
    if not plain:
        return 1
    ok = serve_x11_clipboard_owner(plain, html_payload, display=display, timeout_seconds=timeout)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
