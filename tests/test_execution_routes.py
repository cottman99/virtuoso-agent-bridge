"""Real execution routes must run a solver rather than only stage input."""


import pytest
from eda_bridge_runtime.errors import ExecutionError
from eda_bridge_runtime.protocol import RequestEnvelope

from virtuoso_agent_bridge import runtime_server as server


@pytest.mark.parametrize(
    "payload", [{}, {"code": "println(1)"}, {"code": "x", "executor_ref": "unknown"}]
)
def test_unsupported_copy_solve(tmp_path, payload):
    adapter = server.VirtuosoAdapter(runtime_path=tmp_path)
    with pytest.raises(ExecutionError) as err:
        adapter._execute_eda_copy_solve(
            RequestEnvelope(operation="eda.copy_solve", payload=payload), None
        )
    assert err.value.code == "unsupported_execution"
    assert not list(tmp_path.rglob("summary.json"))
    assert not list(tmp_path.rglob("solve_task.il"))


@pytest.mark.parametrize("key", ["executor_ref", "solver"])
@pytest.mark.parametrize(
    "executor,filename", [("spectre", "input.scs"), ("ocean", "solve_task.ocn")]
)
@pytest.mark.parametrize("returncode", [0, 1])
def test_inline_executor_routes(tmp_path, monkeypatch, key, executor, filename, returncode):
    calls = []

    def run(path, **kwargs):
        calls.append(path)
        assert path.name == filename
        assert path.read_text() == "solver input"
        return {
            "returncode": returncode,
            "stdout": "ran",
            "stderr": "",
            "log_file": "solver.log",
            "raw_dir": "psf",
        }

    monkeypatch.setattr(server.SpectreRunner, "run", lambda self, path, **kw: run(path, **kw))
    monkeypatch.setattr(server, "run_ocean_script", run)
    adapter = server.VirtuosoAdapter(runtime_path=tmp_path)
    req = RequestEnvelope(
        operation="eda.copy_solve", payload={key: executor, "code": "solver input"}
    )
    if returncode:
        with pytest.raises(ExecutionError) as err:
            adapter._execute_eda_copy_solve(req, None)
        assert err.value.code == "copy_solve_failed"
        assert not list(tmp_path.rglob("summary.json"))
    else:
        result = adapter._execute_eda_copy_solve(req, None)
        assert result.status == "completed"
        assert list(tmp_path.rglob("summary.json"))
    assert len(calls) == 1


@pytest.mark.parametrize("disk_changed", [False, True])
def test_source_disk_observation(tmp_path, monkeypatch, disk_changed):
    source = tmp_path / "schematic.oa"
    source.write_text("before")
    adapter = server.VirtuosoAdapter(runtime_path=tmp_path / "runtime")
    record = {"revision": {"path": str(source), "stat_mtime_ns": source.stat().st_mtime_ns}}
    monkeypatch.setattr(adapter, "_hydrate_target", lambda target: {"_context_record": record})
    monkeypatch.setattr(adapter, "_resolve_session", lambda *a, **kw: {})
    monkeypatch.setattr(
        adapter, "_probe_cellview_state", lambda *a, **kw: ("lib", "cell", "schematic", False)
    )

    def evaluate(*a, **kw):
        if disk_changed:
            import os

            old = source.stat().st_mtime_ns
            os.utime(source, ns=(old, old + 1000000000))
        return {"result": "t"}

    monkeypatch.setattr(adapter, "_eval_on_session", evaluate)
    result = adapter._execute_eda_live_patch(
        RequestEnvelope(operation="eda.live_patch", payload={"code": "mutate"}), None
    )
    assert result.result["source_disk_state"] == ("changed" if disk_changed else "unchanged")
    assert result.result["target_dirty"] is False
    assert result.result["save_result"] == "not_saved"


@pytest.mark.parametrize("failure", ["drift", "exception"])
def test_save_failure_does_not_repeat_code(tmp_path, monkeypatch, failure):
    adapter = server.VirtuosoAdapter(runtime_path=tmp_path)
    monkeypatch.setattr(adapter, "_resolve_session", lambda *a, **kw: {})
    monkeypatch.setattr(
        adapter, "_probe_cellview_state", lambda *a, **kw: ("lib", "cell", "schematic", False)
    )
    calls = []

    def evaluate(session, code, **kw):
        calls.append(code)
        if "dbSave(cv)" in code:
            raise RuntimeError("save failed")
        if "geGetEditCellView" in code:
            return {
                "result": '("lib" "other" "schematic")'
                if failure == "drift"
                else '("lib" "cell" "schematic")'
            }
        return {"result": "t"}

    monkeypatch.setattr(adapter, "_eval_on_session", evaluate)
    result = adapter._execute_eda_live_patch(
        RequestEnvelope(
            operation="eda.live_patch", payload={"code": "mutate", "save_policy": "auto_save"}
        ),
        None,
    )
    assert result.result["save_result"] == "failed"
    assert calls.count("mutate") == 1
    assert sum("dbSave(cv)" in c for c in calls) == (failure == "exception")
