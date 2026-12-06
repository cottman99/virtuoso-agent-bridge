"""Command-line entrypoint for ``virtuoso-agent``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from eda_bridge_runtime.protocol import RequestEnvelope

from . import __version__
from .addon_installer import addon_status, install_addon, uninstall_addon
from .config import load_config, save_config
from .context_store import get_context_refs, list_context_refs
from .docs_backend import VirtuosoDocsBackend
from .doctor import run_doctor
from .paths import default_jobs_path, default_ledger_path, sessions_dir
from .runtime_server import build_runtime, run_worker, serve
from .skill_assets import (
    agent_skill_dir,
    cds_lib_mgr_il_path,
    copy_for_ai_il_path,
    daemon_script_path,
    uds_sidecar_path,
    vab_init_il_path,
    vab_ipc_il_path,
    vab_live_il_path,
)
from .skill_installer import (
    agent_skill_status,
    install_agent_skill,
    uninstall_agent_skill,
)
from .transport.unix_socket import list_sessions, reap_dead_sessions


def _emit(payload: Any, *, pretty: bool) -> None:
    if pretty:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="virtuoso-agent",
        description="Cadence Virtuoso, Maestro, ViVA & Spectre Protocol v2 Bridge CLI.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")

    commands = parser.add_subparsers(dest="command", required=True)

    # setup
    setup_cmd = commands.add_parser(
        "setup", help="Install Virtuoso SKILL addon, .cdsinit hook, and Agent SKILL."
    )
    setup_cmd.add_argument("--with-libmgr", action="store_true", help="Also hook cdsLibMgr.il.")
    setup_cmd.add_argument("--no-cdsinit", action="store_true", help="Skip editing ~/.cdsinit.")
    setup_cmd.add_argument("--no-skill", action="store_true", help="Skip installing SKILL.md.")
    setup_cmd.add_argument("--cdsinit", type=Path, help="Override .cdsinit path.")
    setup_cmd.add_argument("--libmgr", type=Path, help="Override cdsLibMgr.il path.")
    setup_cmd.add_argument("--addon-dir", type=Path, help="Override ~/.virtuoso-agent/addon path.")
    setup_cmd.add_argument("--skill-dir", type=Path, help="Override ~/.codex/skills target dir.")
    setup_cmd.add_argument("--python", dest="python_exe", help="Python 3.9+ path for UDS sidecar.")
    setup_cmd.add_argument("--docs-root", help="Persist explicit SKILL Finder docs root.")
    setup_cmd.add_argument("--dry-run", action="store_true")

    # addon install | uninstall | status
    addon = commands.add_parser("addon", help="Manage Virtuoso SKILL & UDS daemon installation.")
    addon_sub = addon.add_subparsers(dest="addon_cmd", required=True)
    addon_inst = addon_sub.add_parser("install")
    addon_inst.add_argument("--with-libmgr", action="store_true")
    addon_inst.add_argument("--no-cdsinit", action="store_true")
    addon_inst.add_argument("--cdsinit", type=Path)
    addon_inst.add_argument("--libmgr", type=Path)
    addon_inst.add_argument("--addon-dir", type=Path)
    addon_inst.add_argument("--python", dest="python_exe")
    addon_inst.add_argument("--dry-run", action="store_true")

    addon_uninst = addon_sub.add_parser("uninstall")
    addon_uninst.add_argument("--cdsinit", type=Path)
    addon_uninst.add_argument("--libmgr", type=Path)
    addon_uninst.add_argument("--addon-dir", type=Path)

    addon_st = addon_sub.add_parser("status")
    addon_st.add_argument("--cdsinit", type=Path)
    addon_st.add_argument("--libmgr", type=Path)
    addon_st.add_argument("--addon-dir", type=Path)

    # skill install | uninstall | status
    skill_cmd = commands.add_parser("skill", help="Manage bundled Agent SKILL.md installation.")
    skill_sub = skill_cmd.add_subparsers(dest="skill_cmd", required=True)
    sk_inst = skill_sub.add_parser("install")
    sk_inst.add_argument("--target-dir", type=Path)
    sk_uninst = skill_sub.add_parser("uninstall")
    sk_uninst.add_argument("--target-dir", type=Path)
    sk_st = skill_sub.add_parser("status")
    sk_st.add_argument("--target-dir", type=Path)

    # doctor
    doc_cmd = commands.add_parser(
        "doctor", help="Inspect runtime, sessions, docs, and IC installs."
    )
    doc_cmd.add_argument("--docs-root")
    doc_cmd.add_argument("--no-probe", action="store_true")

    # skill-paths
    commands.add_parser("skill-paths", help="Print bundled SKILL, LibMgr, and daemon asset paths.")

    # sessions
    sessions = commands.add_parser("sessions", help="List or reap Virtuoso UDS sessions.")
    sess_sub = sessions.add_subparsers(dest="sessions_cmd", required=True)
    sess_list = sess_sub.add_parser("list")
    sess_list.add_argument("--no-reap", action="store_true")
    sess_sub.add_parser("reap")

    # contexts
    contexts = commands.add_parser("contexts", help="Read captured eda.context-ref/v1 contexts.")
    ctx_sub = contexts.add_subparsers(dest="contexts_cmd", required=True)
    ctx_list = ctx_sub.add_parser("list")
    ctx_list.add_argument("--limit", type=int, default=20)
    ctx_get = ctx_sub.add_parser("get")
    ctx_get.add_argument("ids", nargs="+")

    # docs status | query | symbol | get
    docs_cmd = commands.add_parser("docs", help="Search local Cadence SKILL Finder & TGF docs.")
    docs_sub = docs_cmd.add_subparsers(dest="docs_cmd", required=True)
    docs_st = docs_sub.add_parser("status")
    docs_st.add_argument("--docs-root")
    docs_q = docs_sub.add_parser("query")
    docs_q.add_argument("query")
    docs_q.add_argument("--category")
    docs_q.add_argument("--limit", type=int, default=10)
    docs_q.add_argument("--docs-root")
    docs_sym = docs_sub.add_parser("symbol")
    docs_sym.add_argument("symbol")
    docs_sym.add_argument("--limit", type=int, default=10)
    docs_sym.add_argument("--docs-root")
    docs_get = docs_sub.add_parser("get")
    docs_get.add_argument("path")
    docs_get.add_argument("--focus")
    docs_get.add_argument("--max-chars", type=int, default=8000)
    docs_get.add_argument("--docs-root")

    # runtime serve | execute | worker
    runtime = commands.add_parser(
        "runtime", help="Run Protocol v2 bridge server or detached job worker."
    )
    rt_sub = runtime.add_subparsers(dest="runtime_cmd", required=True)
    rt_serve = rt_sub.add_parser("serve", help="Serve Virtuoso Protocol v2 over stdio.")
    rt_serve.add_argument("--ledger", type=Path)
    rt_serve.add_argument("--jobs", type=Path)

    rt_exec = rt_sub.add_parser("execute", help="Execute one Protocol v2 request JSON file.")
    rt_exec.add_argument("--request", type=Path, required=True)
    rt_exec.add_argument("--ledger", type=Path)

    rt_worker = rt_sub.add_parser("worker", help=argparse.SUPPRESS)
    rt_worker.add_argument("--jobs", type=Path, required=True)
    rt_worker.add_argument("--ledger", type=Path, required=True)
    rt_worker.add_argument("--job-id", required=True)

    return parser


def run(args: argparse.Namespace) -> tuple[Any, int]:
    if args.command == "setup":
        if args.docs_root and not args.dry_run:
            save_config({"docs_root": args.docs_root})
        addon_res = install_addon(
            target_addon_dir=args.addon_dir,
            cdsinit_path=args.cdsinit,
            libmgr_path=args.libmgr,
            with_libmgr=bool(args.with_libmgr),
            update_cdsinit=not bool(args.no_cdsinit),
            python_exe=args.python_exe,
            dry_run=bool(args.dry_run),
        )
        skill_res = (
            {"skipped": True}
            if args.no_skill or args.dry_run
            else install_agent_skill(target_dir=args.skill_dir)
        )
        diag = run_doctor(
            target_addon_dir=args.addon_dir,
            cdsinit_path=args.cdsinit,
            libmgr_path=args.libmgr,
            skill_target_dir=args.skill_dir,
            explicit_docs_root=args.docs_root,
            probe_live_sessions=not bool(args.dry_run),
        )
        return {"addon": addon_res, "skill": skill_res, "doctor": diag, "config": load_config()}, 0

    if args.command == "addon":
        if args.addon_cmd == "install":
            return (
                install_addon(
                    target_addon_dir=args.addon_dir,
                    cdsinit_path=args.cdsinit,
                    libmgr_path=args.libmgr,
                    with_libmgr=bool(args.with_libmgr),
                    update_cdsinit=not bool(args.no_cdsinit),
                    python_exe=args.python_exe,
                    dry_run=bool(args.dry_run),
                ),
                0,
            )
        if args.addon_cmd == "uninstall":
            return (
                uninstall_addon(
                    target_addon_dir=args.addon_dir,
                    cdsinit_path=args.cdsinit,
                    libmgr_path=args.libmgr,
                ),
                0,
            )
        return (
            addon_status(
                target_addon_dir=args.addon_dir,
                cdsinit_path=args.cdsinit,
                libmgr_path=args.libmgr,
            ),
            0,
        )

    if args.command == "skill":
        if args.skill_cmd == "install":
            return install_agent_skill(target_dir=args.target_dir), 0
        if args.skill_cmd == "uninstall":
            return uninstall_agent_skill(target_dir=args.target_dir), 0
        return agent_skill_status(target_dir=args.target_dir), 0

    if args.command == "doctor":
        return (
            run_doctor(
                explicit_docs_root=args.docs_root,
                probe_live_sessions=not bool(args.no_probe),
            ),
            0,
        )

    if args.command == "skill-paths":
        return (
            {
                "copy_for_ai_il": str(copy_for_ai_il_path()),
                "vab_init_il": str(vab_init_il_path()),
                "vab_ipc_il": str(vab_ipc_il_path()),
                "vab_live_il": str(vab_live_il_path()),
                "cds_lib_mgr_il": str(cds_lib_mgr_il_path()),
                "daemon_script": str(daemon_script_path()),
                "uds_sidecar": str(uds_sidecar_path()),
                "agent_skill_dir": str(agent_skill_dir()),
            },
            0,
        )

    if args.command == "sessions":
        sdir = sessions_dir(ensure=False)
        if args.sessions_cmd == "reap":
            return {"status": "ready", "reaped": reap_dead_sessions(sdir)}, 0
        return {"status": "ready", "sessions": list_sessions(sdir, reap=not args.no_reap)}, 0

    if args.command == "contexts":
        if args.contexts_cmd == "list":
            return list_context_refs(limit=args.limit), 0
        return get_context_refs(args.ids), 0

    if args.command == "docs":
        backend = VirtuosoDocsBackend()
        if args.docs_cmd == "status":
            return backend.status(explicit_docs_root=args.docs_root), 0
        if args.docs_cmd == "query":
            return (
                backend.query(
                    args.query,
                    limit=args.limit,
                    category=args.category,
                    explicit_docs_root=args.docs_root,
                ),
                0,
            )
        if args.docs_cmd == "symbol":
            return (
                backend.lookup_symbol(
                    args.symbol,
                    limit=args.limit,
                    explicit_docs_root=args.docs_root,
                ),
                0,
            )
        return (
            backend.get_doc(
                args.path,
                focus=args.focus,
                max_chars=args.max_chars,
                explicit_docs_root=args.docs_root,
            ),
            0,
        )

    if args.command == "runtime":
        if args.runtime_cmd == "serve":
            ledger = args.ledger or default_ledger_path()
            jobs = args.jobs or default_jobs_path()
            serve(ledger, sys.stdin, sys.stdout, jobs_path=jobs)
            return None, 0
        if args.runtime_cmd == "execute":
            raw_req = json.loads(Path(args.request).read_text(encoding="utf-8"))
            req = RequestEnvelope.from_dict(raw_req)
            ledger = args.ledger or default_ledger_path()
            resp = build_runtime(ledger).execute(req)
            return resp.to_dict(), 0 if resp.status in {"completed", "accepted"} else 1
        if args.runtime_cmd == "worker":
            resp = run_worker(args.jobs, args.ledger, args.job_id)
            return resp.to_dict(), 0 if resp.status in {"completed", "accepted"} else 1

    return {"error": "unknown command"}, 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    payload, code = run(args)
    if payload is not None:
        _emit(payload, pretty=bool(args.pretty))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
