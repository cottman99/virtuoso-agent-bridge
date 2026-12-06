"""Tests for Unix Domain Socket framing, concurrency, timeouts, and session GC."""

from __future__ import annotations

import json
import os
import socket
import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from virtuoso_agent_bridge.transport.unix_socket import (
    BridgeTimeoutError,
    ProtocolFrameError,
    SkillEvaluationError,
    SkillSocketClient,
    SkillSocketServer,
    encode_frame,
    list_sessions,
    read_frame,
    reap_dead_sessions,
    register_session,
    select_session,
)


def _loopback_endpoint() -> tuple[str, int]:
    return ("127.0.0.1", 0)


def test_fragmented_reads_across_socketpair() -> None:
    srv_sock, cli_sock = socket.socketpair()
    try:
        payload = {"id": "sk_frag1", "ok": True, "result": '("(a)" "(b)" "line1\\nline2")'}
        frame = encode_frame(payload)

        def _send_in_tiny_chunks() -> None:
            for offset in range(0, len(frame), 3):
                srv_sock.sendall(frame[offset : offset + 3])
                time.sleep(0.001)

        sender = threading.Thread(target=_send_in_tiny_chunks, daemon=True)
        sender.start()
        decoded = read_frame(cli_sock)
        sender.join(timeout=2.0)
        assert decoded == payload
    finally:
        srv_sock.close()
        cli_sock.close()


def test_large_multimegabyte_payload_and_oversize_guard() -> None:
    huge_text = "X" * (5 * 1024 * 1024)

    def _eval(skill: str, _timeout: float, _req: dict) -> str:
        if skill == "huge":
            return json.dumps({"blob": huge_text})
        return '"ok"'

    with SkillSocketServer(_loopback_endpoint(), _eval) as srv:
        client = SkillSocketClient(srv.bound_address)
        resp = client.eval_skill("huge", timeout_seconds=15.0)
        assert resp["ok"] is True
        parsed = json.loads(resp["result"])
        assert len(parsed["blob"]) == 5 * 1024 * 1024

        capped_client = SkillSocketClient(srv.bound_address, max_frame_bytes=1024)
        with pytest.raises(ProtocolFrameError):
            capped_client.eval_skill("huge", timeout_seconds=5.0)


def test_concurrent_clients_do_not_drop_or_interleave_frames() -> None:
    def _eval(skill: str, _timeout: float, _req: dict) -> str:
        return f'"{skill}"'

    with SkillSocketServer(
        _loopback_endpoint(),
        _eval,
        info_provider=lambda: {"pid": 4242},
    ) as srv:
        client = SkillSocketClient(srv.bound_address)

        def _worker(idx: int) -> tuple[str, str]:
            eval_resp = client.eval_skill(f"expr_{idx}", timeout_seconds=10.0)
            ping_resp = client.ping(timeout_seconds=5.0)
            return eval_resp["result"], ping_resp["data"]["pid"]

        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(_worker, range(48)))

        for idx, (res, pid) in enumerate(results):
            assert res == f'"expr_{idx}"'
            assert pid == 4242


def test_timeout_error_string_in_payload_is_not_misclassified_as_timeout() -> None:
    def _eval(skill: str, _timeout: float, _req: dict) -> str:
        if skill == "slow":
            time.sleep(0.35)
            return '"finished"'
        if skill == "fail":
            raise SkillEvaluationError("skill_error", "unbound variable foo")
        return '"TimeoutError: literal net or cell name TimeoutError"'

    with SkillSocketServer(_loopback_endpoint(), _eval) as srv:
        client = SkillSocketClient(srv.bound_address)

        # Literal "TimeoutError" in SKILL output MUST succeed!
        ok_resp = client.eval_skill("literal_timeout_string", timeout_seconds=2.0)
        assert ok_resp["ok"] is True
        assert "TimeoutError" in ok_resp["result"]

        # Real socket timeout MUST raise BridgeTimeoutError
        with pytest.raises(BridgeTimeoutError):
            client.eval_skill("slow", timeout_seconds=0.08)

        # Wait briefly for serialized mock handler to finish, then confirm channel stays in sync
        time.sleep(0.35)
        after = client.eval_skill("after", timeout_seconds=2.0)
        assert after["ok"] is True

        # Structured SKILL error propagates cleanly
        with pytest.raises(SkillEvaluationError) as exc_info:
            client.eval_skill("fail", timeout_seconds=2.0)
        assert exc_info.value.code == "skill_error"
        assert "unbound variable" in exc_info.value.message


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="AF_UNIX requires POSIX")
def test_posix_unix_domain_socket_0600_roundtrip(tmp_path: Path) -> None:
    sock_path = tmp_path / "sessions" / "99999.sock"

    def _eval(skill: str, _timeout: float, _req: dict) -> str:
        return f'"echo:{skill}"'

    with SkillSocketServer(sock_path, _eval, permissions=0o600) as srv:
        assert Path(srv.bound_address).exists()
        assert stat.S_IMODE(sock_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(sock_path.parent.stat().st_mode) == 0o700
        client = SkillSocketClient(sock_path)
        resp = client.eval_skill("1+2", timeout_seconds=5.0)
        assert resp["result"] == '"echo:1+2"'
    assert not sock_path.exists()


def test_session_registry_and_dead_session_auto_reclamation(tmp_path: Path) -> None:
    sdir = tmp_path / "sessions"
    sdir.mkdir(parents=True, exist_ok=True)

    live_pid = os.getpid()
    dead_pid = 999991
    orphan_pid = 999992

    live_sock = sdir / f"{live_pid}.sock"
    dead_sock = sdir / f"{dead_pid}.sock"
    orphan_sock = sdir / f"{orphan_pid}.sock"
    live_sock.write_text("placeholder", encoding="utf-8")
    dead_sock.write_text("stale", encoding="utf-8")
    orphan_sock.write_text("orphan", encoding="utf-8")

    register_session(
        pid=live_pid,
        daemon_pid=live_pid,
        sock_path=live_sock,
        sessions_dir_path=sdir,
        display=":3",
        virtuoso_version="IC25.1-64b.ISR6.31",
        cwd="/tmp/live_proj",
    )
    register_session(
        pid=dead_pid,
        daemon_pid=dead_pid,
        sock_path=dead_sock,
        sessions_dir_path=sdir,
        display=":4",
        virtuoso_version="IC25.1-64b.ISR6.31",
        cwd="/tmp/dead_proj",
    )

    corrupt_path = sdir / "888888.json"
    corrupt_path.write_text("{corrupt", encoding="utf-8")
    old_mtime = time.time() - 30.0
    os.utime(corrupt_path, (old_mtime, old_mtime))

    alive_set = {live_pid}
    reaped = reap_dead_sessions(sdir, is_alive=lambda pid: pid in alive_set)
    assert dead_pid in reaped
    assert orphan_pid in reaped
    assert live_pid not in reaped

    assert (sdir / f"{live_pid}.json").is_file()
    assert live_sock.is_file()
    assert not (sdir / f"{dead_pid}.json").exists()
    assert not dead_sock.exists()
    assert not orphan_sock.exists()
    assert not corrupt_path.exists()

    active = list_sessions(sdir, reap=False, is_alive=lambda pid: pid in alive_set)
    assert [item["pid"] for item in active] == [live_pid]
    selected = select_session(sdir, pid=live_pid, is_alive=lambda pid: pid in alive_set)
    assert selected is not None and selected["pid"] == live_pid
    assert select_session(sdir, pid=dead_pid, is_alive=lambda pid: pid in alive_set) is None


def test_auth_token_enforcement_rejects_missing_or_wrong_token() -> None:
    with SkillSocketServer(
        _loopback_endpoint(),
        lambda s, _t, _r: f'"{s}"',
        auth_token="secret-session-token",
    ) as srv:
        good_client = SkillSocketClient(srv.bound_address, token="secret-session-token")
        assert good_client.eval_skill("1+1")["result"] == '"1+1"'

        bad_client = SkillSocketClient(srv.bound_address, token="wrong-token")
        with pytest.raises(SkillEvaluationError) as exc_info:
            bad_client.eval_skill("1+1")
        assert exc_info.value.code == "unauthorized"

        anon_client = SkillSocketClient(srv.bound_address)
        with pytest.raises(SkillEvaluationError) as exc_info2:
            anon_client.ping()
        assert exc_info2.value.code == "unauthorized"
