from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter

SKILL_FILE = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "virtuoso_agent_bridge"
    / "skill_assets"
    / "virtuoso_copy_for_ai.il"
)


def test_viva_banner_routes_to_detected_surface_and_maestro_persists_session() -> None:
    text = SKILL_FILE.read_text(encoding="utf-8")
    assert "procedure(VAB_DetectVivaSurface(win appType)" in text
    assert 'VAB_CopyVivaContext(VAB_DetectVivaSurface(win appType) scopeOverride)' in text
    assert 'when(sessName list(list("maestro_session" sessName)))' in text


def test_eda_inspect_maestro_snapshot_reads_session_from_target_metadata(tmp_path: Path) -> None:
    from eda_bridge_runtime.kernel import RequestEnvelope

    srv = VirtuosoAdapter()
    captured: dict[str, object] = {}

    class _FakeSnap:
        def to_dict(self) -> dict[str, object]:
            return {"session": captured.get("session_name"), "tests": []}

    def _fake_snapshot(*, sdb_path=None, executor=None, session_name=None):
        captured["sdb_path"] = sdb_path
        captured["session_name"] = session_name
        return _FakeSnap()

    fake_sess = {"pid": 12345, "sock": str(tmp_path / "12345.sock"), "token": "tok"}
    req = RequestEnvelope(
        operation="eda.inspect",
        target={
            "workspace_or_project": "/tmp/ota_tb/maestro/maestro.sdb",
            "session": {"pid": 12345, "maestro_session": "fnxSession7"},
        },
        payload={"action": "maestro_snapshot"},
    )
    with (
        patch.object(srv, "_resolve_session", return_value=fake_sess),
        patch("virtuoso_agent_bridge.runtime_server.snapshot_maestro", side_effect=_fake_snapshot),
    ):
        res = srv._execute_eda_inspect(req, None)  # type: ignore[arg-type]
    assert captured["session_name"] == "fnxSession7"
    assert res.result["result"]["session"] == "fnxSession7"
