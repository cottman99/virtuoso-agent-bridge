"""End-to-end Protocol v2 CLI, DualLaneTransport, and detached copy_solve tests."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.transport import DualLaneTransport, PersistentStdioTransport

from virtuoso_agent_bridge.cli import main as cli_main
from virtuoso_agent_bridge.context_store import build_virtuoso_context_ref, persist_context_ref


def test_cli_doctor_skill_paths_sessions_and_contexts(capsys, tmp_path: Path) -> None:
    ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:pa_stage1:schematic",
        workspace_or_project="/tmp/demoLib/pa_stage1/schematic",
    )
    persist_context_ref(ref)

    assert cli_main(["doctor"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert doc_out["status"] == "ready"
    assert Path(doc_out["il_asset"]).is_file()
    assert Path(doc_out["daemon_asset"]).is_file()

    assert cli_main(["skill-paths"]) == 0
    paths_out = json.loads(capsys.readouterr().out)
    assert Path(paths_out["copy_for_ai_il"]).name == "virtuoso_copy_for_ai.il"

    assert cli_main(["contexts", "list"]) == 0
    ctx_list = json.loads(capsys.readouterr().out)
    assert ctx_list["latest_id"] == ref["id"]

    assert cli_main(["contexts", "get", ref["id"]]) == 0
    ctx_get = json.loads(capsys.readouterr().out)
    assert ref["id"] in ctx_get["contexts"]

    assert cli_main(["sessions", "reap"]) == 0
    reap_out = json.loads(capsys.readouterr().out)
    assert reap_out["status"] == "ready"


def test_runtime_serve_protocol_v2_handshake_fast_lane_and_copy_solve(
    isolated_agent_home: Path,
) -> None:
    ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:vco_core:schematic",
        workspace_or_project="/tmp/demoLib/vco_core/schematic",
    )
    persist_context_ref(ref)

    ledger = isolated_agent_home / "runtime" / "ledger.sqlite3"
    jobs = isolated_agent_home / "runtime" / "jobs.sqlite3"
    cmd = [
        sys.executable,
        "-m",
        "virtuoso_agent_bridge",
        "runtime",
        "serve",
        "--ledger",
        str(ledger),
        "--jobs",
        str(jobs),
    ]
    transport = DualLaneTransport(lambda: PersistentStdioTransport(cmd, timeout_seconds=20.0))
    try:
        info = transport.request(
            RequestEnvelope(operation="bridge.info", target={"eda": "virtuoso"})
        )
        assert info.ok is True
        assert info.data["bridge"] == "virtuoso"
        assert "eda.inspect" in info.data["capabilities"]

        listed = transport.request(
            RequestEnvelope(operation="context.list", target={"eda": "virtuoso"})
        )
        assert listed.ok is True
        assert listed.data["latest_id"] == ref["id"]

        fetched = transport.request(
            RequestEnvelope(
                operation="context.get",
                target={"eda": "virtuoso"},
                payload={"ids": [ref["id"]]},
            )
        )
        assert fetched.ok is True
        ctx_entry = fetched.data["contexts"][ref["id"]]
        assert ctx_entry["design_or_cellview"] == "demoLib:vco_core:schematic"

        # Detached copy_solve job running a benign cross-platform Python probe command
        job_resp = transport.request(
            RequestEnvelope(
                operation="eda.copy_solve",
                target={"eda": "virtuoso"},
                payload={
                    "code": 'printf("ok\\n")',
                    "command": [sys.executable, "-c", "print('solve_ok')"],
                },
                idempotency_key="idem_copy_solve_1",
            )
        )
        assert job_resp.ok is True
        assert job_resp.status in {"accepted", "completed"}
        job_id = job_resp.job_id
        assert job_id

        deadline = time.monotonic() + 15.0
        final_status = None
        while time.monotonic() < deadline:
            st = transport.request(
                RequestEnvelope(
                    operation="job.status",
                    target={"eda": "virtuoso"},
                    payload={"job_id": job_id},
                )
            )
            final_status = st.data["status"]
            if final_status in {"completed", "failed", "cancelled"}:
                assert final_status == "completed"
                inner = st.data["result"]["result"]
                assert inner["process"]["stdout"].strip() == "solve_ok"
                break
            time.sleep(0.1)
        assert final_status == "completed"
    finally:
        transport.close()
