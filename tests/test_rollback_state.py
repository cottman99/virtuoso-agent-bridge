"""Tests for Exec Lane routing, explicit saving, and preserved failure scenes."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.runtime import Runtime

from virtuoso_agent_bridge.context_store import build_virtuoso_context_ref, persist_context_ref
from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter
from virtuoso_agent_bridge.transport.unix_socket import SkillSocketServer, register_session


class _FakeVirtuosoState:
    def __init__(self, *, pre_modified: bool = False, modal_open: bool = False) -> None:
        self.lib = "demoLib"
        self.cell = "amp"
        self.view = "schematic"
        self.modified = pre_modified
        self.modal_open = modal_open
        self.branches: set[str] = set()
        self.calls: list[str] = []
        self.save_fails = False
        self.bind_fails = False

    def eval(self, skill: str, _timeout: float, _req: dict) -> str:
        self.calls.append(skill)
        if "dbIsCellViewModified" in skill and "dbCopyCellView" not in skill:
            mod_tok = "t" if self.modified else "nil"
            form_tok = "t" if self.modal_open else "nil"
            return f'("{self.lib}" "{self.cell}" "{self.view}" {mod_tok} {form_tok})'
        if "dbCopyCellView" in skill:
            if "amp_branch" in self.branches:
                return '"branch_exists"'
            self.branches.add("amp_branch")
            return '"created"'
        if "deOpenCellView" in skill:
            if not self.bind_fails:
                self.cell = "amp_branch"
            return "t"
        if "dbSave(cv)" in skill:
            if self.save_fails:
                return "nil"
            self.modified = False
            return "t"
        if "cv = geGetEditCellView()" in skill:
            return f'("{self.lib}" "{self.cell}" "{self.view}")'
        if "mutate_error" in skill:
            self.modified = True
            raise RuntimeError("User code failed")
        if "mutate_ok" in skill:
            self.modified = True
            return '"patched"'
        if "validate_fail" in skill:
            return "nil"
        if "validate_ok" in skill:
            return "t"
        return '"inspected"'


def _setup_env(tmp_path: Path, state: _FakeVirtuosoState):
    sdir = tmp_path / "sessions"
    cdir = tmp_path / "contexts"
    rdir = tmp_path / "runtime"
    srv = SkillSocketServer(("127.0.0.1", 0), state.eval)
    addr = srv.start()
    pid = os.getpid()
    reg = register_session(
        pid=pid,
        daemon_pid=pid,
        sock_path=sdir / f"{pid}.sock",
        sessions_dir_path=sdir,
        display=":3",
        virtuoso_version="IC25.1-64b.ISR6.31",
    )
    # Inject loopback endpoint into session dict for cross-platform adapter test
    data = reg.read_text(encoding="utf-8")
    import json

    rec = json.loads(data)
    rec["address"] = list(addr)
    reg.write_text(json.dumps(rec), encoding="utf-8")

    adapter = VirtuosoAdapter(
        sessions_path=sdir,
        contexts_path=cdir,
        runtime_path=rdir,
        is_alive=lambda p: p == pid,
    )
    runtime = Runtime(ExecutionLedger(rdir / "ledger.sqlite3"), resource_path=rdir / "res.sqlite3")
    runtime.register("virtuoso", adapter)
    return srv, runtime, pid, sdir, cdir


def execute_patch(runtime, **payload):
    return runtime.execute(
        RequestEnvelope(
            operation="eda.live_patch",
            idempotency_key="patch",
            target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
            payload={"code": "(mutate_ok)", **payload},
        )
    )


@pytest.mark.parametrize(
    "policy,save_fails,expected",
    [
        ("user_approval", False, "not_saved"),
        ("agent_decided", False, "not_saved"),
        ("auto_save", False, "saved"),
        ("auto_save", True, "failed"),
    ],
)
def test_save_policies(tmp_path, policy, save_fails, expected):
    state = _FakeVirtuosoState()
    state.save_fails = save_fails
    srv, runtime, *_ = _setup_env(tmp_path, state)
    try:
        resp = execute_patch(runtime, save_policy=policy, validate_code="(validate_ok)")
        assert resp.ok, resp.error
        assert resp.data["save_result"] == expected
        assert resp.data["save_policy"] == policy
        assert resp.data["target_dirty"] is (expected != "saved")
        assert resp.data["source_disk_state"] == "unknown"
        assert state.calls.count("(mutate_ok)") == 1
        assert sum("dbSave(cv)" in c for c in state.calls) == (policy == "auto_save")
    finally:
        srv.close()


@pytest.mark.parametrize(
    "branch,code,validate",
    [
        (None, "(mutate_ok)", "(validate_fail)"),
        ("amp_branch", "(mutate_ok)", "(validate_fail)"),
        (None, "(mutate_error)", None),
    ],
)
def test_failures_preserve_scene(tmp_path, branch, code, validate):
    state = _FakeVirtuosoState()
    srv, runtime, *_ = _setup_env(tmp_path, state)
    try:
        resp = execute_patch(
            runtime, branch_name=branch, code=code, validate_code=validate, save_policy="auto_save"
        )
        assert not resp.ok
        assert resp.error["details"]["evidence"]["partial_mutation_possible"] is True
        assert (
            resp.error["details"]["evidence"]["cellview"] == f"demoLib:{branch or 'amp'}:schematic"
        )
        assert state.modified
        assert not any(
            "ddDeleteObj" in c or "dbRefreshCellView" in c or "dbSave(" in c for c in state.calls
        )
        if branch:
            assert branch in state.branches
            assert state.cell == branch
    finally:
        srv.close()


@pytest.mark.parametrize(
    "condition,error",
    [
        ("exists", "branch_exists"),
        ("dirty", "dirty_source_branch"),
        ("binding", "target_binding_failed"),
    ],
)
def test_branch_admission_and_binding(tmp_path, condition, error):
    state = _FakeVirtuosoState(pre_modified=condition == "dirty")
    if condition == "exists":
        state.branches.add("amp_branch")
    state.bind_fails = condition == "binding"
    srv, runtime, *_ = _setup_env(tmp_path, state)
    try:
        resp = execute_patch(runtime, branch_name="amp_branch")
        assert not resp.ok
        assert resp.error["code"] == error
        assert "(mutate_ok)" not in state.calls
        assert not any("dbSave(" in c for c in state.calls)
        if condition == "binding":
            assert resp.error["details"]["evidence"]["branch_created"] is True
            assert "amp_branch" in state.branches
    finally:
        srv.close()


def test_rollback_retired_without_session_access(tmp_path):
    state = _FakeVirtuosoState()
    srv, runtime, *_ = _setup_env(tmp_path, state)
    try:
        resp = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback", idempotency_key="rollback", target={"eda": "virtuoso"}
            )
        )
        assert not resp.ok
        assert resp.error["code"] == "unsupported_operation"
        assert not state.calls
    finally:
        srv.close()


def test_dead_captured_session_does_not_failover_to_other_session(tmp_path: Path) -> None:
    state = _FakeVirtuosoState(pre_modified=False)
    srv, runtime, _, _, cdir = _setup_env(tmp_path, state)
    try:
        stale_ref = build_virtuoso_context_ref(
            design_or_cellview="demoLib:amp:schematic",
            workspace_or_project="/tmp/demoLib/amp/schematic",
            session={"pid": 999999, "sock": "/tmp/999999.sock", "display": ":4"},
        )
        persist_context_ref(stale_ref, directory=cdir)

        resp = runtime.execute(
            RequestEnvelope(
                operation="eda.inspect",
                target={"eda": "virtuoso", "context_id": stale_ref["id"]},
                payload={"code": "geGetSelSet()"},
            )
        )
        assert resp.ok is False
        assert resp.error["code"] == "session_unavailable"
    finally:
        srv.close()


def test_modal_form_guard_fails_fast_with_ciw_blocked(tmp_path: Path) -> None:
    state = _FakeVirtuosoState(pre_modified=False, modal_open=True)
    srv, runtime, _, _, _ = _setup_env(tmp_path, state)
    try:
        resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)"},
                idempotency_key="idem_modal_1",
            )
        )
        assert resp.ok is False
        assert resp.error["code"] == "ciw_blocked"
    finally:
        srv.close()
