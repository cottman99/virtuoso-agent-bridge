"""Pure-stdlib Unix Domain Socket (0o600) length-prefixed JSON-Lines client/server & session GC.

Designed to depend strictly on the Python standard library and run on both
Python 3.9+ (inside Cadence Virtuoso ``ipcBeginProcess`` child daemons) and
Python 3.10+ (inside the ``eda-bridge-runtime`` Protocol v2 server).
"""

from __future__ import annotations

import errno
import json
import os
import secrets
import socket
import struct
import threading
import time
import uuid
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Tuple, Union

SESSION_SCHEMA = "virtuoso.session/v1"
MAX_FRAME_BYTES = 64 * 1024 * 1024
_HEADER_STRUCT = struct.Struct(">I")

AddressType = Union[str, Path, Tuple[str, int]]


class UnixSocketError(RuntimeError):
    """Base error for Unix socket framing and session transport."""


class ProtocolFrameError(UnixSocketError):
    """Raised when a socket frame is malformed, oversized, or mismatched."""


class BridgeTimeoutError(TimeoutError, UnixSocketError):
    """Raised only on genuine socket/evaluation timeouts (never via string matching)."""


class SkillEvaluationError(UnixSocketError):
    """Raised when the remote SKILL evaluator reports a structured error frame."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = str(code or "skill_error")
        self.message = str(message or "SKILL evaluation failed")
        self.details = dict(details or {})


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_sessions_dir() -> Path:
    raw = (
        os.environ.get("VIRTUOSO_AGENT_DATA_DIR", "").strip()
        or os.environ.get("VIRTUOSO_AGENT_HOME", "").strip()
    )
    base = Path(raw).expanduser().resolve() if raw else (Path.home() / ".virtuoso-agent")
    return base / "sessions"


def _ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with suppress(OSError):
            os.chmod(path, 0o700)
    return path


def is_pid_alive(pid: int) -> bool:
    """Return True if ``pid`` corresponds to a live non-zombie OS process."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return int(exit_code.value) == 259
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        if exc.errno == errno.ESRCH:
            return False
        return exc.errno == errno.EPERM

    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        with suppress(OSError, ValueError, IndexError):
            content = proc_stat.read_text(encoding="utf-8", errors="replace")
            rparen = content.rfind(")")
            if rparen != -1:
                state = content[rparen + 2 : rparen + 3]
                if state == "Z":
                    return False
    return True


def encode_frame(payload: Mapping[str, Any], *, max_frame_bytes: int = MAX_FRAME_BYTES) -> bytes:
    """Encode a JSON object as a 4-byte length-prefixed JSON-Lines frame."""
    if not isinstance(payload, Mapping):
        raise ProtocolFrameError("frame payload must be a mapping")
    line = json.dumps(dict(payload), ensure_ascii=False, separators=(",", ":")) + "\n"
    body = line.encode("utf-8")
    if len(body) > max_frame_bytes:
        raise ProtocolFrameError(
            f"frame size {len(body)} exceeds max_frame_bytes={max_frame_bytes}"
        )
    return _HEADER_STRUCT.pack(len(body)) + body


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly ``n`` bytes across fragmented socket reads."""
    if n < 0:
        raise ValueError("n must be non-negative")
    if n == 0:
        return b""
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except socket.timeout as exc:
            raise BridgeTimeoutError("socket read timed out") from exc
        if not chunk:
            if not chunks:
                raise EOFError("socket closed before frame header")
            raise ProtocolFrameError(
                f"truncated socket frame: expected {n} bytes, got {n - remaining}"
            )
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(sock: socket.socket, *, max_frame_bytes: int = MAX_FRAME_BYTES) -> dict[str, Any]:
    """Read and decode one 4-byte length-prefixed JSON-Lines frame."""
    header = recv_exact(sock, _HEADER_STRUCT.size)
    (length,) = _HEADER_STRUCT.unpack(header)
    if length <= 0 or length > max_frame_bytes:
        raise ProtocolFrameError(
            f"invalid frame length {length} (max_frame_bytes={max_frame_bytes})"
        )
    body = recv_exact(sock, length)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProtocolFrameError(f"invalid UTF-8 in frame: {exc}") from exc
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProtocolFrameError(f"invalid JSON in frame: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ProtocolFrameError("frame JSON must be an object")
    return parsed


def write_frame(
    sock: socket.socket,
    payload: Mapping[str, Any],
    *,
    max_frame_bytes: int = MAX_FRAME_BYTES,
) -> None:
    """Encode and send one length-prefixed JSON-Lines frame."""
    frame = encode_frame(payload, max_frame_bytes=max_frame_bytes)
    try:
        sock.sendall(frame)
    except socket.timeout as exc:
        raise BridgeTimeoutError("socket write timed out") from exc


def register_session(
    *,
    pid: int,
    sock_path: Union[str, Path],
    sessions_dir_path: Optional[Path] = None,
    daemon_pid: Optional[int] = None,
    display: Optional[str] = None,
    virtuoso_version: Optional[str] = None,
    cwd: Optional[str] = None,
    hostname: Optional[str] = None,
    started_at: Optional[str] = None,
    auth_token: Optional[str] = None,
) -> Path:
    """Atomically write ``~/.virtuoso-agent/sessions/<pid>.json`` with ``0o600``."""
    sdir = _ensure_private_dir(
        Path(sessions_dir_path) if sessions_dir_path is not None else _default_sessions_dir()
    )
    record: dict[str, Any] = {
        "schema": SESSION_SCHEMA,
        "pid": int(pid),
        "daemon_pid": int(daemon_pid) if daemon_pid is not None else os.getpid(),
        "sock": str(sock_path),
        "display": display if display is not None else os.environ.get("DISPLAY"),
        "virtuoso_version": virtuoso_version or "",
        "cwd": cwd or os.getcwd(),
        "hostname": hostname or socket.gethostname(),
        "started_at": started_at or _utc_now(),
    }
    if auth_token:
        record["token"] = str(auth_token)
    final_path = sdir / f"{int(pid)}.json"
    tmp_path = sdir / f"{int(pid)}.json.tmp.{os.getpid()}.{uuid.uuid4().hex[:6]}"
    encoded = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, final_path)
    finally:
        if tmp_path.exists():
            with suppress(OSError):
                tmp_path.unlink()
    return final_path


def unregister_session(
    pid: int,
    *,
    sessions_dir_path: Optional[Path] = None,
    sock_path: Optional[Union[str, Path]] = None,
) -> None:
    """Remove session registry JSON and socket file for ``pid``."""
    sdir = Path(sessions_dir_path) if sessions_dir_path is not None else _default_sessions_dir()
    with suppress(OSError):
        (sdir / f"{int(pid)}.json").unlink()
    with suppress(OSError):
        (sdir / f"{int(pid)}.sock").unlink()
    if sock_path is not None:
        with suppress(OSError):
            Path(sock_path).unlink()


def reap_dead_sessions(
    sessions_dir_path: Optional[Path] = None,
    *,
    is_alive: Optional[Callable[[int], bool]] = None,
    stale_corrupt_age_seconds: float = 5.0,
) -> list[int]:
    """Remove dead ``<pid>.json`` and orphan ``<pid>.sock`` entries; return reaped PIDs."""
    sdir = Path(sessions_dir_path) if sessions_dir_path is not None else _default_sessions_dir()
    if not sdir.is_dir():
        return []
    alive_fn = is_alive or is_pid_alive
    reaped: list[int] = []
    seen_reaped: set[int] = set()
    now = time.time()

    for json_path in sorted(sdir.glob("*.json")):
        stem_pid: Optional[int] = None
        if json_path.stem.isdigit():
            stem_pid = int(json_path.stem)
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            with suppress(OSError):
                age = now - json_path.stat().st_mtime
                if age >= stale_corrupt_age_seconds:
                    json_path.unlink()
                    if stem_pid is not None:
                        with suppress(OSError):
                            (sdir / f"{stem_pid}.sock").unlink()
                        if stem_pid not in seen_reaped:
                            seen_reaped.add(stem_pid)
                            reaped.append(stem_pid)
            continue

        if not isinstance(data, dict) or not isinstance(data.get("pid"), int):
            with suppress(OSError):
                age = now - json_path.stat().st_mtime
                if age >= stale_corrupt_age_seconds:
                    json_path.unlink()
            continue

        pid = int(data["pid"])
        daemon_pid_raw = data.get("daemon_pid")
        daemon_alive = True
        if isinstance(daemon_pid_raw, int) and not isinstance(daemon_pid_raw, bool):
            daemon_alive = alive_fn(int(daemon_pid_raw))
        if alive_fn(pid) and daemon_alive:
            continue

        with suppress(OSError):
            json_path.unlink()
        with suppress(OSError):
            (sdir / f"{pid}.sock").unlink()
        raw_sock = data.get("sock")
        if isinstance(raw_sock, str) and raw_sock.strip():
            cand = Path(raw_sock)
            with suppress(OSError, ValueError):
                if cand.resolve().parent == sdir.resolve() and cand.exists():
                    cand.unlink()
        if pid not in seen_reaped:
            seen_reaped.add(pid)
            reaped.append(pid)

    for sock_path in sorted(sdir.glob("*.sock")):
        if not sock_path.stem.isdigit():
            continue
        pid = int(sock_path.stem)
        if alive_fn(pid):
            continue
        with suppress(OSError):
            sock_path.unlink()
        if pid not in seen_reaped:
            seen_reaped.add(pid)
            reaped.append(pid)

    return reaped


def list_sessions(
    sessions_dir_path: Optional[Path] = None,
    *,
    reap: bool = True,
    is_alive: Optional[Callable[[int], bool]] = None,
) -> list[dict[str, Any]]:
    """Return active Virtuoso session descriptors sorted newest-first."""
    sdir = Path(sessions_dir_path) if sessions_dir_path is not None else _default_sessions_dir()
    if not sdir.is_dir():
        return []
    if reap:
        reap_dead_sessions(sdir, is_alive=is_alive)
    alive_fn = is_alive or is_pid_alive
    sessions: list[dict[str, Any]] = []
    for json_path in sdir.glob("*.json"):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("pid"), int):
            continue
        pid = int(data["pid"])
        if not alive_fn(pid):
            continue
        sessions.append(data)
    sessions.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)
    return sessions


def select_session(
    sessions_dir_path: Optional[Path] = None,
    *,
    pid: Optional[int] = None,
    sock: Optional[Union[str, Path]] = None,
    display: Optional[str] = None,
    cwd: Optional[str] = None,
    is_alive: Optional[Callable[[int], bool]] = None,
) -> Optional[dict[str, Any]]:
    """Resolve an exact session by ``pid``/``sock`` or uniquely matching live session."""
    sessions = list_sessions(sessions_dir_path, reap=True, is_alive=is_alive)
    if pid is not None:
        target_pid = int(pid)
        for sess in sessions:
            if int(sess.get("pid") or 0) == target_pid:
                return sess
        return None
    if sock is not None:
        target_sock = str(sock)
        for sess in sessions:
            if str(sess.get("sock") or "") == target_sock:
                return sess
        return None
    candidates = sessions
    if display:
        disp_matches = [s for s in candidates if s.get("display") == display]
        if disp_matches:
            candidates = disp_matches
    if cwd:
        norm_cwd = os.path.normcase(str(cwd).rstrip("/\\"))
        cwd_matches = [
            s
            for s in candidates
            if s.get("cwd") and os.path.normcase(str(s["cwd"]).rstrip("/\\")) == norm_cwd
        ]
        if cwd_matches:
            candidates = cwd_matches
    return candidates[0] if candidates else None


class SkillSocketServer:
    """Multi-client length-prefixed JSON-Lines socket server for Virtuoso SKILL."""

    def __init__(
        self,
        address: AddressType,
        eval_handler: Callable[[str, float, dict[str, Any]], str],
        *,
        info_provider: Optional[Callable[[], dict[str, Any]]] = None,
        permissions: int = 0o600,
        auth_token: Optional[str] = None,
        max_frame_bytes: int = MAX_FRAME_BYTES,
        backlog: int = 64,
    ) -> None:
        self.address = address
        self._eval_handler = eval_handler
        self._info_provider = info_provider
        self._permissions = permissions
        self._auth_token = str(auth_token) if auth_token else None
        self._max_frame_bytes = max_frame_bytes
        self._backlog = backlog
        self._eval_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._clients_lock = threading.Lock()
        self._clients: set[socket.socket] = set()
        self._threads: list[threading.Thread] = []
        self._server_sock: Optional[socket.socket] = None
        self._accept_thread: Optional[threading.Thread] = None
        self.bound_address: Any = None

    def start(self) -> Any:
        if self._server_sock is not None:
            return self.bound_address

        if isinstance(self.address, tuple):
            host, port = self.address
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((host, int(port)))
            srv.listen(self._backlog)
            self.bound_address = srv.getsockname()
        else:
            if not hasattr(socket, "AF_UNIX"):
                raise OSError("AF_UNIX sockets are not supported on this platform")
            sock_path = Path(self.address)
            _ensure_private_dir(sock_path.parent)
            with suppress(OSError):
                sock_path.unlink()
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old_umask = os.umask(0o177)
            try:
                srv.bind(str(sock_path))
                os.chmod(sock_path, self._permissions)
                srv.listen(self._backlog)
            except Exception:
                srv.close()
                raise
            finally:
                os.umask(old_umask)
            self.bound_address = str(sock_path)

        srv.settimeout(0.25)
        self._server_sock = srv
        self._stop_event.clear()
        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="virtuoso-uds-accept",
            daemon=True,
        )
        self._accept_thread.start()
        return self.bound_address

    @staticmethod
    def _verify_peer_credentials(conn: socket.socket) -> bool:
        """Verify peer UID matches owner (or root) when Linux ``SO_PEERCRED`` is available."""
        so_peercred = getattr(socket, "SO_PEERCRED", None)
        if so_peercred is None or not hasattr(os, "getuid"):
            return True
        if conn.family != getattr(socket, "AF_UNIX", -1):
            return True
        try:
            raw = conn.getsockopt(socket.SOL_SOCKET, so_peercred, struct.calcsize("3i"))
            _peer_pid, peer_uid, _peer_gid = struct.unpack("3i", raw)
            return peer_uid in (0, os.getuid())
        except OSError:
            return False

    def _accept_loop(self) -> None:
        assert self._server_sock is not None
        while not self._stop_event.is_set():
            try:
                conn, _ = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self._verify_peer_credentials(conn):
                with suppress(OSError):
                    conn.close()
                continue
            with self._clients_lock:
                self._clients.add(conn)
            thread = threading.Thread(
                target=self._serve_client,
                args=(conn,),
                name="virtuoso-uds-client",
                daemon=True,
            )
            self._threads.append(thread)
            thread.start()

    def _serve_client(self, conn: socket.socket) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    req = read_frame(conn, max_frame_bytes=self._max_frame_bytes)
                except EOFError:
                    break
                except BridgeTimeoutError:
                    continue
                except ProtocolFrameError as exc:
                    with suppress(OSError):
                        write_frame(
                            conn,
                            {
                                "id": "",
                                "ok": False,
                                "result": None,
                                "error": {"code": "protocol_error", "message": str(exc)},
                                "elapsed_ms": 0,
                            },
                            max_frame_bytes=self._max_frame_bytes,
                        )
                    break

                resp = self._dispatch_request(req)
                write_frame(conn, resp, max_frame_bytes=self._max_frame_bytes)
        except OSError:
            pass
        finally:
            with self._clients_lock:
                self._clients.discard(conn)
            with suppress(OSError):
                conn.close()

    def _dispatch_request(self, req: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        req_id = str(req.get("id") or "")
        op = str(req.get("op") or "eval").strip().lower()

        if self._auth_token is not None:
            supplied = str(req.get("token") or "")
            if not secrets.compare_digest(supplied, self._auth_token):
                return {
                    "id": req_id,
                    "ok": False,
                    "result": None,
                    "error": {"code": "unauthorized", "message": "Invalid session token"},
                    "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
                }

        if op in ("daemon.ping", "ping"):
            info = self._info_provider() if self._info_provider else {}
            return {
                "id": req_id,
                "ok": True,
                "result": json.dumps({"pong": True, **info}, ensure_ascii=False),
                "data": {"pong": True, **info},
                "error": None,
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }

        if op == "active_window":
            skill = (
                "let((w editCv winCv cv topCvStr instHier) "
                "w = car(errset(hiGetCurrentWindow() nil)) "
                "editCv = when(w car(errset(geGetEditCellView(w) nil))) "
                "winCv = when(w or(car(errset(geGetWindowCellView(w) nil)) w~>cellView)) "
                "cv = or(editCv winCv) "
                "when(winCv && editCv && winCv != editCv "
                'topCvStr = sprintf(nil "%s:%s:%s" winCv~>libName winCv~>cellName winCv~>viewName) '
                "instHier = when(isCallable('geGetInstHier) car(errset(geGetInstHier(w) nil)))) "
                'list(nil \'window (if w (sprintf nil "%L" w) nil) '
                "'app (if w car(errset(hiGetAppType(w) nil)) nil) "
                "'viewType (if cv cv~>cellViewType nil) "
                "'lib (if cv cv~>libName nil) "
                "'cell (if cv cv~>cellName nil) "
                "'view (if cv cv~>viewName nil) "
                "'modified (if cv car(errset(dbIsCellViewModified(cv) nil)) nil) "
                "'topCellView topCvStr "
                "'instHier instHier))"
            )
            non_blocking = bool(req.get("non_blocking", False))
            timeout_sec = 2.0
        elif op in ("eval", "exec_skill"):
            skill = req.get("skill")
            if not isinstance(skill, str) or not skill.strip():
                return {
                    "id": req_id,
                    "ok": False,
                    "result": None,
                    "error": {"code": "invalid_request", "message": "skill expression is required"},
                    "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
                }
            non_blocking = bool(req.get("non_blocking", False))
            timeout_raw = req.get("timeout_seconds", 30.0)
            try:
                timeout_sec = max(0.01, float(timeout_raw))
            except (TypeError, ValueError):
                timeout_sec = 30.0
        else:
            return {
                "id": req_id,
                "ok": False,
                "result": None,
                "error": {"code": "unsupported_op", "message": f"Unsupported socket op: {op!r}"},
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }

        acquired = self._eval_lock.acquire(blocking=not non_blocking)
        if not acquired:
            return {
                "id": req_id,
                "ok": False,
                "result": None,
                "error": {
                    "code": "session_busy",
                    "message": "Virtuoso CIW is busy executing another SKILL request",
                    "recoverable": True,
                },
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }
        try:
            raw_out = self._eval_handler(skill, timeout_sec, req)
            return {
                "id": req_id,
                "ok": True,
                "result": raw_out,
                "error": None,
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }
        except BridgeTimeoutError as exc:
            return {
                "id": req_id,
                "ok": False,
                "result": None,
                "error": {
                    "code": "timed_out",
                    "message": str(exc),
                    "recoverable": True,
                },
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }
        except SkillEvaluationError as exc:
            return {
                "id": req_id,
                "ok": False,
                "result": None,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }
        except Exception as exc:
            return {
                "id": req_id,
                "ok": False,
                "result": None,
                "error": {
                    "code": type(exc).__name__,
                    "message": str(exc),
                },
                "elapsed_ms": int(round((time.monotonic() - started) * 1000)),
            }
        finally:
            self._eval_lock.release()

    def close(self) -> None:
        self._stop_event.set()
        srv = self._server_sock
        self._server_sock = None
        if srv is not None:
            with suppress(OSError):
                srv.close()
        with self._clients_lock:
            clients = list(self._clients)
            self._clients.clear()
        for conn in clients:
            with suppress(OSError):
                conn.close()
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=1.0)
        if not isinstance(self.address, tuple):
            with suppress(OSError):
                Path(self.address).unlink()

    def __enter__(self) -> SkillSocketServer:
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


class SkillSocketClient:
    """Length-prefixed JSON-Lines client for Unix Domain Sockets or loopback test sockets."""

    def __init__(
        self,
        address: AddressType,
        *,
        token: Optional[str] = None,
        max_frame_bytes: int = MAX_FRAME_BYTES,
    ) -> None:
        self.address = address
        self._token = str(token) if token else None
        self._max_frame_bytes = max_frame_bytes

    def _connect(self, timeout_seconds: float) -> socket.socket:
        if isinstance(self.address, tuple):
            host, port = self.address
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout_seconds)
            sock.connect((host, int(port)))
            return sock
        if not hasattr(socket, "AF_UNIX"):
            raise OSError("AF_UNIX sockets are not supported on this platform")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout_seconds)
        sock.connect(str(self.address))
        return sock

    def request(
        self,
        op: str,
        payload: Optional[Mapping[str, Any]] = None,
        *,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        req_id = f"sk_{uuid.uuid4().hex[:12]}"
        frame_payload: dict[str, Any] = {
            "id": req_id,
            "op": op,
            "timeout_seconds": float(timeout_seconds),
        }
        if self._token:
            frame_payload["token"] = self._token
        if payload:
            frame_payload.update(payload)
        sock = self._connect(max(0.05, float(timeout_seconds)))
        try:
            write_frame(sock, frame_payload, max_frame_bytes=self._max_frame_bytes)
            resp = read_frame(sock, max_frame_bytes=self._max_frame_bytes)
        finally:
            with suppress(OSError):
                sock.close()
        resp_id = str(resp.get("id") or "")
        if resp_id != req_id:
            raise ProtocolFrameError(f"response id mismatch: expected {req_id!r}, got {resp_id!r}")
        if not resp.get("ok"):
            err = resp.get("error") if isinstance(resp.get("error"), Mapping) else {}
            code = str(err.get("code") or "execution_failed")
            msg = str(err.get("message") or "SKILL evaluation failed")
            if code == "timed_out":
                raise BridgeTimeoutError(msg)
            raise SkillEvaluationError(code, msg, details=err.get("details"))
        return resp

    def ping(self, *, timeout_seconds: float = 2.0) -> dict[str, Any]:
        return self.request("daemon.ping", timeout_seconds=timeout_seconds)

    def active_window(
        self,
        *,
        timeout_seconds: float = 2.0,
        non_blocking: bool = False,
    ) -> dict[str, Any]:
        return self.request(
            "active_window",
            {"non_blocking": non_blocking},
            timeout_seconds=timeout_seconds,
        )

    def eval_skill(
        self,
        code: str,
        *,
        timeout_seconds: float = 30.0,
        non_blocking: bool = False,
    ) -> dict[str, Any]:
        return self.request(
            "eval",
            {
                "skill": code,
                "timeout_seconds": float(timeout_seconds),
                "non_blocking": bool(non_blocking),
            },
            timeout_seconds=timeout_seconds,
        )

    def execute_skill(
        self,
        code: str,
        *,
        timeout_seconds: float = 30.0,
        non_blocking: bool = False,
    ) -> dict[str, Any]:
        return self.eval_skill(
            code,
            timeout_seconds=timeout_seconds,
            non_blocking=non_blocking,
        )
