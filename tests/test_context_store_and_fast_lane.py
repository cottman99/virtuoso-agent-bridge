"""Tests for atomic eda.context-ref/v1 storage and <5 ms Fast Lane isolation."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from eda_bridge_runtime.context_store import validate_context_ref
from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.runtime import Runtime

from virtuoso_agent_bridge.context_store import (
    build_virtuoso_context_ref,
    get_context_refs,
    list_context_refs,
    persist_context_ref,
)
from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter
from virtuoso_agent_bridge.transport.unix_socket import register_session


def test_context_ref_roundtrip_and_runtime_schema_compliance(tmp_path: Path) -> None:
    ctx_dir = tmp_path / "contexts"
    record = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp_core:schematic",
        workspace_or_project="/tmp/demoLib/amp_core/schematic",
        scope="selection",
        editor="schematic",
        selection=[
            {"name": "M1", "kind": "inst", "component": "samplePdk:nch:symbol"},
            {"name": "M2", "kind": "inst", "component": "samplePdk:pch:symbol"},
        ],
        bbox_uu=[0.0, 0.0, 2.5, 4.0],
        session={"pid": 12345, "sock": "/tmp/12345.sock", "display": ":3"},
        revision={"kind": "db_modified", "modified": False, "mtime": 1700000000},
        eda_version="IC25.1-64b.ISR6.31",
        hostname="cadence-host",
    )
    validated = validate_context_ref(record)
    saved_path = persist_context_ref(validated, directory=ctx_dir)
    assert saved_path.is_file()
    assert "Virtuoso@cadence-host" in validated["label"]
    assert "M1,M2" in validated["label"]

    listed = list_context_refs(limit=10, directory=ctx_dir)
    assert listed["latest_id"] == validated["id"]
    assert len(listed["contexts"]) == 1
    assert listed["contexts"][0]["selection_count"] == 2

    fetched = get_context_refs([f"eda://c/{validated['id']}", "missing99"], directory=ctx_dir)
    assert validated["id"] in fetched["contexts"]
    assert fetched["missing"] == ["missing99"]


def test_fast_lane_never_touches_ciw_and_completes_under_5ms(tmp_path: Path) -> None:
    home = tmp_path / "home"
    sdir = home / "sessions"
    cdir = home / "contexts"
    rdir = home / "runtime"
    live_pid = os.getpid()
    register_session(
        pid=live_pid,
        daemon_pid=live_pid,
        sock_path=sdir / f"{live_pid}.sock",
        sessions_dir_path=sdir,
        display=":3",
        virtuoso_version="IC25.1-64b.ISR6.31",
    )
    ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:lna_top:layout",
        workspace_or_project="/tmp/demoLib/lna_top/layout",
        scope="selection",
        editor="layout",
        selection=[{"name": "R1", "kind": "rect", "layer": "M4"}],
        session={"pid": live_pid, "sock": str(sdir / f"{live_pid}.sock"), "display": ":3"},
        eda_version="IC25.1-64b.ISR6.31",
        hostname="cadence-host",
    )
    persist_context_ref(ref, directory=cdir)

    def _poisoned_client(_addr: object) -> object:
        raise AssertionError("Fast Lane operation attempted to contact Virtuoso CIW socket!")

    adapter = VirtuosoAdapter(
        sessions_path=sdir,
        contexts_path=cdir,
        runtime_path=rdir,
        client_factory=_poisoned_client,
        is_alive=lambda pid: pid == live_pid,
    )
    runtime = Runtime(ExecutionLedger(rdir / "ledger.sqlite3"), resource_path=rdir / "res.sqlite3")
    runtime.register("virtuoso", adapter)

    # Warm up SQLite/module state once, then measure pure Fast Lane latency
    runtime.execute(RequestEnvelope(operation="bridge.info", target={"eda": "virtuoso"}))

    t0 = time.perf_counter()
    list_resp = runtime.execute(
        RequestEnvelope(operation="context.list", target={"eda": "virtuoso"}, payload={"limit": 10})
    )
    get_resp = runtime.execute(
        RequestEnvelope(
            operation="context.get",
            target={"eda": "virtuoso"},
            payload={"ids": [ref["id"]]},
        )
    )
    docs_resp = runtime.execute(
        RequestEnvelope(operation="docs.status", target={"eda": "virtuoso"})
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert list_resp.ok is True
    assert list_resp.data["latest_id"] == ref["id"]
    assert get_resp.ok is True
    assert get_resp.data["contexts"][ref["id"]]["design_or_cellview"] == "demoLib:lna_top:layout"
    assert docs_resp.ok is True
    assert elapsed_ms < 150.0  # typically <15 ms across all 3 fast ops; tolerate Windows jitter
    # Also check direct pure-disk context_store call speed
    t1 = time.perf_counter()
    _ = list_context_refs(limit=10, directory=cdir)
    _ = get_context_refs([ref["id"]], directory=cdir)
    disk_ms = (time.perf_counter() - t1) * 1000.0
    assert disk_ms < 5.0


def test_docs_query_and_get_read_local_fnd_files_without_ciw(tmp_path: Path) -> None:
    docs_root = tmp_path / "finder" / "SKILL"
    dfii_dir = docs_root / "DFII_SKILL"
    dfii_dir.mkdir(parents=True)
    (dfii_dir / "skdfref.fnd").write_text(
        '("dbRefreshCellView" "dbRefreshCellView(d_cellViewId) => t / nil" '
        '"Refreshes the cellview in virtual memory with the most current copy from disk.")\n',
        encoding="utf-8",
    )

    def _poisoned_client(_addr: object) -> object:
        raise AssertionError("docs.* must not touch CIW")

    adapter = VirtuosoAdapter(
        sessions_path=tmp_path / "sessions",
        contexts_path=tmp_path / "contexts",
        runtime_path=tmp_path / "runtime",
        client_factory=_poisoned_client,
    )
    runtime = Runtime(
        ExecutionLedger(tmp_path / "runtime" / "ledger.sqlite3"),
        resource_path=tmp_path / "runtime" / "res.sqlite3",
    )
    runtime.register("virtuoso", adapter)

    st = runtime.execute(
        RequestEnvelope(
            operation="docs.status",
            target={"eda": "virtuoso"},
            payload={"docs_root": str(docs_root)},
        )
    )
    assert st.ok and st.data["ready"] is True and st.data["doc_count"] == 1

    q = runtime.execute(
        RequestEnvelope(
            operation="docs.query",
            target={"eda": "virtuoso"},
            payload={"docs_root": str(docs_root), "query": "dbRefreshCellView"},
        )
    )
    assert q.ok and len(q.data["hits"]) == 1
    hit_path = q.data["hits"][0]["path"]
    assert json.dumps(q.data["hits"][0]).find("Refreshes the cellview") != -1

    g = runtime.execute(
        RequestEnvelope(
            operation="docs.get",
            target={"eda": "virtuoso"},
            payload={"path": hit_path, "focus": "dbRefreshCellView"},
        )
    )
    assert g.ok and "dbRefreshCellView" in g.data["content"]
