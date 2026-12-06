"""Tests for docs SQLite/HTML backend, addon & skill installers, clipboard, X11, and pinning."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.runtime import Runtime

from virtuoso_agent_bridge.addon_installer import addon_status, install_addon, uninstall_addon
from virtuoso_agent_bridge.cli import main as cli_main
from virtuoso_agent_bridge.clipboard import build_copy_html, format_copy_link
from virtuoso_agent_bridge.context_store import (
    build_virtuoso_context_ref,
    check_context_staleness,
    persist_context_ref,
)
from virtuoso_agent_bridge.docs_backend import VirtuosoDocsBackend
from virtuoso_agent_bridge.host.x11_dialogs import dismiss_non_destructive_dialog
from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter
from virtuoso_agent_bridge.skill_installer import (
    agent_skill_status,
    install_agent_skill,
    uninstall_agent_skill,
)
from virtuoso_agent_bridge.transport.unix_socket import register_session


def test_docs_backend_fnd_tgf_html_to_markdown_and_category_filter(tmp_path: Path) -> None:
    doc_base = tmp_path / "IC25.1" / "doc"
    finder = doc_base / "finder" / "SKILL" / "DFII_SKILL"
    more_info = doc_base / "api_more_info"
    html_dir = doc_base / "skdfref"
    finder.mkdir(parents=True)
    more_info.mkdir(parents=True)
    html_dir.mkdir(parents=True)

    (finder / "skdfref.fnd").write_text(
        '("dbReopen" "dbReopen(d_cellView t_mode) => t / nil" '
        '"Reopens a cellview in the specified mode without modal dialogs.")\n',
        encoding="utf-8",
    )
    (html_dir / "dbReopen.html").write_text(
        "<html><head><title>dbReopen Manual</title></head>"
        "<body><h1>dbReopen</h1><p>Reopens an open database cellview in place.</p></body></html>",
        encoding="utf-8",
    )
    (more_info / "api_more_info.tgf").write_text(
        "dbReopen skdfref/dbReopen.html#firstpage\n",
        encoding="utf-8",
    )

    backend = VirtuosoDocsBackend(cache_dir_path=tmp_path / "cache")
    st = backend.status(explicit_docs_root=finder.parent)
    assert st["ready"] is True
    assert st["symbol_count"] == 1
    assert "DFII_SKILL" in st["categories"]

    q = backend.query("dbReopen", category="DFII_SKILL", explicit_docs_root=finder.parent)
    assert len(q["hits"]) == 1
    assert q["hits"][0]["manual_path"].endswith("dbReopen.html")

    doc = backend.get_doc(q["hits"][0]["manual_path"], focus="dbReopen")
    assert doc["title"] == "dbReopen Manual"
    assert "Reopens an open database cellview in place." in doc["content"]


def test_addon_and_skill_installers_and_setup_cli(tmp_path: Path, capsys) -> None:
    addon_dir = tmp_path / "addon"
    cdsinit = tmp_path / ".cdsinit"
    cdsinit.write_text('; existing user init\nprintf("user init\\n")\n', encoding="utf-8")
    libmgr = tmp_path / "cdsLibMgr.il"
    skill_dst = tmp_path / "codex_skills" / "virtuoso-agent-bridge"

    # Leftover obsolete file from pre-release must be pruned cleanly
    addon_dir.mkdir(parents=True)
    stale_file = addon_dir / "virtuoso_copy_for_ai_v0.il"
    stale_file.write_text("stale", encoding="utf-8")

    res = install_addon(
        target_addon_dir=addon_dir,
        cdsinit_path=cdsinit,
        libmgr_path=libmgr,
        with_libmgr=True,
    )
    assert res["ok"] is True
    assert not stale_file.exists()
    assert "virtuoso_copy_for_ai.il" in res["installed_files"]
    assert res["cdsinit_backup"] and Path(res["cdsinit_backup"]).is_file()

    cds_text = cdsinit.read_text(encoding="utf-8")
    assert "existing user init" in cds_text
    assert "; >>> virtuoso-agent-bridge begin >>>" in cds_text
    assert "lmgr_path" not in cds_text

    # Re-install must remain idempotent with single begin/end block
    install_addon(target_addon_dir=addon_dir, cdsinit_path=cdsinit, libmgr_path=libmgr)
    assert cdsinit.read_text(encoding="utf-8").count("; >>> virtuoso-agent-bridge begin >>>") == 1

    st = addon_status(target_addon_dir=addon_dir, cdsinit_path=cdsinit, libmgr_path=libmgr)
    assert st["installed"] is True and st["cdsinit_hooked"] is True and st["libmgr_hooked"] is True
    assert "vab_unix_socket.py" in st["present_files"]
    assert "vab_clipboard.py" in st["present_files"]

    # Verify standalone daemon & clipboard modules work outside any venv (isolated -I Python)
    import subprocess
    import sys

    probe_daemon = subprocess.run(
        [sys.executable, "-I", str(addon_dir / "virtuoso_agent_daemon.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe_daemon.returncode == 0, probe_daemon.stderr
    probe_clip = subprocess.run(
        [sys.executable, "-I", str(addon_dir / "vab_clipboard.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe_clip.returncode == 0, probe_clip.stderr

    un = uninstall_addon(target_addon_dir=addon_dir, cdsinit_path=cdsinit, libmgr_path=libmgr)
    assert un["addon_removed"] is True and un["cdsinit_block_removed"] is True
    assert "existing user init" in cdsinit.read_text(encoding="utf-8")

    # Agent skill installer
    sk_res = install_agent_skill(target_dir=skill_dst)
    assert sk_res["ok"] is True and agent_skill_status(target_dir=skill_dst)["installed"] is True
    uninstall_agent_skill(target_dir=skill_dst)
    assert agent_skill_status(target_dir=skill_dst)["installed"] is False

    # CLI setup dry-run
    rc = cli_main(
        [
            "setup",
            "--dry-run",
            "--addon-dir",
            str(addon_dir),
            "--cdsinit",
            str(cdsinit),
            "--skill-dir",
            str(skill_dst),
        ]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["addon"]["dry_run"] is True


def test_clipboard_formatting_and_opt_in_x11_dialog_guard() -> None:
    mcp_link = format_copy_link("a1b2c3", "Virtuoso@host · amp", fmt="mcp-resource")
    assert mcp_link.startswith("[Virtuoso@host · amp](mcp-resource://")
    eda_link = format_copy_link("a1b2c3", "Virtuoso@host · amp", fmt="eda")
    assert eda_link == "[Virtuoso@host · amp](eda://c/a1b2c3)"
    at_link = format_copy_link("a1b2c3", "Virtuoso@host · amp", fmt="at")
    assert at_link == "@eda-bridge-runtime:eda://c/a1b2c3"

    snippet = build_copy_html(eda_link, label="A & <B>", uri="eda://c/a1b2c3")
    assert "&amp;" in snippet and "&lt;B&gt;" in snippet

    # Strict opt-in guard refuses modal dismissal by default
    dismiss_res = dismiss_non_destructive_dialog("Virtuoso Information")
    assert dismiss_res["dismissed"] is False
    assert dismiss_res["reason"] == "opt_in_required"


def test_stale_context_and_ambiguous_session_rejection(tmp_path: Path) -> None:
    sdir = tmp_path / "sessions"
    cdir = tmp_path / "contexts"
    rdir = tmp_path / "runtime"
    oa_file = tmp_path / "sch.oa"
    oa_file.write_text("v1", encoding="utf-8")
    old_mtime_ns = oa_file.stat().st_mtime_ns

    pid1 = os.getpid()
    pid2 = os.getpid() + 10000
    register_session(pid=pid1, sock_path=sdir / f"{pid1}.sock", sessions_dir_path=sdir)
    register_session(pid=pid2, sock_path=sdir / f"{pid2}.sock", sessions_dir_path=sdir)

    ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp:schematic",
        workspace_or_project=str(tmp_path),
        session={"pid": pid1, "sock": str(sdir / f"{pid1}.sock"), "display": ":3"},
        revision={"kind": "db_modified", "modified": False, "stat_mtime_ns": old_mtime_ns},
    )
    persist_context_ref(ref, directory=cdir)

    # Touch file so recorded stat_mtime_ns becomes stale
    time.sleep(0.02)
    oa_file.write_text("v2-modified", encoding="utf-8")

    adapter = VirtuosoAdapter(
        sessions_path=sdir,
        contexts_path=cdir,
        runtime_path=rdir,
        is_alive=lambda p: p in {pid1, pid2},
    )
    runtime = Runtime(
        ExecutionLedger(rdir / "ledger.sqlite3"),
        resource_path=rdir / "res.sqlite3",
    )
    runtime.register("virtuoso", adapter)

    # Stale context detected on Fast Lane context.get without touching CIW
    got = runtime.execute(
        RequestEnvelope(
            operation="context.get",
            target={"eda": "virtuoso"},
            payload={"ids": [ref["id"]]},
        )
    )
    assert got.data["contexts"][ref["id"]]["stale_context"] is True

    # Exec Lane live_patch rejects stale context unless allow_stale=True
    stale_err = runtime.execute(
        RequestEnvelope(
            operation="eda.live_patch",
            target={"eda": "virtuoso", "context_id": ref["id"]},
            payload={"code": "(mutate_ok)"},
            idempotency_key="idem_stale_1",
        )
    )
    assert stale_err.ok is False
    assert stale_err.error["code"] == "stale_context"

    # Mutating without pin across 2 live sessions rejects with ambiguous_session
    ambig_err = runtime.execute(
        RequestEnvelope(
            operation="eda.live_patch",
            target={"eda": "virtuoso"},
            payload={"code": "(mutate_ok)"},
            idempotency_key="idem_ambig_1",
        )
    )
    assert ambig_err.ok is False
    assert ambig_err.error["code"] == "ambiguous_session"

    # SKILL fileTimeModified() records 1s timestamps (sec * 1e9); sub-second ns is not stale.
    cur_sec = oa_file.stat().st_mtime_ns // 1_000_000_000
    sec_ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp:schematic",
        workspace_or_project=str(oa_file),
        revision={
            "kind": "db_modified",
            "modified": False,
            "stat_mtime_ns": cur_sec * 1_000_000_000,
        },
    )
    assert check_context_staleness(sec_ref)["stale"] is False
