"""Tests for Exec Lane session routing and the honest rollback state machine."""

from __future__ import annotations

import os
from pathlib import Path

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

    def eval(self, skill: str, _timeout: float, _req: dict) -> str:
        self.calls.append(skill)
        if "dbIsCellViewModified" in skill:
            mod_tok = "t" if self.modified else "nil"
            form_tok = "t" if self.modal_open else "nil"
            return f'("{self.lib}" "{self.cell}" "{self.view}" {mod_tok} {form_tok})'
        if "dbReopen" in skill or "dbRefreshCellView" in skill:
            self.modified = False
            return "t"
        if "dbCopyCellView" in skill:
            self.branches.add("amp_branch")
            return f'("{self.lib}" "amp_branch" "{self.view}")'
        if "ddDeleteObj" in skill:
            self.branches.discard("amp_branch")
            return "t"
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


def test_clean_pre_state_uses_revert_unsaved_and_prevents_double_rollback(tmp_path: Path) -> None:
    state = _FakeVirtuosoState(pre_modified=False)
    srv, runtime, _, _, _ = _setup_env(tmp_path, state)
    try:
        patch_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)", "validate_code": "(validate_ok)"},
                idempotency_key="idem_clean_1",
            )
        )
        assert patch_resp.ok is True
        assert patch_resp.data["rollback_mode"] == "revert_unsaved"
        assert patch_resp.data["pre_modified"] is False
        assert patch_resp.data["post_modified"] is True
        patch_id = patch_resp.data["patch_id"]

        rb_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback",
                target={"eda": "virtuoso"},
                payload={"patch_id": patch_id},
                idempotency_key="idem_clean_rb_1",
            )
        )
        assert rb_resp.ok is True
        assert rb_resp.data["rolled_back"] is True
        assert rb_resp.data["rollback_mode"] == "revert_unsaved"
        assert rb_resp.data["state"] == "rolled_back"
        assert state.modified is False
        assert any(
            'ddGetObj("demoLib")' in call and "dbFindOpenCellView(libObj" in call
            for call in state.calls
        )

        # Second rollback attempt honestly reports already rolled back
        rb_again = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback",
                target={"eda": "virtuoso"},
                payload={"patch_id": patch_id},
                idempotency_key="idem_clean_rb_2",
            )
        )
        assert rb_again.ok is True
        assert rb_again.data["rolled_back"] is False
        assert rb_again.data["already_rolled_back"] is True
    finally:
        srv.close()


def test_dirty_pre_state_honestly_reports_manual_undo_and_refuses_destructive_refresh(
    tmp_path: Path,
) -> None:
    state = _FakeVirtuosoState(pre_modified=True)
    srv, runtime, _, _, _ = _setup_env(tmp_path, state)
    try:
        patch_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)"},
                idempotency_key="idem_dirty_1",
            )
        )
        assert patch_resp.ok is True
        assert patch_resp.data["rollback_mode"] == "manual_undo"
        assert "rollback_warning" in patch_resp.data

        rb_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback",
                target={"eda": "virtuoso"},
                payload={"patch_id": patch_resp.data["patch_id"]},
                idempotency_key="idem_dirty_rb_1",
            )
        )
        assert rb_resp.ok is True
        assert rb_resp.data["rolled_back"] is False
        assert rb_resp.data["rollback_mode"] == "manual_undo"
        assert rb_resp.data["state"] == "requires_manual_undo"
        assert not any("dbRefreshCellView" in c for c in state.calls)
    finally:
        srv.close()


def test_saved_after_patch_is_detected_honestly_before_rollback(tmp_path: Path) -> None:
    state = _FakeVirtuosoState(pre_modified=False)
    srv, runtime, _, _, _ = _setup_env(tmp_path, state)
    try:
        patch_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)"},
                idempotency_key="idem_saved_1",
            )
        )
        assert patch_resp.data["rollback_mode"] == "revert_unsaved"
        # Simulate user saving externally in Virtuoso
        state.modified = False

        rb_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback",
                target={"eda": "virtuoso"},
                payload={"patch_id": patch_resp.data["patch_id"]},
                idempotency_key="idem_saved_rb_1",
            )
        )
        assert rb_resp.ok is True
        assert rb_resp.data["rolled_back"] is False
        assert rb_resp.data["rollback_mode"] == "already_saved"
        assert rb_resp.data["state"] == "saved_by_user"
    finally:
        srv.close()


def test_branch_patch_and_delete_branch_rollback_plus_validation_revert(tmp_path: Path) -> None:
    state = _FakeVirtuosoState(pre_modified=False)
    srv, runtime, _, _, _ = _setup_env(tmp_path, state)
    try:
        branch_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)", "branch_name": "amp_branch"},
                idempotency_key="idem_branch_1",
            )
        )
        assert branch_resp.ok is True
        assert branch_resp.data["rollback_mode"] == "delete_branch"
        assert "amp_branch" in state.branches

        rb_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.rollback",
                target={"eda": "virtuoso"},
                payload={"patch_id": branch_resp.data["patch_id"]},
                idempotency_key="idem_branch_rb_1",
            )
        )
        assert rb_resp.ok is True
        assert rb_resp.data["rolled_back"] is True
        assert rb_resp.data["rollback_mode"] == "delete_branch"
        assert "amp_branch" not in state.branches

        # Failed validate_code triggers automatic revert on clean cellview
        state.modified = False
        fail_resp = runtime.execute(
            RequestEnvelope(
                operation="eda.live_patch",
                target={"eda": "virtuoso", "design_or_cellview": "demoLib:amp:schematic"},
                payload={"code": "(mutate_ok)", "validate_code": "(validate_fail)"},
                idempotency_key="idem_val_fail_1",
            )
        )
        assert fail_resp.ok is False
        assert fail_resp.error["code"] == "validation_failed"
        assert state.modified is False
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
