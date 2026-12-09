"""Verification tests for the complete R1 SKILL UI, Menu Builder, Maestro & ViVA suite."""

from __future__ import annotations

from virtuoso_agent_bridge.skill_assets import (
    agent_skill_dir,
    cds_lib_mgr_il_path,
    copy_for_ai_il_path,
    daemon_script_path,
    uds_sidecar_path,
    vab_init_il_path,
    vab_ipc_il_path,
    vab_live_il_path,
)


def test_all_bundled_skill_assets_exist() -> None:
    for path in (
        copy_for_ai_il_path(),
        vab_init_il_path(),
        vab_ipc_il_path(),
        vab_live_il_path(),
        cds_lib_mgr_il_path(),
        daemon_script_path(),
        uds_sidecar_path(),
        agent_skill_dir() / "SKILL.md",
        agent_skill_dir() / "agents" / "openai.yaml",
    ):
        assert path.is_file(), f"Missing bundled asset: {path}"


def test_r1_skill_menu_bindkey_ipc_and_guard_patterns() -> None:
    il_text = copy_for_ai_il_path().read_text(encoding="utf-8")

    # IPC line accumulation buffer
    assert "VAB_IpcRxBuf" in il_text
    assert 'nindex(VAB_IpcRxBuf "\\n")' in il_text

    # Schematic/Symbol 18+10 popup deduplicated by hiMenu handle via postInstallTrigger
    assert "VAB_InjectSchPopupsPostInstall" in il_text
    assert "schGetPopUpMenu" in il_text
    assert "schGetViewPopUpMenu" in il_text
    assert 'makeTable("vabSchPopupSeen"' in il_text

    # Official Menu Builder ONLY registers "maskLayout" for "Navigator Canvas"
    # and ONLY "Navigator" for "schematic" / "schematicSymbol"
    assert 'mbRegisterAction("maskLayout" "vabCopyForAI"' in il_text
    assert 'mbSetContextData("maskLayout" "vabCopyForAI" "Any None" "Navigator Canvas"' in il_text
    assert 'mbSetContextData("schematic" "vabCopyForAISchNav" "Any" "Navigator"' in il_text
    assert 'mbSetContextData("schematicSymbol" "vabCopyForAISymNav" "Any" "Navigator"' in il_text
    assert 'mbRegisterAction("maskLayoutXL"' not in il_text
    assert 'mbRegisterAction("maskLayoutEXL"' not in il_text

    # Maestro History & IC25.1 Results hooks with anti-overwrite chaining/preserve guard
    assert "axlGetDataViewHistoryUserMenu" in il_text
    assert "axlGetCustomOutputResultMenu" in il_text
    assert "VAB_MaestroHookPolicy" in il_text
    assert "maeGetResultsViewSelectedCellsDetails" in il_text
    assert "axlGetTests" in il_text
    assert "axlGetCorners" in il_text
    assert "axlGetVars" in il_text

    # ViVA hooks
    assert "awvInitWindowFunctionAdd" in il_text
    assert "awvGetHiWindow" in il_text
    assert "awvGetSelectedTraceWaveforms" in il_text
    assert "_vivaGetSelectedMarker" in il_text
    assert "_rdbGetSelectedResultsSignals" in il_text

    # True R1 BindKey prefixes
    for pfx in (
        '"Command Interpreter"',
        '"Schematics"',
        '"Symbol"',
        '"Layout"',
        '"Virtuoso XL"',
        '"VLS-EXL"',
        '"VLS-MXL"',
        '"adexl"',
        '"vivaGraph"',
        '"vivaBrowser"',
        '"vivaCalculator"',
    ):
        assert pfx in il_text, f"Missing R1 BindKey prefix {pfx}"

    # Dual clipboard + async text/html sidecar notice + LibMgr callback
    assert "hiSetClipboard(text 'clipboard)" in il_text
    assert "hiSetClipboard(text 'selection)" in il_text
    assert "@@VA_CLIP_HTML:" in il_text
    assert "procedure(VabLibMgrCopyCB(menuName lib cell view file cat)" in il_text

    lm_text = cds_lib_mgr_il_path().read_text(encoding="utf-8")
    assert 'lmgrCreateMenu(\n  "vabEdaAgentMenu"' in lm_text
    assert 'lmgrAddMenuItems("vabEdaAgentMenu" "LCVltcv"' in lm_text
    assert 'lmgrAddMenuItems("menuBar" "" \'("vabEdaAgentMenu"))' in lm_text
    assert '"VabLibMgrCopyCB"' in lm_text
