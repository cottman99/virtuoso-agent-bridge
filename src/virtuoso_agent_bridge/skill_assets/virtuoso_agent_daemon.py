#!/usr/bin/env python3
"""Virtuoso ipcBeginProcess child daemon serving a 0o600 Unix Domain Socket.

Designed to run with Python 3.9+ standard library only (invoked inside Virtuoso
via ``/usr/bin/env -u LD_LIBRARY_PATH -u LD_PRELOAD <python> -u ...``).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict, Optional

_HERE = Path(__file__).resolve().parent
_CANDIDATE_SRC_ROOT = (
    Path(__file__).resolve().parents[2] if len(Path(__file__).resolve().parents) > 2 else None
)
_REPO_SRC_ROOT: Optional[Path] = (
    _CANDIDATE_SRC_ROOT
    if _CANDIDATE_SRC_ROOT is not None and (_CANDIDATE_SRC_ROOT / "virtuoso_agent_bridge").is_dir()
    else None
)
try:
    from virtuoso_agent_bridge.transport.unix_socket import (
        BridgeTimeoutError,
        SkillEvaluationError,
        SkillSocketServer,
        is_pid_alive,
        register_session,
        unregister_session,
    )
except ImportError:
    if (_HERE / "vab_unix_socket.py").is_file():
        if str(_HERE) not in sys.path:
            sys.path.insert(0, str(_HERE))
        from vab_unix_socket import (  # type: ignore[import-not-found]
            BridgeTimeoutError,
            SkillEvaluationError,
            SkillSocketServer,
            is_pid_alive,
            register_session,
            unregister_session,
        )
    elif _REPO_SRC_ROOT is not None:
        if str(_REPO_SRC_ROOT) not in sys.path:
            sys.path.insert(0, str(_REPO_SRC_ROOT))
        from virtuoso_agent_bridge.transport.unix_socket import (
            BridgeTimeoutError,
            SkillEvaluationError,
            SkillSocketServer,
            is_pid_alive,
            register_session,
            unregister_session,
        )
    else:
        raise

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None


def _set_nonblocking(fd: int) -> None:
    if _fcntl is None:
        return
    flags = _fcntl.fcntl(fd, _fcntl.F_GETFL)
    _fcntl.fcntl(fd, _fcntl.F_SETFL, flags | os.O_NONBLOCK)


def _skill_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


class VirtuosoPipeBridge:
    """Bridges serialized Unix socket eval requests to Virtuoso CIW stdin/stdout."""

    def __init__(
        self,
        *,
        virtuoso_pid: int,
        tmp_dir: Path,
        interrupt_on_timeout: bool = False,
        stdin_fd: Optional[int] = None,
        stdout_fd: Optional[int] = None,
    ) -> None:
        self.virtuoso_pid = int(virtuoso_pid)
        self.tmp_dir = tmp_dir
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(self.tmp_dir, 0o700)
        self.interrupt_on_timeout = interrupt_on_timeout
        self._stdin_fd = stdin_fd if stdin_fd is not None else sys.stdin.fileno()
        self._stdout_fd = stdout_fd if stdout_fd is not None else sys.stdout.fileno()
        self._rx_buf = bytearray()
        self._pipe_closed = threading.Event()
        self._clip_proc: Optional[subprocess.Popen[bytes]] = None
        self._clip_display: str = ""
        _set_nonblocking(self._stdin_fd)

    @property
    def pipe_closed(self) -> bool:
        return self._pipe_closed.is_set()

    def _reap_clipboard_owner(self) -> None:
        """Reap an exited clipboard helper so no zombie processes accumulate."""
        proc = self._clip_proc
        if proc is None:
            return
        if proc.poll() is None:
            return
        if proc.stdin is not None:
            with suppress(OSError, ValueError):
                proc.stdin.close()
        with suppress(OSError, subprocess.SubprocessError):
            proc.wait(timeout=0.5)
        self._clip_proc = None
        self._clip_display = ""

    def _stop_clipboard_owner(self) -> None:
        """Gracefully close and reap the active clipboard owner subprocess."""
        proc = self._clip_proc
        self._clip_proc = None
        self._clip_display = ""
        if proc is None:
            return
        if proc.stdin is not None:
            with suppress(OSError, ValueError):
                proc.stdin.close()
        if proc.poll() is None:
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                with suppress(OSError):
                    proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    with suppress(OSError):
                        proc.kill()
                    with suppress(OSError, subprocess.SubprocessError):
                        proc.wait(timeout=1.0)
        else:
            with suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=0.5)

    def _build_clipboard_command_and_env(
        self, eff_display: str
    ) -> tuple[list[str], dict[str, str]]:
        env = dict(os.environ)
        env["DISPLAY"] = eff_display
        for bad_var in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME"):
            env.pop(bad_var, None)
        standalone_clip = _HERE / "vab_clipboard.py"
        if standalone_clip.is_file():
            env.pop("PYTHONPATH", None)
            clip_cmd = [
                sys.executable,
                "-I",
                str(standalone_clip),
                "--serve-stream",
                "--display",
                eff_display,
            ]
            return clip_cmd, env
        if _REPO_SRC_ROOT is not None:
            existing_pp = env.get("PYTHONPATH", "")
            parts = [p for p in existing_pp.split(os.pathsep) if p]
            if str(_REPO_SRC_ROOT) not in parts:
                env["PYTHONPATH"] = (
                    f"{_REPO_SRC_ROOT}{os.pathsep}{existing_pp}"
                    if existing_pp
                    else str(_REPO_SRC_ROOT)
                )
        clip_cmd = [
            sys.executable,
            "-m",
            "virtuoso_agent_bridge.clipboard",
            "--serve-stream",
            "--display",
            eff_display,
        ]
        return clip_cmd, env

    def _spawn_clipboard_owner(self, payload: Dict[str, Any]) -> None:
        if sys.platform.startswith("win") or sys.platform == "darwin":
            return
        plain = str(payload.get("plain") or "")
        if not plain:
            return
        eff_display = str(payload.get("display") or os.environ.get("DISPLAY") or "").strip()
        if not eff_display:
            return

        self._reap_clipboard_owner()
        line_bytes = (
            json.dumps(
                {
                    "plain": plain,
                    "html": payload.get("html") or None,
                    "display": eff_display,
                },
                ensure_ascii=False,
            )
            + "\n"
        ).encode("utf-8")

        # Update existing persistent owner in-place (zero flicker, zero extra forks).
        if (
            self._clip_proc is not None
            and self._clip_display == eff_display
            and self._clip_proc.poll() is None
            and self._clip_proc.stdin is not None
        ):
            try:
                self._clip_proc.stdin.write(line_bytes)
                self._clip_proc.stdin.flush()
                return
            except (OSError, ValueError):
                self._stop_clipboard_owner()
        elif self._clip_proc is not None:
            self._stop_clipboard_owner()

        clip_cmd, env = self._build_clipboard_command_and_env(eff_display)
        with suppress(OSError):
            proc = subprocess.Popen(
                clip_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            if proc.stdin is not None:
                try:
                    proc.stdin.write(line_bytes)
                    proc.stdin.flush()
                except (OSError, ValueError):
                    self._clip_proc = proc
                    self._stop_clipboard_owner()
                    return
            self._clip_proc = proc
            self._clip_display = eff_display

    def _process_clip_notifications(self) -> None:
        prefix = b"@@VA_CLIP_HTML:"
        suffix = b"@@\n"
        while True:
            start = self._rx_buf.find(prefix)
            if start == -1:
                break
            end = self._rx_buf.find(suffix, start + len(prefix))
            if end == -1:
                break
            raw_chunk = bytes(self._rx_buf[start + len(prefix) : end]).strip()
            del self._rx_buf[start : end + len(suffix)]
            with suppress(Exception):
                if raw_chunk.startswith(b"{"):
                    decoded = raw_chunk.decode("utf-8")
                else:
                    decoded = base64.b64decode(raw_chunk).decode("utf-8")
                payload = json.loads(decoded)
                if isinstance(payload, dict):
                    self._spawn_clipboard_owner(payload)

    def _drain_rx_before_send(self) -> None:
        while True:
            ready, _, _ = select.select([self._stdin_fd], [], [], 0.0)
            if not ready:
                break
            try:
                chunk = os.read(self._stdin_fd, 65536)
            except BlockingIOError:
                break
            if not chunk:
                self._pipe_closed.set()
                break
            self._rx_buf.extend(chunk)
        self._process_clip_notifications()
        # Keep only bounded tail in case stale markers exist
        if len(self._rx_buf) > 1024 * 1024:
            del self._rx_buf[: len(self._rx_buf) - 262144]

    def poll_notifications(self) -> None:
        """Read non-eval async sidecar notifications when CIW pipe is idle."""
        self._reap_clipboard_owner()
        if self._pipe_closed.is_set():
            return
        self._drain_rx_before_send()

    def close(self) -> None:
        self._stop_clipboard_owner()

    def _extract_response(self, eval_id: str) -> Optional[tuple[str, str]]:
        """Extract ``(status, body)`` for ``eval_id`` from ``_rx_buf``, discarding stale data."""
        self._process_clip_notifications()
        ok_hdr = f"@@VA_BEGIN:{eval_id}:OK@@\n".encode("ascii")
        err_hdr = f"@@VA_BEGIN:{eval_id}:ERR@@\n".encode("ascii")
        end_marker = f"\n@@VA_END:{eval_id}@@\n".encode("ascii")
        alt_end = f"@@VA_END:{eval_id}@@\n".encode("ascii")

        idx_ok = self._rx_buf.find(ok_hdr)
        idx_err = self._rx_buf.find(err_hdr)
        if idx_ok == -1 and idx_err == -1:
            return None
        if idx_ok != -1 and (idx_err == -1 or idx_ok < idx_err):
            status = "OK"
            hdr_start = idx_ok
            body_start = idx_ok + len(ok_hdr)
        else:
            status = "ERR"
            hdr_start = idx_err
            body_start = idx_err + len(err_hdr)

        end_idx = self._rx_buf.find(end_marker, body_start)
        end_len = len(end_marker)
        if end_idx == -1:
            # Handle empty body immediately followed by end marker
            end_idx = self._rx_buf.find(alt_end, body_start)
            end_len = len(alt_end)
            if end_idx == -1 or end_idx != body_start:
                # Discard garbage strictly before hdr_start while waiting for end marker
                if hdr_start > 0:
                    del self._rx_buf[:hdr_start]
                return None

        raw_body = bytes(self._rx_buf[body_start:end_idx]).decode("utf-8", errors="replace")
        del self._rx_buf[: end_idx + end_len]
        return status, raw_body

    def eval_skill(self, skill_code: str, timeout_seconds: float, _req: Dict[str, Any]) -> str:
        if self._pipe_closed.is_set():
            raise SkillEvaluationError("pipe_closed", "Virtuoso IPC pipe is closed")

        self._drain_rx_before_send()
        eval_id = f"ev_{uuid.uuid4().hex[:10]}"
        tmp_il: Optional[Path] = None

        use_inline = (
            "\n" not in skill_code
            and "\r" not in skill_code
            and ";" not in skill_code
            and len(skill_code) < 1024
        )
        if use_inline:
            cmd = f"VAB_Eval({_skill_quote(eval_id)} {_skill_quote(skill_code)} nil)\n"
        else:
            fd, tmp_name = tempfile.mkstemp(
                prefix=f"vab_{eval_id}_",
                suffix=".il",
                dir=str(self.tmp_dir),
            )
            tmp_il = Path(tmp_name)
            try:
                if os.name != "nt":
                    with suppress(OSError):
                        os.chmod(tmp_il, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(f"_VAB_EvalResult = progn(\n{skill_code}\n)\n")
            except Exception:
                with suppress(OSError):
                    tmp_il.unlink()
                raise
            escaped_path = str(tmp_il).replace("\\", "/")
            cmd = f"VAB_Eval({_skill_quote(eval_id)} {_skill_quote(escaped_path)} t)\n"

        try:
            data = cmd.encode("utf-8")
            written = 0
            while written < len(data):
                written += os.write(self._stdout_fd, data[written:])

            deadline = time.monotonic() + max(0.05, float(timeout_seconds))
            while True:
                found = self._extract_response(eval_id)
                if found is not None:
                    status, body = found
                    if status == "ERR":
                        raise SkillEvaluationError(
                            "skill_error",
                            body.strip() or "SKILL evaluation error",
                        )
                    return body

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if self.interrupt_on_timeout and self.virtuoso_pid > 0:
                        with suppress(OSError):
                            os.kill(self.virtuoso_pid, signal.SIGINT)
                    raise BridgeTimeoutError(
                        f"SKILL evaluation timed out after {timeout_seconds:g}s"
                    )

                ready, _, _ = select.select([self._stdin_fd], [], [], min(0.5, remaining))
                if not ready:
                    continue
                try:
                    chunk = os.read(self._stdin_fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    self._pipe_closed.set()
                    raise SkillEvaluationError(
                        "pipe_closed",
                        "Virtuoso closed the IPC channel before replying",
                    )
                self._rx_buf.extend(chunk)
        finally:
            if tmp_il is not None:
                with suppress(OSError):
                    tmp_il.unlink()


def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Virtuoso Unix Domain Socket IPC daemon.")
    parser.add_argument("--virtuoso-pid", type=int, required=True)
    parser.add_argument("--sock", type=Path, required=True)
    parser.add_argument("--sessions-dir", type=Path, required=True)
    parser.add_argument("--version", default="")
    parser.add_argument("--display", default="")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--interrupt-on-timeout", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = _parse_args(argv)
    sock_path = Path(args.sock)
    sessions_dir_path = Path(args.sessions_dir)
    tmp_dir = sessions_dir_path / "tmp"

    bridge = VirtuosoPipeBridge(
        virtuoso_pid=args.virtuoso_pid,
        tmp_dir=tmp_dir,
        interrupt_on_timeout=bool(args.interrupt_on_timeout),
    )

    auth_token = secrets.token_urlsafe(24)

    def _info() -> Dict[str, Any]:
        return {
            "pid": int(args.virtuoso_pid),
            "daemon_pid": os.getpid(),
            "sock": str(sock_path),
            "virtuoso_version": args.version,
            "display": args.display or os.environ.get("DISPLAY"),
        }

    server = SkillSocketServer(
        sock_path,
        bridge.eval_skill,
        info_provider=_info,
        permissions=0o600,
        auth_token=auth_token,
    )

    stop_requested = threading.Event()

    def _handle_sig(_signum: int, _frame: Any) -> None:
        stop_requested.set()

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            with suppress(OSError, ValueError):
                signal.signal(sig, _handle_sig)

    try:
        server.start()
        register_session(
            pid=args.virtuoso_pid,
            sock_path=sock_path,
            sessions_dir_path=sessions_dir_path,
            daemon_pid=os.getpid(),
            display=args.display or os.environ.get("DISPLAY"),
            virtuoso_version=args.version,
            cwd=args.cwd or os.getcwd(),
            auth_token=auth_token,
        )
        sys.stderr.write(
            f"[VA-banner] pid={args.virtuoso_pid} daemon_pid={os.getpid()} sock={sock_path}\n"
        )
        sys.stderr.flush()

        while not stop_requested.is_set() and not bridge.pipe_closed:
            if args.virtuoso_pid > 0 and not is_pid_alive(args.virtuoso_pid):
                break
            if server._eval_lock.acquire(blocking=False):
                try:
                    bridge.poll_notifications()
                finally:
                    server._eval_lock.release()
            time.sleep(0.25)
    finally:
        with suppress(Exception):
            bridge.close()
        with suppress(Exception):
            server.close()
        unregister_session(
            args.virtuoso_pid,
            sessions_dir_path=sessions_dir_path,
            sock_path=sock_path,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
