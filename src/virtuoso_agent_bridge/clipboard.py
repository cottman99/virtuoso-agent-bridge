"""Pure-stdlib link formatting, HTML snippet generation, and async X11 dual-format clipboard."""

from __future__ import annotations

import argparse
import ctypes
import html
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

if __package__:
    from .config import load_config
    from .context_store import format_copy_link
else:  # Standalone execution via ``python3 -I vab_clipboard.py --serve-stream``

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
    "serve_x11_clipboard_stream",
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


def _configure_x11_bindings(libx11: Any) -> None:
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
    if hasattr(libx11, "XFlush"):
        libx11.XFlush.argtypes = [ctypes.c_void_p]
    if hasattr(libx11, "XSync"):
        libx11.XSync.restype = ctypes.c_int
        libx11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
    if hasattr(libx11, "XConnectionNumber"):
        libx11.XConnectionNumber.restype = ctypes.c_int
        libx11.XConnectionNumber.argtypes = [ctypes.c_void_p]
    libx11.XDestroyWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    libx11.XCloseDisplay.argtypes = [ctypes.c_void_p]


def _intern_clipboard_atoms(libx11: Any, dpy: Any) -> dict[str, int]:
    return {
        "clipboard": int(libx11.XInternAtom(dpy, b"CLIPBOARD", 0)),
        "targets": int(libx11.XInternAtom(dpy, b"TARGETS", 0)),
        "utf8": int(libx11.XInternAtom(dpy, b"UTF8_STRING", 0)),
        "text_plain_utf8": int(libx11.XInternAtom(dpy, b"text/plain;charset=utf-8", 0)),
        "text_plain": int(libx11.XInternAtom(dpy, b"text/plain", 0)),
        "text": int(libx11.XInternAtom(dpy, b"TEXT", 0)),
        "string": int(libx11.XInternAtom(dpy, b"STRING", 0)),
        "html": int(libx11.XInternAtom(dpy, b"text/html", 0)),
    }


def _encode_targets_payload(
    atoms: dict[str, int],
    *,
    has_html: bool,
) -> tuple[list[int], bytes]:
    targets_list = [
        atoms["targets"],
        atoms["utf8"],
        atoms["text_plain_utf8"],
        atoms["text_plain"],
        atoms["text"],
        atoms["string"],
    ]
    if has_html:
        targets_list.append(atoms["html"])
    targets_array = (ctypes.c_ulong * len(targets_list))(*targets_list)
    return targets_list, bytes(targets_array)


def _handle_selection_request(
    libx11: Any,
    dpy: Any,
    req: _XSelectionRequestEvent,
    atoms: dict[str, int],
    plain_bytes: bytes,
    html_bytes: bytes,
    targets_list: list[int],
    targets_raw: bytes,
) -> None:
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
    plain_atoms = (
        atoms["utf8"],
        atoms["text_plain_utf8"],
        atoms["text_plain"],
        atoms["text"],
        atoms["string"],
    )
    if req.target == atoms["targets"]:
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
    elif html_bytes and req.target == atoms["html"]:
        libx11.XChangeProperty(
            dpy,
            req.requestor,
            prop,
            atoms["html"],
            8,
            _PROP_MODE_REPLACE,
            html_bytes,
            len(html_bytes),
        )
        fulfilled = True
    elif req.target in plain_atoms:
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
    if hasattr(libx11, "XFlush"):
        libx11.XFlush(dpy)


def _install_stop_signals() -> list[bool]:
    stop_flag = [False]

    def _on_sig(_signum: int, _frame: Any) -> None:
        stop_flag[0] = True

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            with suppress(OSError, ValueError):
                signal.signal(sig, _on_sig)
    return stop_flag


def _x11_fd(libx11: Any, dpy: Any) -> int | None:
    if os.name == "nt" or not hasattr(libx11, "XConnectionNumber"):
        return None
    try:
        fd = int(libx11.XConnectionNumber(dpy))
    except Exception:
        return None
    return fd if fd >= 0 else None


def _sync_x11(libx11: Any, dpy: Any) -> None:
    if hasattr(libx11, "XFlush"):
        libx11.XFlush(dpy)
    if hasattr(libx11, "XSync"):
        libx11.XSync(dpy, 0)


def _still_owns_clipboard(libx11: Any, dpy: Any, atom_clipboard: int, win: int) -> bool:
    if hasattr(libx11, "XSync"):
        libx11.XSync(dpy, 0)
    return int(libx11.XGetSelectionOwner(dpy, atom_clipboard)) == int(win)


def serve_x11_clipboard_owner(
    plain_text: str,
    html_text: str | None = None,
    *,
    display: str | None = None,
    timeout_seconds: float | None = None,
) -> bool:
    """Serve X11 CLIPBOARD ownership for ``UTF8_STRING``/``text/plain`` and ``text/html``.

    By default (``timeout_seconds=None``), stays alive until another application
    claims CLIPBOARD ownership (``SelectionClear``) or ``SIGTERM``/``SIGINT`` is
    received—preventing X11 clipboard wipeouts on VNC/headless sessions without a
    clipboard manager. An explicit positive ``timeout_seconds`` is still honored.
    """
    libx11 = _load_x11()
    if libx11 is None:
        return push_x11_clipboard_text(plain_text, display=display)

    _configure_x11_bindings(libx11)
    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    if not eff_display:
        return False
    dpy = libx11.XOpenDisplay(eff_display.encode("utf-8"))
    if not dpy:
        return False

    stop_flag = _install_stop_signals()
    win = 0
    try:
        root = libx11.XDefaultRootWindow(dpy)
        win = libx11.XCreateSimpleWindow(dpy, root, -10, -10, 1, 1, 0, 0, 0)
        atoms = _intern_clipboard_atoms(libx11, dpy)

        libx11.XSetSelectionOwner(dpy, atoms["clipboard"], win, 0)
        _sync_x11(libx11, dpy)
        if libx11.XGetSelectionOwner(dpy, atoms["clipboard"]) != win:
            return False

        plain_bytes = plain_text.encode("utf-8")
        html_bytes = html_text.encode("utf-8") if html_text else b""
        targets_list, targets_raw = _encode_targets_payload(atoms, has_html=bool(html_bytes))

        deadline = (
            time.monotonic() + float(timeout_seconds)
            if timeout_seconds is not None and float(timeout_seconds) > 0
            else None
        )
        x_fd = _x11_fd(libx11, dpy)
        ev = _XEvent()
        while not stop_flag[0]:
            if deadline is not None and time.monotonic() >= deadline:
                return True
            while libx11.XPending(dpy) > 0:
                libx11.XNextEvent(dpy, ctypes.byref(ev))
                if ev.type == _SELECTION_CLEAR:
                    if not _still_owns_clipboard(libx11, dpy, atoms["clipboard"], win):
                        return True
                    continue
                if ev.type == _SELECTION_REQUEST:
                    _handle_selection_request(
                        libx11,
                        dpy,
                        ev.xselectionrequest,
                        atoms,
                        plain_bytes,
                        html_bytes,
                        targets_list,
                        targets_raw,
                    )
            wait_s = 0.25 if deadline is None else max(0.0, min(0.25, deadline - time.monotonic()))
            if wait_s <= 0:
                continue
            if x_fd is not None:
                with suppress(OSError, ValueError):
                    select.select([x_fd], [], [], wait_s)
            else:
                time.sleep(min(0.05, wait_s))
        return True
    finally:
        if win:
            with suppress(Exception):
                libx11.XDestroyWindow(dpy, win)
        with suppress(Exception):
            libx11.XCloseDisplay(dpy)


def serve_x11_clipboard_stream(
    *,
    display: str | None = None,
    stdin_fd: int | None = None,
) -> bool:
    """Long-lived X11 CLIPBOARD owner updated in-place via NDJSON lines on ``stdin``.

    Stays alive without any idle timeout until another X11 app claims CLIPBOARD
    (``SelectionClear``), the parent daemon closes ``stdin`` (EOF), or a stop
    signal arrives. Consecutive copies update the served payload in-place with
    zero window teardown flicker and zero extra subprocess forks.
    """
    libx11 = _load_x11()
    if libx11 is None:
        return False

    _configure_x11_bindings(libx11)
    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    if not eff_display:
        return False

    eff_stdin_fd = stdin_fd if stdin_fd is not None else sys.stdin.fileno()
    buf = bytearray()

    def _read_first_payload() -> dict[str, Any] | None:
        while True:
            nl = buf.find(b"\n")
            if nl != -1:
                line = bytes(buf[:nl]).strip()
                del buf[: nl + 1]
                if not line:
                    continue
                with suppress(ValueError):
                    parsed = json.loads(line.decode("utf-8", errors="replace"))
                    if isinstance(parsed, dict) and parsed.get("plain"):
                        return parsed
                continue
            chunk = os.read(eff_stdin_fd, 65536)
            if not chunk:
                if buf.strip():
                    with suppress(ValueError):
                        parsed = json.loads(bytes(buf).decode("utf-8", errors="replace"))
                        if isinstance(parsed, dict) and parsed.get("plain"):
                            return parsed
                return None
            buf.extend(chunk)

    first = _read_first_payload()
    if first is None:
        return True

    eff_display = str(first.get("display") or eff_display).strip()
    if not eff_display:
        return False
    dpy = libx11.XOpenDisplay(eff_display.encode("utf-8"))
    if not dpy:
        return False

    stop_flag = _install_stop_signals()
    win = 0
    try:
        root = libx11.XDefaultRootWindow(dpy)
        win = libx11.XCreateSimpleWindow(dpy, root, -10, -10, 1, 1, 0, 0, 0)
        atoms = _intern_clipboard_atoms(libx11, dpy)

        plain_bytes = str(first.get("plain") or "").encode("utf-8")
        html_raw = first.get("html")
        html_bytes = str(html_raw).encode("utf-8") if html_raw else b""
        targets_list, targets_raw = _encode_targets_payload(atoms, has_html=bool(html_bytes))

        libx11.XSetSelectionOwner(dpy, atoms["clipboard"], win, 0)
        _sync_x11(libx11, dpy)
        if libx11.XGetSelectionOwner(dpy, atoms["clipboard"]) != win:
            return False

        def _apply_one_buffered_update() -> bool:
            nonlocal plain_bytes, html_bytes, targets_list, targets_raw
            while True:
                nl = buf.find(b"\n")
                if nl == -1:
                    return False
                line = bytes(buf[:nl]).strip()
                del buf[: nl + 1]
                if not line:
                    continue
                with suppress(ValueError):
                    upd = json.loads(line.decode("utf-8", errors="replace"))
                    if isinstance(upd, dict) and upd.get("plain"):
                        plain_bytes = str(upd.get("plain") or "").encode("utf-8")
                        u_html = upd.get("html")
                        html_bytes = str(u_html).encode("utf-8") if u_html else b""
                        targets_list, targets_raw = _encode_targets_payload(
                            atoms, has_html=bool(html_bytes)
                        )
                        libx11.XSetSelectionOwner(dpy, atoms["clipboard"], win, 0)
                        _sync_x11(libx11, dpy)
                        return True

        x_fd = _x11_fd(libx11, dpy)
        ev = _XEvent()
        while not stop_flag[0]:
            while libx11.XPending(dpy) > 0:
                libx11.XNextEvent(dpy, ctypes.byref(ev))
                if ev.type == _SELECTION_CLEAR:
                    # A delayed SelectionClear from Virtuoso's hiSetClipboard can arrive
                    # after we already reclaimed CLIPBOARD on a newer NDJSON update (or
                    # while that update is already queued on stdin). Only exit if another
                    # X11 client currently owns CLIPBOARD after syncing.
                    reclaimed = _apply_one_buffered_update()
                    if not reclaimed and os.name != "nt":
                        with suppress(OSError, ValueError):
                            r_stdin, _, _ = select.select([eff_stdin_fd], [], [], 0.0)
                            if eff_stdin_fd in r_stdin:
                                chunk = os.read(eff_stdin_fd, 65536)
                                if not chunk:
                                    return True
                                buf.extend(chunk)
                                _apply_one_buffered_update()
                    if not _still_owns_clipboard(libx11, dpy, atoms["clipboard"], win):
                        return True
                    continue
                if ev.type == _SELECTION_REQUEST:
                    _handle_selection_request(
                        libx11,
                        dpy,
                        ev.xselectionrequest,
                        atoms,
                        plain_bytes,
                        html_bytes,
                        targets_list,
                        targets_raw,
                    )

            # Drain any already-buffered NDJSON lines (coalesced in a prior os.read)
            # before blocking on select/os.read so no queued update is dropped on EOF.
            if _apply_one_buffered_update():
                continue

            watch_fds = [eff_stdin_fd] if x_fd is None else [x_fd, eff_stdin_fd]
            ready: list[int] = []
            if os.name == "nt" and x_fd is None:
                ready = [eff_stdin_fd]
            else:
                try:
                    ready, _, _ = select.select(
                        watch_fds, [], [], 0.25 if x_fd is not None else 0.05
                    )
                except (OSError, ValueError):
                    return True

            if eff_stdin_fd in ready:
                try:
                    chunk = os.read(eff_stdin_fd, 65536)
                except OSError:
                    return True
                if not chunk:
                    # Parent daemon exited or closed pipe -> release cleanly.
                    return True
                buf.extend(chunk)
                _apply_one_buffered_update()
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
    timeout_seconds: float | None = None,
) -> subprocess.Popen[bytes] | None:
    """Spawn a detached subprocess hosting X11 ``text/plain`` + ``text/html`` clipboard."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return None
    eff_display = (display or os.environ.get("DISPLAY") or "").strip()
    if not eff_display:
        return None
    payload_obj: dict[str, Any] = {
        "plain": plain_text,
        "html": html_text,
        "display": eff_display,
    }
    if timeout_seconds is not None and float(timeout_seconds) > 0:
        payload_obj["timeout_seconds"] = float(timeout_seconds)
    payload = json.dumps(payload_obj, ensure_ascii=False)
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
    parser.add_argument("--serve-stream", action="store_true")
    parser.add_argument("--plain", default="")
    parser.add_argument("--html", default="")
    parser.add_argument("--display", default="")
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="Optional finite lifetime in seconds (0 = stay alive until SelectionClear/EOF).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.serve_stream:
        ok = serve_x11_clipboard_stream(display=args.display or None)
        return 0 if ok else 1

    plain = args.plain
    html_payload = args.html or None
    display = args.display or None
    timeout: float | None = float(args.timeout) if args.timeout and args.timeout > 0 else None
    if args.serve_json:
        raw = sys.stdin.read()
        data: dict[str, Any] = json.loads(raw) if raw.strip() else {}
        plain = str(data.get("plain") or "")
        html_payload = str(data.get("html")) if data.get("html") else None
        display = str(data.get("display")) if data.get("display") else None
        raw_t = data.get("timeout_seconds")
        timeout = float(raw_t) if raw_t is not None and float(raw_t) > 0 else None
    if not plain:
        return 1
    ok = serve_x11_clipboard_owner(plain, html_payload, display=display, timeout_seconds=timeout)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
