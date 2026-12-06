"""Pure-stdlib UDS session selection, verification, and probing helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from .transport.unix_socket import (
    BridgeTimeoutError,
    SkillEvaluationError,
    SkillSocketClient,
    UnixSocketError,
    list_sessions,
)


class SessionResolutionError(RuntimeError):
    """Structured error raised when session pinning or discovery fails."""

    def __init__(self, code: str, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


def probe_session(
    sock_path: str | Path,
    *,
    token: str | None = None,
    timeout_seconds: float = 2.0,
    client_factory: Callable[[Any], Any] | None = None,
) -> dict[str, Any]:
    """Ping a session Unix socket and return ``{reachable, error, info}``."""
    addr: Any = sock_path
    try:
        if client_factory is not None:
            client = client_factory(addr)
        else:
            client = SkillSocketClient(addr, token=token)
        resp = client.ping(timeout_seconds=timeout_seconds)
        data = resp.get("data") if isinstance(resp.get("data"), Mapping) else {}
        return {"reachable": True, "error": None, "info": dict(data)}
    except (OSError, BridgeTimeoutError, SkillEvaluationError, UnixSocketError) as exc:
        return {"reachable": False, "error": str(exc), "info": {}}


def select_pinned_session(
    sessions_dir_path: Path | None = None,
    *,
    target_pid: int | None = None,
    target_sock: str | Path | None = None,
    target_display: str | None = None,
    target_cwd: str | None = None,
    require_unique: bool = False,
    is_alive: Callable[[int], bool] | None = None,
) -> dict[str, Any]:
    """Resolve one exact Virtuoso session matching pinned ``(pid, sock, display)``.

    Never silently falls back to an unrelated session when an explicit pin does
    not match, and raises ``ambiguous_session`` on mutating operations when
    multiple sessions exist without disambiguation.
    """
    sessions = list_sessions(sessions_dir_path, reap=True, is_alive=is_alive)
    if not sessions:
        raise SessionResolutionError(
            "no_live_session",
            "No live Virtuoso session socket is registered; launch Virtuoso with bridge loaded.",
        )

    candidates = list(sessions)
    if target_pid is not None:
        pid_int = int(target_pid)
        candidates = [s for s in candidates if int(s.get("pid") or 0) == pid_int]
        if not candidates:
            raise SessionResolutionError(
                "session_mismatch",
                f"Pinned Virtuoso PID {pid_int} is not active or registered.",
                details={"target_pid": pid_int, "active_pids": [s.get("pid") for s in sessions]},
            )

    if target_sock is not None:
        want_sock = str(target_sock)
        matched = [s for s in candidates if str(s.get("sock") or "") == want_sock]
        if not matched:
            raise SessionResolutionError(
                "session_mismatch",
                f"Pinned session socket {want_sock!r} does not match any matching live session.",
                details={"target_sock": want_sock, "target_pid": target_pid},
            )
        candidates = matched

    if target_display:
        disp_matches = [s for s in candidates if str(s.get("display") or "") == target_display]
        if disp_matches:
            candidates = disp_matches
        elif target_pid is not None or target_sock is not None:
            raise SessionResolutionError(
                "session_mismatch",
                f"Pinned display {target_display!r} conflicts with matched session display.",
                details={"target_display": target_display, "session": candidates[0]},
            )

    if target_cwd and len(candidates) > 1:
        norm_cwd = str(target_cwd).rstrip("/\\").lower()
        cwd_matches = [
            s
            for s in candidates
            if s.get("cwd") and str(s["cwd"]).rstrip("/\\").lower() == norm_cwd
        ]
        if cwd_matches:
            candidates = cwd_matches

    if require_unique and len(candidates) > 1 and target_pid is None and target_sock is None:
        raise SessionResolutionError(
            "ambiguous_session",
            f"Multiple Virtuoso sessions ({len(candidates)}) active; pin pid, sock, or context_id.",
            details={
                "candidates": [
                    {
                        "pid": s.get("pid"),
                        "sock": s.get("sock"),
                        "display": s.get("display"),
                        "cwd": s.get("cwd"),
                    }
                    for s in candidates
                ]
            },
        )

    return candidates[0]


def create_client_for_session(
    session: Mapping[str, Any],
    *,
    client_factory: Callable[[Any], Any] | None = None,
) -> Any:
    """Create a ``SkillSocketClient`` authenticated with the session token when present."""
    sock_addr = session.get("sock")
    if not sock_addr:
        raise SessionResolutionError(
            "session_unreachable",
            "Selected Virtuoso session descriptor does not specify a socket path.",
            details=dict(session),
        )
    if client_factory is not None:
        with suppress(TypeError):
            return client_factory(sock_addr, token=session.get("token"))
        return client_factory(sock_addr)
    token = session.get("token")
    return SkillSocketClient(str(sock_addr), token=str(token) if token else None)
