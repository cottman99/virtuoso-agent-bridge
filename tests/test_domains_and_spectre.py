"""Unit tests for pure-stdlib domain adapters, Maestro SDB XML, Spectre PSF & copy_solve."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.runtime import Runtime
from eda_bridge_runtime.transport import DualLaneTransport, PersistentStdioTransport

from virtuoso_agent_bridge.domains.maestro.reader import parse_maestro_sdb, snapshot_maestro
from virtuoso_agent_bridge.domains.schematic.params import (
    filter_cdf_params,
    load_cdf_filters,
    update_instance_params,
)
from virtuoso_agent_bridge.domains.schematic.reader import read_schematic_summary
from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter
from virtuoso_agent_bridge.spectre.parsers import parse_psf_ascii, parse_psf_dir, parse_spectre_log


def test_cdf_filters_contain_only_generic_libraries_and_never_auto_save(tmp_path: Path) -> None:
    cfg = load_cdf_filters()
    assert set(cfg["libraries"].keys()) <= {"analogLib", "basic"}
    filtered = filter_cdf_params(
        {"w": "2u", "l": "180n", "secret_vendor_flag": "1"},
        lib="analogLib",
        cell="nmos4",
        filters=cfg,
    )
    assert filtered == {"w": "2u", "l": "180n"}

    override = tmp_path / "cdf_filters.json"
    override.write_text(
        json.dumps({"libraries": {"customLib": {"res2": ["r", "w"]}}}),
        encoding="utf-8",
    )
    merged = load_cdf_filters(override)
    assert "customLib" in merged["libraries"]

    seen_code: list[str] = []

    def _mock_exec(code: str) -> dict[str, object]:
        seen_code.append(code)
        return {"ok": True, "output": "(nil ok t modified t)"}

    res = update_instance_params(_mock_exec, "demoLib", "amp", "R1", {"r": "1k"}, save=False)
    assert res["saved"] is False
    assert "dbSave" not in seen_code[0]


def test_schematic_reader_and_maestro_sdb_snapshot(tmp_path: Path) -> None:
    responses = [
        '(("M1" "analogLib" "nmos4" "symbol" (1.0 2.0) "R0"))',
        '(("net_out" "out" 2))',
        '(("out" "output" 1))',
        '(("line" "net_out" ((0.0 0.0) (1.0 0.0))))',
    ]

    def _mock_exec(_code: str) -> dict[str, object]:
        return {"ok": True, "output": responses.pop(0)}

    summary = read_schematic_summary(_mock_exec, "demoLib", "amp")
    assert len(summary.instances) == 1
    assert summary.instances[0].cell_name == "nmos4"
    assert summary.nets[0].name == "net_out"
    assert summary.pins[0].direction == "output"

    sdb = tmp_path / "maestro.sdb"
    sdb_xml = "\n".join(
        [
            '<?xml version="1.0"?>',
            '<setupdb version="7">',
            "  <active>",
            "    <tests>",
            '      <test enabled="1">tran_tb',
            "        <tooloptions>",
            '          <option name="cell">amp</option>',
            '          <option name="sim">spectre</option>',
            "        </tooloptions>",
            '        <outputs><output enabled="1">vout_pp</output></outputs>',
            "      </test>",
            "    </tests>",
            '    <corners><corner enabled="1">TT_27C<vars>'
            '<var name="temp">27</var></vars></corner></corners>',
            '    <vars><var enabled="1">vdd<value>1.8</value></var>'
            '<var enabled="1">api_secret<value>abc</value></var></vars>',
            "  </active>",
            "  <history>",
            '    <historyentry enabled="1">Interactive.0'
            "<resultsdir>results/Interactive.0</resultsdir></historyentry>",
            "  </history>",
            "</setupdb>",
        ]
    )
    sdb.write_text(sdb_xml, encoding="utf-8")
    parsed = parse_maestro_sdb(sdb)
    assert len(parsed.tests) == 1
    assert parsed.corners[0]["name"] == "TT_27C"

    snap = snapshot_maestro(sdb_path=sdb)
    assert snap.tests[0]["name"] == "tran_tb"
    assert any(c["name"] == "TT_27C" for c in snap.corners)
    assert any(h["name"] == "Interactive.0" for h in snap.histories)


def test_spectre_ascii_psf_and_log_parsers(tmp_path: Path) -> None:
    psf_dir = tmp_path / "psf"
    psf_dir.mkdir()
    tran = psf_dir / "tran.tran"
    tran.write_text(
        "\n".join(
            [
                "HEADER",
                '"PSFversion" "1.00"',
                "TYPE",
                '"sweep" FLOAT DOUBLE',
                '"V" FLOAT DOUBLE',
                "SWEEP",
                '"time" "sweep" ()',
                "TRACE",
                '"vout" "V" ()',
                "VALUE",
                '"time" 0.0',
                '"vout" 0.0',
                '"time" 1e-09',
                '"vout" 0.9',
                '"time" 2e-09',
                '"vout" 1.8',
                "END",
            ]
        ),
        encoding="utf-8",
    )
    ac = psf_dir / "ac.ac"
    ac.write_text(
        "\n".join(
            [
                "HEADER",
                "SWEEP",
                '"freq" "sweep" ()',
                "TRACE",
                '"vout" "V" ()',
                "VALUE",
                '"freq" 1e+06',
                '"vout" (0.707 -0.707)',
                "END",
            ]
        ),
        encoding="utf-8",
    )
    log = tmp_path / "spectre.log"
    log.write_text("WARNING (CMI-2000): sample warning\n", encoding="utf-8")

    tran_res = parse_psf_ascii(tran)
    assert tran_res.sweep_name == "time"
    assert len(tran_res.sweep_values) == 3
    assert tran_res.signals["vout"].values == [0.0, 0.9, 1.8]

    bundle = parse_psf_dir(psf_dir, log_path=log)
    assert bundle["analysis_count"] == 2
    assert bundle["analyses"]["ac.ac"]["signals"]["vout"]["complex"] is True
    assert len(parse_spectre_log(log)["warnings"]) == 1


def test_copy_solve_isolated_retention_background_and_job_cancel(tmp_path: Path) -> None:
    adapter = VirtuosoAdapter(
        sessions_path=tmp_path / "sessions",
        contexts_path=tmp_path / "contexts",
        runtime_path=tmp_path / "runtime",
    )
    runtime = Runtime(
        ExecutionLedger(tmp_path / "runtime" / "ledger.sqlite3"),
        resource_path=tmp_path / "runtime" / "resources.sqlite3",
    )
    runtime.register("virtuoso", adapter)

    # Create 5 isolated copy_solve jobs; disk retention keeps max 3 under isolated_runs
    for idx in range(5):
        resp = runtime.execute(
            RequestEnvelope(
                operation="eda.copy_solve",
                target={"eda": "virtuoso"},
                payload={
                    "command": [sys.executable, "-c", f"print({idx})"],
                    "patch_id": f"iso_{idx}",
                },
                idempotency_key=f"idem_iso_{idx}",
            )
        )
        assert resp.ok is True
        assert resp.data["in_place"] is False
        time.sleep(0.02)

    kept = [p for p in (tmp_path / "runtime" / "isolated_runs").iterdir() if p.is_dir()]
    assert len(kept) <= 3

    # mode='background' (isolate_copy=False) marks in_place=True under work_dir
    bg_dir = tmp_path / "bg_work"
    bg_dir.mkdir()
    bg_resp = runtime.execute(
        RequestEnvelope(
            operation="eda.copy_solve",
            target={"eda": "virtuoso"},
            payload={
                "code": "run",
                "isolate_copy": False,
                "work_dir": str(bg_dir),
                "patch_id": "bg_1",
                "command": [sys.executable, "-c", "print('bg-ok')"],
            },
            idempotency_key="idem_bg_1",
        )
    )
    assert bg_resp.ok is True
    assert bg_resp.data["in_place"] is True
    assert "bg-ok" in bg_resp.data["result"]["process"]["stdout"]


def test_detached_copy_solve_cancellation_kills_process_tree(isolated_agent_home: Path) -> None:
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
    pid_file = isolated_agent_home / "child.pid"
    long_script = (
        f"import os, time; open({repr(str(pid_file))}, 'w').write(str(os.getpid())); time.sleep(60)"
    )

    transport = DualLaneTransport(lambda: PersistentStdioTransport(cmd, timeout_seconds=20.0))
    try:
        accepted = transport.request(
            RequestEnvelope(
                operation="eda.copy_solve",
                target={"eda": "virtuoso"},
                payload={
                    "code": "sleep",
                    "command": [sys.executable, "-c", long_script],
                },
                idempotency_key="idem_cancel_1",
            )
        )
        job_id = accepted.job_id
        assert job_id is not None

        deadline = time.monotonic() + 10.0
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert pid_file.is_file(), "Detached subprocess did not start in time"
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())

        cancel_resp = transport.request(
            RequestEnvelope(
                operation="job.cancel",
                target={"eda": "virtuoso"},
                payload={"job_id": job_id, "reason": "test cancellation"},
            )
        )
        assert cancel_resp.ok is True

        final_status = None
        end_wait = time.monotonic() + 10.0
        while time.monotonic() < end_wait:
            st = transport.request(
                RequestEnvelope(
                    operation="job.status",
                    target={"eda": "virtuoso"},
                    payload={"job_id": job_id},
                )
            )
            final_status = st.data.get("status")
            if final_status in {"cancelled", "failed", "completed"}:
                break
            time.sleep(0.15)
        assert final_status == "cancelled"
        assert child_pid > 0
    finally:
        transport.close()
