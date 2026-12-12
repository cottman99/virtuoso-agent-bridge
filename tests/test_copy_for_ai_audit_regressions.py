"""Comprehensive regression tests for all 12 Copy-for-AI audit findings (P0-1 .. P1-12)."""

from __future__ import annotations

import ctypes
import io
import json
import os
import time
from pathlib import Path
from typing import Any

from virtuoso_agent_bridge import clipboard
from virtuoso_agent_bridge.addon_installer import (
    detect_workspace_shadowing,
    install_addon,
    render_libmgr_block,
    uninstall_addon,
)
from virtuoso_agent_bridge.context_store import (
    build_virtuoso_context_ref,
    check_context_staleness,
    validate_context_ref,
)
from virtuoso_agent_bridge.doctor import run_doctor
from virtuoso_agent_bridge.domains.maestro.lifecycle import list_maestro_windows, open_maestro_view
from virtuoso_agent_bridge.domains.maestro.ops import axl_session_setup_file_skill
from virtuoso_agent_bridge.domains.maestro.reader._skill import inspect_maestro_session_skill
from virtuoso_agent_bridge.skill_assets import (
    copy_for_ai_il_path,
    daemon_script_path,
    vab_init_il_path,
    vab_ipc_il_path,
    vab_live_il_path,
)
from virtuoso_agent_bridge.skill_assets.virtuoso_agent_daemon import VirtuosoPipeBridge
from virtuoso_agent_bridge.transport.unix_socket import SkillSocketClient, SkillSocketServer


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


def _read_il() -> str:
    return copy_for_ai_il_path().read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# P0-1: Edit-in-Place cellview priority & hierarchy metadata
# ---------------------------------------------------------------------------
def test_p0_1_edit_in_place_cellview_priority_and_hierarchy_metadata() -> None:
    il = _read_il()
    copy_fn = il[il.index("procedure(VAB_CopyForAI(") :]
    assert copy_fn.index("geGetEditCellView(win)") < copy_fn.index("geGetWindowCellView(win)")
    assert "top_cellview" in copy_fn
    assert "inst_hier" in copy_fn
    assert "geGetInstHier(win)" in copy_fn
    assert "edit_in_place" in copy_fn

    ipc_il = vab_ipc_il_path().read_text(encoding="utf-8")
    _check_balanced_parens_skill(ipc_il)
    assert ipc_il.index("geGetEditCellView(win)") < ipc_il.index("geGetWindowCellView(win)")
    assert "'topCellView" in ipc_il
    assert "'instHier" in ipc_il

    captured_skill: list[str] = []

    def _spy_eval(skill: str, _timeout: float, _req: dict[str, Any]) -> str:
        captured_skill.append(skill)
        return '(nil lib "demo" cell "sub" view "layout" topCellView "demo:top:layout")'

    with SkillSocketServer(("127.0.0.1", 0), _spy_eval) as srv:
        client = SkillSocketClient(srv.bound_address)
        resp = client.active_window()
        assert resp["ok"] is True

    assert len(captured_skill) == 1
    aw_skill = captured_skill[0]
    _check_balanced_parens_skill(aw_skill)
    assert aw_skill.index("geGetEditCellView(w)") < aw_skill.index("geGetWindowCellView(w)")
    assert "'topCellView" in aw_skill
    assert "'instHier" in aw_skill


# ---------------------------------------------------------------------------
# P0-2: Library Manager "" truthiness normalization & primary file resolution
# ---------------------------------------------------------------------------
def test_p0_2_libmgr_empty_string_normalization_and_primary_file() -> None:
    il = _read_il()
    assert "procedure(VAB_NonEmptyStr(" in il
    start = il.index("procedure(VabLibMgrCopyCB(")
    end = il.index("procedure(VAB_FormatObjHierPath(")
    lm_fn = il[start:end]

    for var in ("nLib", "nCell", "nView", "nFile", "nCat"):
        assert f"{var} = VAB_NonEmptyStr(" in lm_fn
    assert 'if(nView then VAB_EditorFromApp(nil nView) else "library")' in lm_fn
    assert "VAB_ResolvePrimaryViewFile(objPath nView)" in lm_fn


# ---------------------------------------------------------------------------
# P0-3: Dedicated CIW context & CIW bindkey isolation
# ---------------------------------------------------------------------------
def test_p0_3_ciw_dedicated_context_and_bindkey_isolation() -> None:
    il = _read_il()
    ciw_start = il.index("procedure(VAB_CopyCIWContext()")
    ciw_end = il.index("procedure(VAB_MbCopySelectionCB(")
    ciw_fn = il[ciw_start:ciw_end]
    assert '"ciw"' in ciw_fn
    assert '"workspace"' in ciw_fn
    assert '"CIW"' in ciw_fn
    assert "hiGetCurrentWindow" not in ciw_fn

    ensure_start = il.index("procedure(VAB_EnsureCIWMenu()")
    ensure_end = il.index("procedure(VAB_OnCurWindow(")
    ensure_fn = il[ensure_start:ensure_end]
    assert "hiGetCIWindow" in ensure_fn
    assert '"VAB_CopyCIWContext()"' in ensure_fn

    assert 'list("Command Interpreter" "VAB_CopyCIWContext()")' in il


# ---------------------------------------------------------------------------
# P0-4: X11 clipboard (no 90s suicide, text/plain atom, stream updates,
#       zombie reaping, and no $HOME in PYTHONPATH)
# ---------------------------------------------------------------------------
class _FakeFunc:
    """Callable wrapper matching ctypes._FuncPtr attribute assignment (argtypes/restype)."""

    def __init__(self, fn: Any) -> None:
        self._fn = fn
        self.argtypes: Any = None
        self.restype: Any = None

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._fn(*args, **kwargs)


class _FakeLibX11:
    """In-memory mock of libX11.so.6 for testing X11 CLIPBOARD protocol without Xorg."""

    def __init__(self, events_fn: Any) -> None:
        self._events_fn = events_fn
        self._atoms: dict[bytes, int] = {}
        self._next_atom = 100
        self.owner_calls: list[tuple[int, int]] = []
        self.change_props: list[tuple[int, int, int, int, bytes, int]] = []
        self.sent_events: list[tuple[int, int]] = []
        self.flush_count = 0
        self.sync_count = 0
        self.get_owner_calls = 0
        self.current_owner = 0
        self.destroyed_windows: list[int] = []
        self.closed_displays: list[int] = []
        self._queue: list[clipboard._XEvent] = []
        self._event_owner_overrides: dict[int, int] = {}

        # ctypes attribute compatibility
        for name in (
            "XOpenDisplay",
            "XDefaultRootWindow",
            "XCreateSimpleWindow",
            "XInternAtom",
            "XSetSelectionOwner",
            "XGetSelectionOwner",
            "XPending",
            "XNextEvent",
            "XChangeProperty",
            "XSendEvent",
            "XFlush",
            "XSync",
            "XDestroyWindow",
            "XCloseDisplay",
        ):
            setattr(self, name, _FakeFunc(getattr(self, f"_impl_{name}")))

    def _impl_XOpenDisplay(self, _disp: bytes) -> int:
        return 0x1000

    def _impl_XDefaultRootWindow(self, _dpy: int) -> int:
        return 1

    def _impl_XCreateSimpleWindow(self, *_args: Any) -> int:
        return 42

    def _impl_XInternAtom(self, _dpy: int, name: bytes, _only_if_exists: int) -> int:
        if name not in self._atoms:
            self._next_atom += 1
            self._atoms[name] = self._next_atom
        return self._atoms[name]

    def _impl_XSetSelectionOwner(self, _dpy: int, sel: int, win: int, _t: int) -> None:
        self.current_owner = win
        self.owner_calls.append((sel, win))
        self._events_fn(self)

    def _impl_XGetSelectionOwner(self, _dpy: int, _sel: int) -> int:
        self.get_owner_calls += 1
        return self.current_owner

    def _impl_XPending(self, _dpy: int) -> int:
        return len(self._queue)

    def _impl_XNextEvent(self, _dpy: int, ev_ptr: Any) -> None:
        ev = self._queue.pop(0)
        if id(ev) in self._event_owner_overrides:
            self.current_owner = self._event_owner_overrides.pop(id(ev))
        ctypes.memmove(ev_ptr, ctypes.byref(ev), ctypes.sizeof(clipboard._XEvent))

    def _impl_XChangeProperty(
        self,
        _dpy: int,
        _req: int,
        prop: int,
        ptype: int,
        fmt: int,
        _mode: int,
        data: bytes,
        nelems: int,
    ) -> None:
        self.change_props.append((prop, ptype, fmt, nelems, bytes(data), len(data)))

    def _impl_XSendEvent(
        self, _dpy: int, requestor: int, _prop: int, _mask: int, ev_ptr: Any
    ) -> None:
        reply = clipboard._XEvent()
        ctypes.memmove(ctypes.byref(reply), ev_ptr, ctypes.sizeof(clipboard._XEvent))
        self.sent_events.append((requestor, int(reply.xselection.property)))

    def _impl_XFlush(self, _dpy: int) -> None:
        self.flush_count += 1

    def _impl_XSync(self, _dpy: int, _discard: int) -> int:
        self.sync_count += 1
        return 1

    def _impl_XDestroyWindow(self, _dpy: int, win: int) -> None:
        self.destroyed_windows.append(win)

    def _impl_XCloseDisplay(self, dpy: int) -> None:
        self.closed_displays.append(dpy)


def test_p0_4_x11_clipboard_text_plain_atom_and_no_90s_suicide(monkeypatch) -> None:
    def _enqueue_requests(fake: _FakeLibX11) -> None:
        for target_name in (b"TARGETS", b"text/plain", b"text/html"):
            ev = clipboard._XEvent()
            ev.xselectionrequest.type = clipboard._SELECTION_REQUEST
            ev.xselectionrequest.requestor = 777
            ev.xselectionrequest.selection = fake._atoms[b"CLIPBOARD"]
            ev.xselectionrequest.target = fake._atoms[target_name]
            ev.xselectionrequest.property = 999
            fake._queue.append(ev)
        clear_ev = clipboard._XEvent()
        clear_ev.type = clipboard._SELECTION_CLEAR
        fake._event_owner_overrides[id(clear_ev)] = 9999
        fake._queue.append(clear_ev)

    fake_x11 = _FakeLibX11(_enqueue_requests)
    monkeypatch.setattr(clipboard, "_load_x11", lambda: fake_x11)

    ok = clipboard.serve_x11_clipboard_owner(
        "[Virtuoso@host · amp](eda://c/a1b2c3)",
        '<a href="eda://c/a1b2c3">Virtuoso</a>',
        display=":9",
    )
    assert ok is True
    assert b"text/plain" in fake_x11._atoms
    assert b"text/plain;charset=utf-8" in fake_x11._atoms
    assert fake_x11.flush_count >= 4

    # Verify TARGETS includes text/plain atom, and both text/plain and text/html were served.
    prop_types = [entry[1] for entry in fake_x11.change_props]
    assert clipboard._XA_ATOM in prop_types
    assert fake_x11._atoms[b"text/plain"] in prop_types
    assert fake_x11._atoms[b"text/html"] in prop_types
    plain_prop = next(e for e in fake_x11.change_props if e[1] == fake_x11._atoms[b"text/plain"])
    assert plain_prop[4] == b"[Virtuoso@host \xc2\xb7 amp](eda://c/a1b2c3)"
    html_prop = next(e for e in fake_x11.change_props if e[1] == fake_x11._atoms[b"text/html"])
    assert b"data-eda" in html_prop[4] or b'href="eda://c/a1b2c3"' in html_prop[4]
    assert fake_x11.destroyed_windows == [42]
    assert fake_x11.closed_displays == [0x1000]


def test_p0_4_x11_clipboard_stream_updates_in_place_without_window_teardown(monkeypatch) -> None:
    def _on_owner(fake: _FakeLibX11) -> None:
        ev = clipboard._XEvent()
        ev.xselectionrequest.type = clipboard._SELECTION_REQUEST
        ev.xselectionrequest.requestor = 888
        ev.xselectionrequest.selection = fake._atoms[b"CLIPBOARD"]
        ev.xselectionrequest.target = fake._atoms[b"text/plain"]
        ev.xselectionrequest.property = 555
        fake._queue.append(ev)

    fake_x11 = _FakeLibX11(_on_owner)
    monkeypatch.setattr(clipboard, "_load_x11", lambda: fake_x11)

    r_fd, w_fd = os.pipe()
    try:
        os.write(
            w_fd,
            (
                json.dumps({"plain": "first-copy", "html": "<a>1</a>", "display": ":9"})
                + "\n"
                + json.dumps({"plain": "second-copy", "html": "<a>2</a>", "display": ":9"})
                + "\n"
            ).encode("utf-8"),
        )
        os.close(w_fd)
        w_fd = -1
        ok = clipboard.serve_x11_clipboard_stream(display=":9", stdin_fd=r_fd)
        assert ok is True
    finally:
        os.close(r_fd)
        if w_fd != -1:
            os.close(w_fd)

    # Same window re-asserted ownership twice without intermediate teardown.
    assert len(fake_x11.owner_calls) == 2
    assert len(fake_x11.destroyed_windows) == 1
    served_plain = [e[4] for e in fake_x11.change_props if e[1] == fake_x11._atoms[b"text/plain"]]
    assert b"first-copy" in served_plain
    assert b"second-copy" in served_plain


def test_p0_4_daemon_clipboard_reaping_persistent_stream_and_no_home_pythonpath(
    tmp_path: Path, monkeypatch
) -> None:
    daemon_src = daemon_script_path().read_text(encoding="utf-8")
    assert "90.0" not in daemon_src
    assert "--serve-stream" in daemon_src

    # Simulate installed standalone ~/.virtuoso-agent/addon/ layout where parents[2] is fake $HOME
    fake_home = tmp_path / "fake_home"
    fake_addon = fake_home / ".virtuoso-agent" / "addon"
    fake_addon.mkdir(parents=True)
    (fake_addon / "vab_clipboard.py").write_text("# stub\n", encoding="utf-8")

    import virtuoso_agent_bridge.skill_assets.virtuoso_agent_daemon as daemon_mod

    monkeypatch.setattr(daemon_mod, "_HERE", fake_addon)
    monkeypatch.setattr(daemon_mod, "_REPO_SRC_ROOT", None)
    monkeypatch.setenv("PYTHONPATH", "/some/site/py")

    r_fd, w_fd = os.pipe()
    try:
        bridge = VirtuosoPipeBridge(
            virtuoso_pid=os.getpid(),
            tmp_dir=tmp_path / "tmp",
            stdin_fd=r_fd,
            stdout_fd=w_fd,
        )
        cmd, env = bridge._build_clipboard_command_and_env(":5")
        assert "-I" in cmd
        assert "--serve-stream" in cmd
        assert "PYTHONPATH" not in env
        assert str(fake_home) not in env.get("PYTHONPATH", "")

        # Verify in-place reuse + clean wait() reaping on replacement and close()
        spawned: list[Any] = []

        class _FakeProc:
            def __init__(self) -> None:
                self.stdin = io.BytesIO()
                self.terminated = False
                self.waited = False
                self._rc: int | None = None

            def poll(self) -> int | None:
                return self._rc

            def terminate(self) -> None:
                self.terminated = True
                self._rc = 0

            def kill(self) -> None:
                self._rc = -9

            def wait(self, timeout: float | None = None) -> int:
                _ = timeout
                self.waited = True
                if self._rc is None:
                    self._rc = 0
                return self._rc

        def _fake_popen(*_args: Any, **_kwargs: Any) -> _FakeProc:
            p = _FakeProc()
            spawned.append(p)
            return p

        monkeypatch.setattr(daemon_mod.sys, "platform", "linux")
        monkeypatch.setattr(daemon_mod.subprocess, "Popen", _fake_popen)

        # Two consecutive copies on the same display reuse ONE process via stdin stream!
        bridge._spawn_clipboard_owner({"plain": "link-1", "html": "<a>1</a>", "display": ":5"})
        bridge._spawn_clipboard_owner({"plain": "link-2", "html": "<a>2</a>", "display": ":5"})
        assert len(spawned) == 1
        lines = spawned[0].stdin.getvalue().decode("utf-8").splitlines()
        assert len(lines) == 2
        assert json.loads(lines[0])["plain"] == "link-1"
        assert json.loads(lines[1])["plain"] == "link-2"

        # Switching DISPLAY cleanly closes and reaps (wait()) the first process!
        bridge._spawn_clipboard_owner({"plain": "link-3", "html": "<a>3</a>", "display": ":6"})
        assert len(spawned) == 2
        assert spawned[0].waited is True

        # close() reaps the second process too!
        bridge.close()
        assert spawned[1].waited is True
    finally:
        os.close(r_fd)
        os.close(w_fd)


# ---------------------------------------------------------------------------
# P0-5: Maestro wrong-history / stale-results / nonexistent IC6.1.8 APIs
# ---------------------------------------------------------------------------
def test_p0_5_maestro_history_priority_and_valid_ic618_apis() -> None:
    il = _read_il()
    il_no_comments = "\n".join(
        line for line in il.splitlines() if not line.lstrip().startswith(";")
    )
    for bogus_api in ("axlGetWindowCellView", "axlGetSessionSetupDBFile", "axlGetOutputs"):
        assert bogus_api not in il_no_comments, (
            f"Nonexistent IC6.1.8 API still called in SKILL: {bogus_api}"
        )

    start = il.index("procedure(VAB_CopyMaestroContext(")
    end = il.index("procedure(VAB_CopyMaestroHistoryCB(")
    mae_fn = il[start:end]

    for valid_api in (
        "axlGetSessionLibName",
        "axlGetSessionCellName",
        "axlGetSessionViewName",
        "ddGetObjReadPath",
        "axlGetSetupDBDir",
        "VAB_ResolvePrimaryViewFile",
        "axlGetHistoryCheckpoint",
        "axlGetHistoryResults",
        "maeGetTestOutputs",
    ):
        assert valid_api in mae_fn, f"Missing official IC6.1.8/IC25.1 API: {valid_api}"

    # Verify historySDB branch runs BEFORE else-branch results/active setup dump
    hist_branch_idx = mae_fn.index("if(historySDB then")
    else_idx = mae_fn.index("else", hist_branch_idx)
    hist_branch = mae_fn[hist_branch_idx:else_idx]
    active_branch = mae_fn[else_idx:]

    assert 'VAB_MakeSelectionItem(histName "history"' in hist_branch
    assert "maeGetResultsViewSelectedCellsDetails" not in hist_branch
    assert "axlGetVars" not in hist_branch
    assert "maeGetTestOutputs" not in hist_branch
    assert "maeGetResultsViewSelectedCellsDetails" in active_branch
    assert "maeGetTestOutputs" in active_branch

    # Verify Python maestro domain builders also avoid nonexistent IC6.1.8 APIs and stay balanced
    for generated in (
        axl_session_setup_file_skill("fnxSession0"),
        inspect_maestro_session_skill("fnxSession0"),
    ):
        _check_balanced_parens_skill(generated)
        assert "axlGetSessionSetupDBFile" not in generated
        assert "axlGetSessionLibName" in generated

    seen_calls: list[str] = []

    def _mock_exec(code: str, **_kwargs: Any) -> dict[str, Any]:
        seen_calls.append(code)
        return {"ok": True, "output": "nil"}

    list_maestro_windows(_mock_exec)
    open_maestro_view(_mock_exec, "demoLib", "tb_amp")
    for code in seen_calls:
        _check_balanced_parens_skill(code)
        assert "axlGetWindowCellView" not in code
        assert "axlGetSessionLibName" in code


# ---------------------------------------------------------------------------
# P0-6: cdsLibMgr.il CSF chaining, empty-file uninstall cleanup, doctor warning
# ---------------------------------------------------------------------------
def test_p0_6_libmgr_csf_chaining_uninstall_cleanup_and_doctor_shadowing(tmp_path: Path) -> None:
    addon_dir = tmp_path / "addon"
    user_home = tmp_path / "home"
    user_home.mkdir()
    cdsinit = user_home / ".cdsinit"
    libmgr = user_home / "cdsLibMgr.il"

    block = render_libmgr_block(addon_dir, libmgr_path=libmgr)
    _check_balanced_parens_skill(block)
    assert 'ddGetStartupAll("cdsLibMgr.il")' in block
    assert "_vabLibMgrChaining" in block
    assert "_vabLoadedLibMgrPaths" in block
    assert "CDS_SITE" in block

    # Install into fresh ~/cdsLibMgr.il, then uninstall -> empty file must be deleted!
    install_addon(
        target_addon_dir=addon_dir,
        cdsinit_path=cdsinit,
        libmgr_path=libmgr,
        with_libmgr=True,
    )
    assert libmgr.is_file()
    _check_balanced_parens_skill(libmgr.read_text(encoding="utf-8"))

    un = uninstall_addon(target_addon_dir=addon_dir, cdsinit_path=cdsinit, libmgr_path=libmgr)
    assert un["libmgr_block_removed"] is True
    assert un["libmgr_file_deleted"] is True
    assert not libmgr.exists()

    # If user had their own lines in ~/cdsLibMgr.il, uninstall keeps their file intact!
    libmgr.write_text('; custom site menu\nprintf("keep me\\n")\n', encoding="utf-8")
    install_addon(
        target_addon_dir=addon_dir,
        cdsinit_path=cdsinit,
        libmgr_path=libmgr,
        with_libmgr=True,
    )
    un2 = uninstall_addon(target_addon_dir=addon_dir, cdsinit_path=cdsinit, libmgr_path=libmgr)
    assert un2["libmgr_block_removed"] is True
    assert un2["libmgr_file_deleted"] is False
    assert "keep me" in libmgr.read_text(encoding="utf-8")

    # Doctor & shadowing detector warn on unhooked workspace ./.cdsinit & ./cdsLibMgr.il
    ws_dir = tmp_path / "project_ws"
    ws_dir.mkdir()
    (ws_dir / ".cdsinit").write_text('; project pdk init\nprintf("pdk\\n")\n', encoding="utf-8")
    (ws_dir / "cdsLibMgr.il").write_text("; project libmgr\n", encoding="utf-8")

    shadow = detect_workspace_shadowing(cdsinit_path=cdsinit, libmgr_path=libmgr, cwd=ws_dir)
    assert shadow["cwd_cdsinit_shadows"] is True
    assert shadow["cwd_libmgr_shadows"] is True
    assert len(shadow["warnings"]) == 2

    diag = run_doctor(
        target_addon_dir=addon_dir,
        cdsinit_path=cdsinit,
        libmgr_path=libmgr,
        probe_live_sessions=False,
        cwd=ws_dir,
    )
    assert diag["addon"]["shadowing"]["cwd_cdsinit_shadows"] is True
    assert diag["addon"]["shadowing"]["cwd_libmgr_shadows"] is True
    assert len(diag["warnings"]) == 2

    # Once workspace files load vab_init.il / ddGetStartupAll, shadowing warnings clear
    (ws_dir / ".cdsinit").write_text(
        'load("~/.virtuoso-agent/addon/vab_init.il")\n', encoding="utf-8"
    )
    (ws_dir / "cdsLibMgr.il").write_text('ddGetStartupAll("cdsLibMgr.il")\n', encoding="utf-8")
    shadow_ok = detect_workspace_shadowing(cdsinit_path=cdsinit, libmgr_path=libmgr, cwd=ws_dir)
    assert shadow_ok["cwd_cdsinit_shadows"] is False
    assert shadow_ok["cwd_libmgr_shadows"] is False
    assert shadow_ok["warnings"] == []


# ---------------------------------------------------------------------------
# P1-7: ViVA human trace names & Browser/Calculator isolation
# ---------------------------------------------------------------------------
def test_p1_7_viva_human_trace_names_and_browser_calculator_isolation() -> None:
    il = _read_il()
    assert "procedure(VAB_IsOpaqueWaveName(" in il
    assert '"srrWave:"' in il
    assert "procedure(VAB_ExtractWaveName(" in il
    assert "drGetWaveformYVec" in il
    assert "awvGetCurrentSubwindow" in il
    assert "awvGetWaveNameList" in il
    assert "awvGetXMarkerNames" in il
    assert "awvGetYMarkerNames" in il
    assert "procedure(VAB_CopyVivaContext(" in il
    assert "calGetBuffer" in il
    assert 'list("vivaGraph" "VAB_CopyVivaContext(\\"vivaGraph\\")")' in il
    assert 'list("vivaBrowser" "VAB_CopyVivaContext(\\"vivaBrowser\\")")' in il
    assert 'list("vivaCalculator" "VAB_CopyVivaContext(\\"vivaCalculator\\")")' in il


# ---------------------------------------------------------------------------
# P1-8: Layout empty-canvas RMB, Navigator hsmGetSelectedSet, lazy hooks/keys
# ---------------------------------------------------------------------------
def test_p1_8_layout_empty_canvas_navigator_hier_and_lazy_hooks() -> None:
    il = _read_il()
    assert (
        'mbSetContextData("maskLayout" "vabCopyForAI" "Any None" "Navigator Canvas" "Common")' in il
    )
    assert "procedure(VAB_CollectHierSelectionItems(" in il
    assert "geGetObjectSelectedSet" in il
    assert "hsmGetSelectedSet" in il
    assert 'VAB_CopyForAI("selection" t)' in il
    assert "procedure(VAB_LayoutPostInstallTrigger(" in il
    assert "'VAB_LayoutPostInstallTrigger" in il
    assert "procedure(VAB_EnsureBindKey(" in il
    assert "hiGetBindKey(pfx key)" in il
    assert "procedure(VAB_EnsureBindKeys()" in il


# ---------------------------------------------------------------------------
# P1-9: axlGetCustomOutputResultMenu @rest args, object adeSession, recursion guard
# ---------------------------------------------------------------------------
def test_p1_9_maestro_result_menu_rest_args_object_session_and_recursion_guard() -> None:
    il = _read_il()
    assert "axlGetCustomOutputResultMenu(@key adeSession)" not in il
    assert "procedure(VAB_ResultMenuWrapper(@rest _args)" in il
    assert "apply(VAB_PrevResultMenuFn _args)" in il
    assert "procedure(VAB_ResolveMaestroSessionName(" in il
    assert "sessOrObj->axlsession" in il
    assert "VAB_OurHistoryMenuFn" in il
    assert "VAB_OurResultMenuFn" in il
    assert "VAB_InHistoryMenuHook" in il
    assert "VAB_InResultMenuHook" in il


# ---------------------------------------------------------------------------
# P1-10: No false stale_context on primary OA/SDB file vs directory mtime
# ---------------------------------------------------------------------------
def test_p1_10_no_false_staleness_on_primary_oa_or_dir_mtime(tmp_path: Path) -> None:
    view_dir = tmp_path / "demoLib" / "amp" / "schematic"
    view_dir.mkdir(parents=True)
    sch_oa = view_dir / "sch.oa"
    sch_oa.write_text("oa-v1", encoding="utf-8")

    # Give sch.oa an older mtime and bump directory mtime (simulating .cdslck create/delete)
    old_sec = int(time.time()) - 3600
    os.utime(sch_oa, (old_sec, old_sec))
    lock_tmp = view_dir / ".cdslck"
    lock_tmp.write_text("lock", encoding="utf-8")
    lock_tmp.unlink()
    dir_sec = view_dir.stat().st_mtime_ns // 1_000_000_000
    assert dir_sec != old_sec

    # Case 1: Primary file recorded (as fixed VAB_ResolvePrimaryViewFile does) -> NOT stale!
    ref_file = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp:schematic",
        workspace_or_project=str(view_dir),
        revision={
            "kind": "db_modified",
            "modified": False,
            "mtime": old_sec,
            "stat_mtime_ns": old_sec * 1_000_000_000,
            "path": str(sch_oa),
        },
    )
    assert check_context_staleness(ref_file)["stale"] is False

    # Case 2: Directory recorded with path_is_dir=True -> compared against dir mtime, NOT sch.oa!
    ref_dir = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp",
        workspace_or_project=str(view_dir),
        revision={
            "kind": "db_modified",
            "modified": False,
            "mtime": dir_sec,
            "stat_mtime_ns": dir_sec * 1_000_000_000,
            "path": str(view_dir),
            "path_is_dir": True,
        },
    )
    assert check_context_staleness(ref_dir)["stale"] is False

    # Case 3: Genuine modification to sch.oa is still detected as stale!
    new_sec = old_sec + 120
    os.utime(sch_oa, (new_sec, new_sec))
    assert check_context_staleness(ref_file)["stale"] is True


# ---------------------------------------------------------------------------
# P1-11: Object metadata fidelity, total_selected, and XL/EXL editor detection
# ---------------------------------------------------------------------------
def test_p1_11_object_metadata_fidelity_total_selected_and_xl_exl_editor() -> None:
    il = _read_il()
    assert "obj~>viaHeader~>viaDefName" in il
    assert "obj~>master~>cellName" in il
    assert "obj~>rows" in il
    assert "obj~>columns" in il
    assert "obj~>term~>name" in il
    assert "obj~>pin~>term~>name" in il
    assert '"\\"purpose\\": %s"' in il
    assert '\\"total_selected\\": %d' in il

    ed_start = il.index("procedure(VAB_EditorFromApp(")
    ed_end = il.index("procedure(VAB_SelectionSummaryLabel(")
    ed_fn = il[ed_start:ed_end]
    assert "cvType" in ed_fn
    assert 'index(lowCvType "masklayout")' in ed_fn
    # Must classify ade/maestro BEFORE matching generic "xl" (so "adexl" is maestro, not layout!)
    assert ed_fn.index('index(lowApp "ade")') < ed_fn.index('index(lowApp "xl")')
    assert 'index(lowApp "vls-")' in ed_fn

    # Verify context_store.validate_context_ref preserves total_selected & EIP session metadata
    rec = build_virtuoso_context_ref(
        design_or_cellview="demoLib:subcell:layout",
        workspace_or_project="/tmp/demoLib/subcell/layout",
        editor="layout",
        session={
            "pid": 1234,
            "sock": "/tmp/1234.sock",
            "top_cellview": "demoLib:top:layout",
            "inst_hier": "/I0/I_SUB",
            "edit_in_place": True,
            "total_selected": 120,
        },
    )
    rec["total_selected"] = 120
    norm = validate_context_ref(rec)
    assert norm["total_selected"] == 120
    assert norm["session"]["top_cellview"] == "demoLib:top:layout"
    assert norm["session"]["inst_hier"] == "/I0/I_SUB"


# ---------------------------------------------------------------------------
# P1-12: Startup safety, -nograph guard, -I/-u env, 0o600, UTC, hostname,
#        JSON control chars, split stderr banner, popup/trigger guards, revert
# ---------------------------------------------------------------------------
def test_p1_12_startup_nograph_isolated_python_0600_utc_hostname_json_banner_revert() -> None:
    init_il = vab_init_il_path().read_text(encoding="utf-8")
    _check_balanced_parens_skill(init_il)
    assert "stringp(VAB_PythonExe)" in init_il
    assert "stringp(VAB_DaemonScript)" in init_il
    assert "hiGraphicMode" in init_il

    il = _read_il()
    _check_balanced_parens_skill(il)
    assert "-u LD_LIBRARY_PATH -u LD_PRELOAD -u PYTHONPATH -u PYTHONHOME %s -I -u %s" in il
    assert "chmod 700" in il
    assert "chmod 600" in il
    assert "WARNING: clipboard write failed" in il
    assert "getHostName()" not in il
    assert "/proc/sys/kernel/hostname" in il
    assert "stringToTime(getCurrentTime())" in il
    assert "\\u%04x" in il
    assert "VAB_StderrLineBuf" in il
    assert 'nindex(VAB_StderrLineBuf "\\n")' in il
    assert "!VAB_MenuHasItem(menu 'VAB_CtxCopyForAI)" in il
    assert "!VAB_MenuHasItem(menu 'VAB_CtxCopyForAIView)" in il
    assert "hiUnregCurWindowTrigger('VAB_OnCurWindow)" in il

    live_il = vab_live_il_path().read_text(encoding="utf-8")
    _check_balanced_parens_skill(live_il)
    assert "newCv && !afterMod" in live_il
    assert "isCallable('hiGetWindowList)" in live_il
    assert "isCallable('hiRedraw)" in live_il


# ---------------------------------------------------------------------------
# Codex Joint Adversarial Review Findings (1..4)
# ---------------------------------------------------------------------------
def test_codex_review_1_hier_selection_never_leaks_across_designs() -> None:
    il = _read_il()
    _check_balanced_parens_skill(il)

    helper_start = il.index("procedure(VAB_ObjBelongsToCellView(")
    hier_start = il.index("procedure(VAB_CollectHierSelectionItems(")
    hier_end = il.index("procedure(VAB_CopyCIWContext()")
    helper_block = il[helper_start:hier_start]
    hier_fn = il[hier_start:hier_end]

    # Must inspect the errset tuple directly (non-nil means call succeeded even if car is nil).
    assert "when(idx == 0 && cv && isCallable('hsmGetSelectedSet)" in hier_fn
    assert "hRes = errset(hsmGetSelectedSet(?cellview cv) nil)" in hier_fn
    assert "if(hRes then" in hier_fn
    assert "hsmSel = car(hRes)" in hier_fn
    # Must NEVER fall through from nil ?cellview result via or(...) to unrestricted selection.
    assert "when(cv car(errset(hsmGetSelectedSet(?cellview cv) nil)))" not in hier_fn
    # Fallback on unsupported ?cellview must filter strictly to objects belonging to cv.
    assert "VAB_HierEntryBelongsToCellView(entry cv)" in hier_fn
    assert "obj~>cellView" in helper_block
    assert "objCv == cv" in helper_block
    assert "oLib == cvLib && oCell == cvCell && oView == cvView" in helper_block
    assert "VAB_ObjBelongsToCellView(rootInst cv)" in helper_block


def test_codex_review_2_x11_delayed_selection_clear_race_preserves_new_copy(monkeypatch) -> None:
    def _make_req(fake: _FakeLibX11, target_name: bytes, requestor: int = 888) -> clipboard._XEvent:
        ev = clipboard._XEvent()
        ev.xselectionrequest.type = clipboard._SELECTION_REQUEST
        ev.xselectionrequest.requestor = requestor
        ev.xselectionrequest.selection = fake._atoms[b"CLIPBOARD"]
        ev.xselectionrequest.target = fake._atoms[target_name]
        ev.xselectionrequest.property = 555
        return ev

    # 1) Stream mode: Virtuoso's hiSetClipboard queues SelectionClear before 2nd NDJSON
    #    update reclaims CLIPBOARD; helper must NOT exit on stale SelectionClear when
    #    XGetSelectionOwner still returns win, and must exit only when owner != win.
    def _on_owner_stream(fake: _FakeLibX11) -> None:
        if len(fake.owner_calls) == 1:
            fake._queue.append(_make_req(fake, b"text/plain"))
        elif len(fake.owner_calls) == 2:
            # Stale SelectionClear arrives after reclaim -> current_owner is still 42 (win).
            stale_clear = clipboard._XEvent()
            stale_clear.type = clipboard._SELECTION_CLEAR
            fake._queue.append(stale_clear)
            # Subsequent paste requests MUST still receive the 2nd payload!
            fake._queue.append(_make_req(fake, b"text/plain"))
            fake._queue.append(_make_req(fake, b"text/html"))
            # Genuine external app steals CLIPBOARD -> current_owner becomes 9999 != 42.
            real_clear = clipboard._XEvent()
            real_clear.type = clipboard._SELECTION_CLEAR
            fake._event_owner_overrides[id(real_clear)] = 9999
            fake._queue.append(real_clear)

    fake_stream = _FakeLibX11(_on_owner_stream)
    monkeypatch.setattr(clipboard, "_load_x11", lambda: fake_stream)

    r_fd, w_fd = os.pipe()
    try:
        # Keep w_fd OPEN while running so exit proves genuine SelectionClear (not EOF).
        os.write(
            w_fd,
            (
                json.dumps({"plain": "first-copy", "html": "<a>1</a>", "display": ":9"})
                + "\n"
                + json.dumps({"plain": "second-copy", "html": "<a>2</a>", "display": ":9"})
                + "\n"
            ).encode("utf-8"),
        )
        ok = clipboard.serve_x11_clipboard_stream(display=":9", stdin_fd=r_fd)
        assert ok is True
    finally:
        os.close(w_fd)
        os.close(r_fd)

    assert len(fake_stream.owner_calls) == 2
    assert fake_stream.sync_count >= 4
    assert fake_stream.destroyed_windows == [42]
    served_plain = [
        e[4] for e in fake_stream.change_props if e[1] == fake_stream._atoms[b"text/plain"]
    ]
    served_html = [
        e[4] for e in fake_stream.change_props if e[1] == fake_stream._atoms[b"text/html"]
    ]
    assert served_plain == [b"first-copy", b"second-copy"]
    assert served_html == [b"<a>2</a>"]

    # 2) One-shot owner mode: stale SelectionClear while still owning win does NOT exit.
    def _on_owner_oneshot(fake: _FakeLibX11) -> None:
        stale_clear = clipboard._XEvent()
        stale_clear.type = clipboard._SELECTION_CLEAR
        fake._queue.append(stale_clear)
        fake._queue.append(_make_req(fake, b"text/plain"))
        real_clear = clipboard._XEvent()
        real_clear.type = clipboard._SELECTION_CLEAR
        fake._event_owner_overrides[id(real_clear)] = 8888
        fake._queue.append(real_clear)

    fake_once = _FakeLibX11(_on_owner_oneshot)
    monkeypatch.setattr(clipboard, "_load_x11", lambda: fake_once)
    assert clipboard.serve_x11_clipboard_owner("keep-me", "<a>keep</a>", display=":9") is True
    once_plain = [e[4] for e in fake_once.change_props if e[1] == fake_once._atoms[b"text/plain"]]
    assert once_plain == [b"keep-me"]
    assert fake_once.sync_count >= 3


def test_codex_review_3_libmgr_csf_fallback_includes_cds_inst_dir_root(tmp_path: Path) -> None:
    block = render_libmgr_block(tmp_path / "addon", libmgr_path=tmp_path / "home" / "cdsLibMgr.il")
    _check_balanced_parens_skill(block)
    assert 'strcat(_vabInst "/cdsLibMgr.il")' in block
    assert 'strcat(_vabInst "/tools/dfII/local/cdsLibMgr.il")' in block
    assert 'strcat(_vabInst "/share/cdssetup/cdsLibMgr.il")' in block


def test_codex_review_4_disappeared_revision_target_marked_stale(tmp_path: Path) -> None:
    from eda_bridge_runtime.ledger import ExecutionLedger
    from eda_bridge_runtime.protocol import RequestEnvelope
    from eda_bridge_runtime.runtime import Runtime

    from virtuoso_agent_bridge.context_store import persist_context_ref
    from virtuoso_agent_bridge.runtime_server import VirtuosoAdapter
    from virtuoso_agent_bridge.transport.unix_socket import register_session

    view_dir = tmp_path / "demoLib" / "amp" / "schematic"
    view_dir.mkdir(parents=True)
    sch_oa = view_dir / "sch.oa"
    sch_oa.write_text("oa-v1", encoding="utf-8")
    # Even if another file exists in the same view directory, deleting recorded sch.oa is stale.
    other_oa = view_dir / "thumbnail.oa"
    other_oa.write_text("thumb", encoding="utf-8")
    recorded_ns = sch_oa.stat().st_mtime_ns

    ref_file = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp:schematic",
        workspace_or_project=str(view_dir),
        revision={
            "kind": "db_modified",
            "modified": False,
            "stat_mtime_ns": recorded_ns,
            "path": str(sch_oa),
        },
    )
    assert check_context_staleness(ref_file)["stale"] is False

    sch_oa.unlink()
    missing_file_res = check_context_staleness(ref_file)
    assert missing_file_res["stale"] is True
    assert missing_file_res["reason"] == "target_path_missing"
    assert missing_file_res["current_mtime_ns"] is None

    # Disappeared directory target with path_is_dir=True is also marked stale.
    cell_dir = tmp_path / "demoLib" / "lna"
    cell_dir.mkdir(parents=True)
    dir_ns = cell_dir.stat().st_mtime_ns
    ref_dir = build_virtuoso_context_ref(
        design_or_cellview="demoLib:lna",
        workspace_or_project=str(cell_dir),
        revision={
            "kind": "db_modified",
            "modified": False,
            "stat_mtime_ns": dir_ns,
            "path": str(cell_dir),
            "path_is_dir": True,
        },
    )
    assert check_context_staleness(ref_dir)["stale"] is False
    cell_dir.rmdir()
    missing_dir_res = check_context_staleness(ref_dir)
    assert missing_dir_res["stale"] is True
    assert missing_dir_res["reason"] == "target_path_missing"

    # Exec Lane live_patch must reject the disappeared-file context with stale_context.
    sdir = tmp_path / "sessions"
    cdir = tmp_path / "contexts"
    rdir = tmp_path / "runtime"
    pid = os.getpid()
    register_session(pid=pid, sock_path=sdir / f"{pid}.sock", sessions_dir_path=sdir)
    ref_file["session"] = {"pid": pid, "sock": str(sdir / f"{pid}.sock"), "display": ":3"}
    persist_context_ref(ref_file, directory=cdir)

    adapter = VirtuosoAdapter(
        sessions_path=sdir,
        contexts_path=cdir,
        runtime_path=rdir,
        is_alive=lambda p: p == pid,
    )
    runtime = Runtime(
        ExecutionLedger(rdir / "ledger.sqlite3"),
        resource_path=rdir / "res.sqlite3",
    )
    runtime.register("virtuoso", adapter)
    patch_err = runtime.execute(
        RequestEnvelope(
            operation="eda.live_patch",
            target={"eda": "virtuoso", "context_id": ref_file["id"]},
            payload={"code": "(mutate_ok)"},
            idempotency_key="idem_missing_target_1",
        )
    )
    assert patch_err.ok is False
    assert patch_err.error["code"] == "stale_context"

    # Remote-host context whose path does not exist locally must stay non-stale (unavailable).
    remote_ref = build_virtuoso_context_ref(
        design_or_cellview="demoLib:amp:schematic",
        workspace_or_project="/nfs/remote_only/demoLib/amp/schematic",
        hostname="remote-eda-host.invalid",
        revision={
            "kind": "db_modified",
            "modified": False,
            "stat_mtime_ns": recorded_ns,
            "path": "/nfs/remote_only/demoLib/amp/schematic/sch.oa",
        },
    )
    remote_res = check_context_staleness(remote_ref)
    assert remote_res["stale"] is False
    assert remote_res["reason"] == "target_path_unavailable"

    # Pathless CIW context (revision.path=None, cwd without OA files) stays non-stale.
    ciw_ref = build_virtuoso_context_ref(
        design_or_cellview="CIW",
        workspace_or_project=str(tmp_path),
        scope="workspace",
        editor="ciw",
        revision={
            "kind": "db_modified",
            "modified": False,
            "stat_mtime_ns": int(time.time()) * 1_000_000_000,
            "path": None,
        },
    )
    ciw_res = check_context_staleness(ciw_ref)
    assert ciw_res["stale"] is False
    assert ciw_res["reason"] == "target_path_unavailable"


def test_viva_menu_resolves_the_matching_plot_window() -> None:
    il = _read_il()
    resolver = il.split("procedure(VAB_VivaGraphWindow(win)", 1)[1].split(
        "procedure(VAB_GetVivaSelectionSnapshot(win)", 1
    )[0]
    assert "awvGetWindowList()" in resolver
    assert "awvGetHiWindow(w) nil)) == win" in resolver
    assert "vivaWin = VAB_VivaGraphWindow(" in il
    assert "unless(vivaWin" in il


def test_viva_visible_items_do_not_consume_selection_slots() -> None:
    il = _read_il()
    graph = il.split("procedure(VAB_GetVivaSelectionSnapshot(win)", 1)[1].split(
        "procedure(VAB_CopyVivaContext(", 1
    )[0]
    assert graph.index("_vivaGetSelectedMarker") < graph.index("awvGetSelectedTraceWaveforms")
    assert "_vivaGetSelectedMarker()" in graph
    assert "_vivaGetSelectedMarker(win)" not in graph
    assert "win == car(errset(awvGetCurrentWindow() nil))" in graph
    assert "when(stringp(markers) markers = list(markers))" in graph
    assert "foreach(wn waveNames" not in graph
    assert "foreach(m xMarkers" not in graph
    assert "foreach(m yMarkers" not in graph
    assert "_rdbGetSelectedResultsSignals" not in graph
    assert "visible_wave_count" in graph
    assert "items = car(snapshot)" in il
    assert 'append(list(list("viva_surface" surface)) cadr(snapshot))' in il
