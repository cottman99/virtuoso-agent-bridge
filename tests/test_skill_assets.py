"""Static verification of bundled SKILL and Python 3.9+ daemon assets."""

from __future__ import annotations

import ast
import os
from pathlib import Path

from virtuoso_agent_bridge.skill_assets import copy_for_ai_il_path, daemon_script_path
from virtuoso_agent_bridge.skill_assets.virtuoso_agent_daemon import VirtuosoPipeBridge


def _check_balanced_parens_skill(source: str) -> None:
    depth = 0
    in_str = False
    escaped = False
    in_comment = False
    for ch in source:
        if in_comment:
            if ch == "\n":
                in_comment = False
            continue
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == ";":
            in_comment = True
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            assert depth >= 0, "Unexpected closing ')' in SKILL script"
    assert not in_str, "Unterminated string literal in SKILL script"
    assert depth == 0, f"Unbalanced parentheses in SKILL script: depth={depth}"


def test_virtuoso_copy_for_ai_il_contains_verified_apis_and_balanced_syntax() -> None:
    text = copy_for_ai_il_path().read_text(encoding="utf-8")
    _check_balanced_parens_skill(text)
    for required_symbol in (
        "deViewTypeIsRegistered",
        "deRegUserTriggers",
        "deGetAppInfo",
        "hiRegCurWindowTrigger",
        "hiSetBindKey",
        "hiGetBindKeyPrefixList",
        "hiSetClipboard",
        "geGetWindowCellView",
        "geGetSelSet",
        "dbGetCellViewDdId",
        "ddGetObjReadPath",
        "dbIsCellViewModified",
        "ipcBeginProcess",
        "ipcWriteProcess",
        "drain",
        "renameFile",
        "eda.context-ref/v1",
        "hiInsertMenuItem",
        "hiGetMenuItems",
        "schMultiple",
        "schNone",
        "symMultiple",
    ):
        assert required_symbol in text, f"Missing verified SKILL API/schema: {required_symbol}"
    assert "hiAddMenuItem" not in text, "hiAddMenuItem does not exist in Cadence SKILL!"


def test_virtuoso_agent_daemon_py_parses_cleanly() -> None:
    source = daemon_script_path().read_text(encoding="utf-8")
    ast.parse(source)
    assert "0o600" in source
    assert "select.select" in source


def test_pipe_bridge_extracts_matching_eval_id_and_skips_stale_markers(tmp_path: Path) -> None:
    r_fd, w_fd = os.pipe()
    try:
        bridge = VirtuosoPipeBridge(
            virtuoso_pid=1234,
            tmp_dir=tmp_path,
            stdin_fd=r_fd,
            stdout_fd=w_fd,
        )
        bridge._rx_buf.extend(
            b'@@VA_BEGIN:ev_stale:OK@@\n"old_reply"\n@@VA_END:ev_stale@@\n'
            b'@@VA_BEGIN:ev_target:OK@@\n"TimeoutError: user signal"\n@@VA_END:ev_target@@\n'
        )
        extracted = bridge._extract_response("ev_target")
        assert extracted == ("OK", '"TimeoutError: user signal"')
        assert len(bridge._rx_buf) == 0
    finally:
        os.close(r_fd)
        os.close(w_fd)
