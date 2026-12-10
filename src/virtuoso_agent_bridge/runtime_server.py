"""Protocol v2 adapter and Fast/Exec dual-lane server for Cadence Virtuoso."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from eda_bridge_runtime.adapter import Adapter, AdapterContext, AdapterResult
from eda_bridge_runtime.errors import ExecutionError
from eda_bridge_runtime.jobs import JobStore
from eda_bridge_runtime.kernel import check_cancellation, emit_progress, run_owned_process
from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import (
    ALL_BRIDGE_OPS,
    FAST_OPS_LIST,
    RequestEnvelope,
    ResponseEnvelope,
)
from eda_bridge_runtime.runtime import Runtime
from eda_bridge_runtime.service import DurableService
from eda_bridge_runtime.supervisor import run_job_worker
from eda_bridge_runtime.transport import serve_json_lines

from . import __version__
from .config import load_config
from .context_store import (
    check_context_staleness,
    get_context_refs,
    list_context_refs,
    read_context_ref,
)
from .discovery import discover_docs_roots, discover_ic_installations
from .docs_backend import VirtuosoDocsBackend
from .domains.layout.reader import read_layout_summary
from .domains.maestro.reader import snapshot_maestro
from .domains.schematic.params import read_instance_params
from .domains.schematic.reader import read_schematic_summary
from .domains.symbol.reader import read_symbol_summary
from .paths import (
    contexts_dir,
    isolated_runs_dir,
    patches_path,
    runs_dir,
    runtime_dir,
    sessions_dir,
)
from .skill.codec import decode_skill_output
from .spectre.runner import SpectreRunner, run_ocean_script
from .transport.unix_socket import (
    BridgeTimeoutError,
    SkillEvaluationError,
    SkillSocketClient,
    is_pid_alive,
    list_sessions,
)
from .uds_client import SessionResolutionError, select_pinned_session

_OPERATIONS: dict[str, dict[str, Any]] = {
    "bridge.info": {"handler": "_execute_bridge_info", "mutates": False},
    "context.list": {"handler": "_execute_context_list", "mutates": False},
    "context.get": {"handler": "_execute_context_get", "mutates": False},
    "docs.status": {"handler": "_execute_docs_status", "mutates": False},
    "docs.query": {"handler": "_execute_docs_query", "mutates": False},
    "docs.get": {"handler": "_execute_docs_get", "mutates": False},
    "docs.symbol": {"handler": "_execute_docs_symbol", "mutates": False},
    "job.status": {"handler": "_execute_job_status", "mutates": False},
    "job.cancel": {"handler": "_execute_job_cancel", "mutates": False},
    "eda.inspect": {"handler": "_execute_eda_inspect", "mutates": False},
    "eda.live_patch": {"handler": "_execute_eda_live_patch", "mutates": True},
    "eda.copy_solve": {"handler": "_execute_eda_copy_solve", "mutates": True},
    "eda.rollback": {"handler": "_execute_eda_rollback", "mutates": True},
}

_PROMPT_HINT = (
    "Cadence Virtuoso / Maestro / Spectre bridge (Protocol v2). Resolve pasted "
    "[Virtuoso@...](eda://c/<id>) or [Maestro@...](eda://c/<id>) refs via context.get "
    "and inspect SKILL docs with docs.* first (zero CIW round-trip); use eda.inspect for "
    "read-only SKILL or domain inspection, eda.run(mode='live') / eda.live_patch for "
    "live edits with save_policy=user_approval (default), agent_decided (no automatic save), "
    "or auto_save (save only after successful validation). Programmatic rollback is retired. "
    "Use eda.run(mode='copy_solve' | 'background') with executor_ref='spectre' or 'ocean' "
    "and code for real simulation execution (solver remains an alias)."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _skill_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _skill_find_open_cv(lib: str, cell: str, view: str) -> str:
    """Return a SKILL expression resolving an open cellview via ddGetObj(lib)."""
    return (
        f"let((libObj) libObj = ddGetObj({_skill_quote(lib)}) "
        f"when(libObj dbFindOpenCellView(libObj {_skill_quote(cell)} {_skill_quote(view)})))"
    )


def _prune_oldest_dirs(root: Path, *, keep: int = 2) -> None:
    try:
        dirs = [p for p in root.iterdir() if p.is_dir()]
    except OSError:
        return
    if len(dirs) <= keep:
        return
    dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in dirs[keep:]:
        shutil.rmtree(stale, ignore_errors=True)


def _parse_cellview_triplet(raw: str | None) -> tuple[str | None, str | None, str | None]:
    text = str(raw or "").strip()
    if not text or text.upper() == "CIW":
        return (None, None, None)
    parts = [p.strip() for p in text.split(":")]
    if len(parts) >= 3 and parts[0] and parts[1] and parts[2]:
        return (parts[0], parts[1], parts[2])
    return (None, None, None)


def discover_cadence_installations() -> list[dict[str, Any]]:
    """Best-effort discovery of local Cadence IC installations without probing live GUI."""
    out: list[dict[str, Any]] = []
    for inst in discover_ic_installations():
        out.append(
            {
                "version": inst.version,
                "root": str(inst.root),
                "docs_root": str(inst.finder_dir) if inst.finder_dir else "",
                "virtuoso_bin": str(inst.virtuoso_bin) if inst.virtuoso_bin else None,
                "ocean_bin": str(inst.ocean_bin) if inst.ocean_bin else None,
            }
        )
    return out


def _resolve_docs_root(target: Mapping[str, Any], payload: Mapping[str, Any]) -> Path | None:
    for candidate in (
        payload.get("docs_root"),
        target.get("docs_root"),
        os.environ.get("VIRTUOSO_DOC_ROOT"),
        os.environ.get("VIRTUOSO_DOCS_ROOT"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            finder, _ = discover_docs_roots(candidate.strip())
            if finder is not None:
                return finder
    finder, _ = discover_docs_roots()
    return finder


class VirtuosoAdapter(Adapter):
    """Protocol v2 adapter implementing the 13 canonical operations for Cadence Virtuoso."""

    name = "virtuoso-agent-bridge"
    version = __version__

    def __init__(
        self,
        *,
        sessions_path: Path | None = None,
        contexts_path: Path | None = None,
        runtime_path: Path | None = None,
        docs_cache_path: Path | None = None,
        client_factory: Callable[..., Any] | None = None,
        is_alive: Callable[[int], bool] | None = None,
    ) -> None:
        self._sessions_path = sessions_path
        self._contexts_path = contexts_path
        self._runtime_path = runtime_path
        eff_docs_cache = docs_cache_path or (
            (runtime_path / "docs_cache") if runtime_path else None
        )
        self._docs_backend = VirtuosoDocsBackend(cache_dir_path=eff_docs_cache)
        self._default_docs_probed = False
        self._default_docs_root: Path | None = None
        self._client_factory = client_factory or (
            lambda addr, token=None: SkillSocketClient(addr, token=token)
        )
        self._is_alive = is_alive or is_pid_alive

    def _effective_sessions_dir(self) -> Path:
        if self._sessions_path is not None:
            return self._sessions_path
        return sessions_dir(ensure=False)

    def _effective_contexts_dir(self) -> Path:
        if self._contexts_path is not None:
            return self._contexts_path
        return contexts_dir(ensure=False)

    def _effective_runtime_dir(self) -> Path:
        return self._runtime_path if self._runtime_path is not None else runtime_dir(ensure=True)

    def _effective_patches_path(self) -> Path:
        if self._runtime_path is not None:
            self._runtime_path.mkdir(parents=True, exist_ok=True)
            return self._runtime_path / "patches.json"
        return patches_path()

    def capabilities(self, target: dict[str, Any] | None = None) -> dict[str, Any]:
        del target
        return {
            "bridge": "virtuoso",
            "bridge_version": __version__,
            "eda": "virtuoso",
            "editors": ["schematic", "symbol", "layout", "maestro", "viva"],
            "operations": sorted(_OPERATIONS),
            "fast_ops": list(FAST_OPS_LIST),
            "live_patch_rollback": [],
            "supports_docs": True,
            "supports_rollback": False,
            "supports_copy_solve": True,
            "supports_background": True,
        }

    @staticmethod
    def requires_admission(request: RequestEnvelope) -> bool:
        definition = _OPERATIONS.get(request.operation)
        return bool(definition["mutates"]) if definition is not None else False

    @staticmethod
    def resource_keys(request: RequestEnvelope) -> tuple[str, ...]:
        target = dict(request.target or {})
        payload = dict(request.payload or {})
        session = target.get("session") if isinstance(target.get("session"), Mapping) else {}
        pid = payload.get("pid") or target.get("pid") or session.get("pid")
        sock = payload.get("sock") or target.get("sock") or session.get("sock")
        if request.operation == "eda.copy_solve":
            ws = (
                payload.get("workspace_or_project")
                or target.get("workspace_or_project")
                or "unresolved"
            )
            patch_id = str(payload.get("patch_id") or request.request_id)
            return (f"virtuoso:copy_solve:{ws}:{patch_id}",)
        keys: list[str] = []
        if pid is not None:
            keys.append(f"virtuoso:pid:{pid}")
        elif sock:
            keys.append(f"virtuoso:sock:{sock}")
        ws = payload.get("workspace_or_project") or target.get("workspace_or_project")
        if ws:
            keys.append(f"virtuoso:workspace:{ws}")
        if not keys:
            keys.append(f"virtuoso:op:{request.operation}")
        return tuple(keys)

    def execute(self, request: RequestEnvelope, context: AdapterContext) -> AdapterResult:
        definition = _OPERATIONS.get(request.operation)
        if definition is None:
            raise ValueError(f"Unsupported Virtuoso operation: {request.operation}")
        handler = getattr(self, definition["handler"])
        return handler(request, context)

    # ------------------------------------------------------------------
    # Target & Session Resolution Helpers
    # ------------------------------------------------------------------

    def _hydrate_target(self, target: Mapping[str, Any]) -> dict[str, Any]:
        merged = dict(target or {})
        raw_cid = merged.get("context_id") or merged.get("ref")
        if isinstance(raw_cid, str) and raw_cid.strip():
            record = read_context_ref(raw_cid, directory=self._effective_contexts_dir())
            if isinstance(record, dict):
                merged["_context_record"] = record
                merged.setdefault("workspace_or_project", record.get("workspace_or_project"))
                merged.setdefault("design_or_cellview", record.get("design_or_cellview"))
                merged.setdefault("eda", record.get("eda"))
                merged.setdefault("eda_version", record.get("eda_version"))
                merged.setdefault("editor", record.get("editor"))
                merged.setdefault("scope", record.get("scope"))
                if not merged.get("session") and isinstance(record.get("session"), dict):
                    merged["session"] = dict(record["session"])
        return merged

    def _resolve_session(
        self,
        target: Mapping[str, Any],
        payload: Mapping[str, Any],
        *,
        require_unique: bool = False,
    ) -> dict[str, Any]:
        session_hint = (
            payload.get("session")
            if isinstance(payload.get("session"), Mapping)
            else target.get("session")
            if isinstance(target.get("session"), Mapping)
            else {}
        )
        raw_pid = payload.get("pid") or target.get("pid") or session_hint.get("pid")
        raw_sock = payload.get("sock") or target.get("sock") or session_hint.get("sock")
        pid = int(raw_pid) if raw_pid is not None and str(raw_pid).strip() else None
        sock = str(raw_sock).strip() if raw_sock else None
        display = payload.get("display") or target.get("display") or session_hint.get("display")
        cwd = payload.get("workspace_or_project") or target.get("workspace_or_project")

        try:
            return select_pinned_session(
                self._effective_sessions_dir(),
                target_pid=pid,
                target_sock=sock,
                target_display=str(display) if display else None,
                target_cwd=str(cwd) if cwd else None,
                require_unique=require_unique,
                is_alive=self._is_alive,
            )
        except SessionResolutionError as exc:
            if exc.code == "no_live_session":
                raise ExecutionError(
                    "session_unavailable",
                    "No live Virtuoso session registered in ~/.virtuoso-agent/sessions/",
                    phase="admission",
                ) from exc
            if exc.code == "session_mismatch" and (
                isinstance(exc.details, Mapping) and not exc.details.get("session")
            ):
                raise ExecutionError(
                    "session_unavailable",
                    f"Captured Virtuoso session (pid={pid}, sock={sock}) is not live",
                    phase="admission",
                    evidence={"pid": pid, "sock": sock},
                ) from exc
            raise ExecutionError(
                exc.code,
                exc.message,
                phase="admission",
                evidence=dict(exc.details)
                if isinstance(exc.details, Mapping)
                else {"pid": pid, "sock": sock},
            ) from exc

    def _eval_on_session(
        self,
        sess: Mapping[str, Any],
        code: str,
        *,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        addr: Any = sess.get("address") or sess.get("sock")
        if isinstance(addr, list) and len(addr) == 2:
            addr = (str(addr[0]), int(addr[1]))
        if not addr:
            raise ExecutionError(
                "session_unavailable",
                "Virtuoso session has no socket address",
                phase="admission",
                evidence={"pid": sess.get("pid")},
            )
        tok = sess.get("token")
        try:
            client = self._client_factory(addr, token=tok)
        except TypeError:
            client = self._client_factory(addr)
        try:
            return client.eval_skill(code, timeout_seconds=timeout_seconds)
        except BridgeTimeoutError as exc:
            raise ExecutionError(
                "timed_out",
                str(exc),
                phase="execution",
                evidence={"pid": sess.get("pid"), "sock": str(addr)},
                uncertain=True,
            ) from exc
        except SkillEvaluationError as exc:
            raise ExecutionError(
                exc.code,
                exc.message,
                phase="execution",
                evidence={"pid": sess.get("pid"), **exc.details},
            ) from exc
        except OSError as exc:
            raise ExecutionError(
                "session_unreachable",
                f"Failed to connect to Virtuoso socket {addr}: {exc}",
                phase="admission",
                evidence={"pid": sess.get("pid"), "sock": str(addr)},
            ) from exc

    # ------------------------------------------------------------------
    # Patch Ledger (Execution Observations)
    # ------------------------------------------------------------------

    def _load_patches(self) -> dict[str, Any]:
        path = self._effective_patches_path()
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_patches(self, data: Mapping[str, Any]) -> None:
        path = self._effective_patches_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    # ------------------------------------------------------------------
    # Fast Lane Operations (Direct disk/registry, ZERO CIW round-trip)
    # ------------------------------------------------------------------

    def _execute_bridge_info(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        include_manifest = bool(payload.get("include_manifest"))
        sessions = list_sessions(
            self._effective_sessions_dir(),
            reap=True,
            is_alive=self._is_alive,
        )
        installs = discover_cadence_installations()
        eda_versions = sorted(
            {
                *(
                    str(s.get("virtuoso_version") or "")
                    for s in sessions
                    if s.get("virtuoso_version")
                ),
                *(str(inst["version"]) for inst in installs if inst.get("version")),
            }
        )
        data: dict[str, Any] = {
            "bridge": "virtuoso",
            "bridge_version": __version__,
            "eda": "virtuoso",
            "eda_versions": eda_versions,
            "editors": ["schematic", "symbol", "layout", "maestro", "viva"],
            "installations": installs,
            "hostname": socket.gethostname(),
            "sessions": sessions,
            "capabilities": sorted(ALL_BRIDGE_OPS),
            "supports_docs": True,
            "supports_rollback": False,
            "supports_copy_solve": True,
            "supports_background": True,
            "prompt_hint": _PROMPT_HINT,
        }
        if include_manifest and sessions:
            sess = sessions[0]
            try:
                resp = self._eval_on_session(
                    sess,
                    "let((w cv) w = car(errset(hiGetCurrentWindow() nil)) "
                    "cv = when(w or(car(errset(geGetEditCellView(w) nil)) "
                    "car(errset(geGetWindowCellView(w) nil)))) "
                    "list(when(cv cv~>libName) when(cv cv~>cellName) when(cv cv~>viewName) "
                    "mapcar(lambda((l) l~>name) ddGetLibList())))",
                    timeout_seconds=min(float(request.timeout_seconds or 10), 10.0),
                )
                decoded = decode_skill_output(str(resp.get("result") or ""))
                if isinstance(decoded, list) and len(decoded) >= 4:
                    data["manifest"] = {
                        "cellview": ":".join(str(x) for x in decoded[:3] if x) or None,
                        "libraries": decoded[3] if isinstance(decoded[3], list) else [],
                    }
            except Exception:
                data["manifest"] = None
        return AdapterResult(status="completed", result=data)

    def _execute_context_list(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        limit = int((request.payload or {}).get("limit") or 20)
        return AdapterResult(
            status="completed",
            result=list_context_refs(limit=limit, directory=self._effective_contexts_dir()),
        )

    def _execute_context_get(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        raw_ids = payload.get("ids")
        if raw_ids is None and payload.get("id") is not None:
            raw_ids = [payload["id"]]
        if not isinstance(raw_ids, list):
            raise ValueError("context.get requires payload.ids as a list of context ids")
        ids = [str(item) for item in raw_ids if str(item).strip()]
        return AdapterResult(
            status="completed",
            result=get_context_refs(ids, directory=self._effective_contexts_dir()),
        )

    def _get_docs_root(self, target: Mapping[str, Any], payload: Mapping[str, Any]) -> Path | None:
        for candidate in (
            payload.get("docs_root"),
            target.get("docs_root"),
            os.environ.get("VIRTUOSO_DOC_ROOT"),
            os.environ.get("VIRTUOSO_DOCS_ROOT"),
        ):
            if isinstance(candidate, str) and candidate.strip():
                return _resolve_docs_root(target, payload)
        if not self._default_docs_probed:
            self._default_docs_root = _resolve_docs_root(target, payload)
            self._default_docs_probed = True
        return self._default_docs_root

    def _execute_docs_status(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        docs_root = self._get_docs_root(request.target or {}, request.payload or {})
        if docs_root is None:
            return AdapterResult(
                status="completed",
                result={
                    "ready": False,
                    "eda_version": None,
                    "doc_count": 0,
                    "symbol_count": 0,
                    "categories": [],
                    "docs_root": None,
                    "more_info_dir": None,
                    "building": False,
                },
            )
        st = self._docs_backend.status(
            explicit_docs_root=docs_root, refresh=(request.payload or {}).get("refresh") is True
        )
        eda_ver: str | None = None
        if st.get("docs_root"):
            root_p = Path(str(st["docs_root"]))
            if len(root_p.parents) >= 3:
                eda_ver = root_p.parents[2].name
        return AdapterResult(
            status="completed",
            result={
                "ready": bool(st.get("ready")),
                "eda_version": eda_ver,
                "doc_count": int(st.get("doc_count") or 0),
                "symbol_count": int(st.get("symbol_count") or 0),
                "categories": st.get("categories") or [],
                "docs_root": st.get("docs_root"),
                "more_info_dir": st.get("more_info_dir"),
                "building": False,
            },
        )

    def _execute_docs_query(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        query_text = str(payload.get("query") or "").strip()
        if not query_text:
            raise ValueError("docs.query requires payload.query")
        limit = max(1, min(100, int(payload.get("limit") or 10)))
        category = str(payload.get("category") or "").strip() or None
        docs_root = _resolve_docs_root(request.target or {}, payload)
        if docs_root is None:
            return AdapterResult(status="completed", result={"hits": []})
        res = self._docs_backend.query(
            query_text,
            limit=limit,
            category=category,
            explicit_docs_root=docs_root,
            refresh=payload.get("refresh") is True,
        )
        # Preserve backwards-compatible keys ("title", "domain", "snippet", "source_ref")
        hits = []
        for item in res.get("hits", []):
            hits.append(
                {
                    **item,
                    "title": item.get("symbol"),
                    "domain": item.get("category"),
                    "snippet": item.get("summary"),
                    "source_ref": f"{item.get('path')}#{item.get('symbol')}",
                }
            )
        return AdapterResult(status="completed", result={"hits": hits, "docs_root": str(docs_root)})

    def _execute_docs_get(self, request: RequestEnvelope, context: AdapterContext) -> AdapterResult:
        del context
        payload = request.payload or {}
        doc_path = str(payload.get("path") or payload.get("source_ref") or "").strip()
        if not doc_path:
            raise ValueError("docs.get requires payload.path")
        file_part = doc_path.split("#", 1)[0]
        max_chars = max(200, min(65536, int(payload.get("max_chars") or 8000)))
        focus = str(payload.get("focus") or "").strip() or None
        docs_root = _resolve_docs_root(request.target or {}, payload)
        try:
            doc = self._docs_backend.get_doc(
                file_part,
                focus=focus,
                max_chars=max_chars,
                explicit_docs_root=docs_root,
            )
        except FileNotFoundError as exc:
            raise ExecutionError(
                "docs_not_found",
                f"Documentation file does not exist: {file_part}",
            ) from exc
        return AdapterResult(
            status="completed",
            result={
                "path": doc_path,
                "title": doc.get("title"),
                "content": doc.get("content") or "",
                "truncated": bool(doc.get("truncated")),
                "total_chars": doc.get("total_chars"),
            },
        )

    def _execute_docs_symbol(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        query_text = str(payload.get("query") or payload.get("symbol") or "").strip()
        if not query_text:
            raise ValueError("docs.symbol requires payload.query")
        limit = max(1, min(50, int(payload.get("limit") or 10)))
        docs_root = _resolve_docs_root(request.target or {}, payload)
        if docs_root is None:
            return AdapterResult(status="completed", result={"symbols": []})
        res = self._docs_backend.lookup_symbol(
            query_text,
            limit=limit,
            explicit_docs_root=docs_root,
            refresh=payload.get("refresh") is True,
        )
        symbols = [
            {
                **item,
                "title": item.get("symbol"),
                "domain": item.get("category"),
                "snippet": item.get("summary"),
                "source_ref": f"{item.get('path')}#{item.get('symbol')}",
            }
            for item in res.get("symbols", [])
        ]
        return AdapterResult(
            status="completed", result={"symbols": symbols, "docs_root": str(docs_root)}
        )

    def _execute_job_status(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        jobs_path = self._effective_runtime_dir() / "jobs.sqlite3"
        store = JobStore(jobs_path)
        try:
            store.recover_orphans()
            job_id = str((request.payload or {})["job_id"])
            job = store.get(job_id)
            events = store.events(job_id)
            progress = next(
                (
                    ev["detail"].get("progress")
                    for ev in reversed(events)
                    if ev["detail"].get("event") == "job.progress"
                ),
                None,
            )
            result_env = job.get("result") or {}
            inner_data = result_env.get("data") if isinstance(result_env.get("data"), dict) else {}
            return AdapterResult(
                status="completed",
                result={
                    "job_id": job["job_id"],
                    "status": DurableService._public_status(str(job["state"])),
                    "progress": progress,
                    "percent": progress.get("percent") if isinstance(progress, dict) else None,
                    "stage": (
                        progress.get("stage") if isinstance(progress, dict) else job["state"]
                    ),
                    "result": inner_data or None,
                    "error": result_env.get("error"),
                    "artifacts": inner_data.get("artifacts"),
                },
            )
        finally:
            store.connection.close()

    def _execute_job_cancel(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        jobs_path = self._effective_runtime_dir() / "jobs.sqlite3"
        store = JobStore(jobs_path)
        try:
            job_id = str((request.payload or {})["job_id"])
            reason = str((request.payload or {}).get("reason") or "Cancelled by client")
            job = store.cancel(job_id, reason)
            return AdapterResult(
                status="completed",
                result={
                    "job_id": job_id,
                    "status": str(job["state"]),
                    "cancelled": True,
                },
            )
        finally:
            store.connection.close()

    # ------------------------------------------------------------------
    # Exec Lane Operations (Routed to exact (pid, sock))
    # ------------------------------------------------------------------

    def _execute_eda_inspect(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        target = self._hydrate_target(request.target)
        ctx_record = target.get("_context_record")
        staleness = check_context_staleness(ctx_record) if isinstance(ctx_record, Mapping) else None
        action = str(payload.get("action") or "").strip().lower()
        code = str(payload.get("code") or "")
        if not code.strip() and not action:
            raise ValueError("eda.inspect requires payload.code or payload.action")

        sess = self._resolve_session(target, payload)
        timeout = float(payload.get("timeout_seconds") or request.timeout_seconds or 60)

        if action:
            cv_raw = (
                payload.get("design_or_cellview")
                or payload.get("cellview")
                or target.get("design_or_cellview")
                or target.get("cellview")
            )
            lib, cell, view = _parse_cellview_triplet(cv_raw)

            class _SessionExec:
                def eval_skill(
                    self_exec, expr: str, *, timeout_seconds: float = timeout
                ) -> dict[str, Any]:
                    return self._eval_on_session(sess, expr, timeout_seconds=timeout_seconds)

            exec_wrap = _SessionExec()
            if action == "schematic_summary":
                if not (lib and cell):
                    raise ValueError("schematic_summary requires lib:cell:view target")
                structured = read_schematic_summary(
                    exec_wrap, lib, cell, view or "schematic"
                ).to_dict()
            elif action == "schematic_params":
                inst_name = str(payload.get("instance") or "").strip()
                if not (lib and cell and inst_name):
                    raise ValueError("schematic_params requires cellview + payload.instance")
                structured = read_instance_params(
                    exec_wrap, lib, cell, inst_name, view=view or "schematic"
                )
            elif action == "layout_summary":
                if not (lib and cell):
                    raise ValueError("layout_summary requires lib:cell:view target")
                structured = read_layout_summary(exec_wrap, lib, cell, view or "layout").to_dict()
            elif action == "symbol_summary":
                if not (lib and cell):
                    raise ValueError("symbol_summary requires lib:cell:view target")
                structured = read_symbol_summary(exec_wrap, lib, cell, view or "symbol").to_dict()
            elif action == "maestro_snapshot":
                sess_meta = target.get("session") if isinstance(target.get("session"), dict) else {}
                structured = snapshot_maestro(
                    sdb_path=payload.get("sdb_path") or target.get("workspace_or_project"),
                    executor=exec_wrap,
                    session_name=payload.get("maestro_session") or sess_meta.get("maestro_session"),
                ).to_dict()
            else:
                raise ValueError(f"Unsupported eda.inspect action: {action!r}")

            res_payload: dict[str, Any] = {
                "stdout": "",
                "stderr": "",
                "action": action,
                "result": structured,
                "session": {"pid": sess.get("pid"), "sock": sess.get("sock")},
            }
            if staleness is not None:
                res_payload["stale_context"] = bool(staleness["stale"])
                res_payload["staleness"] = staleness
            return AdapterResult(status="completed", result=res_payload)

        resp = self._eval_on_session(sess, code, timeout_seconds=timeout)
        raw_out = str(resp.get("result") or "")
        out: dict[str, Any] = {
            "stdout": "",
            "stderr": "",
            "raw": raw_out,
            "result": decode_skill_output(raw_out),
            "session": {"pid": sess.get("pid"), "sock": sess.get("sock")},
            "elapsed_ms": resp.get("elapsed_ms"),
        }
        if staleness is not None:
            out["stale_context"] = bool(staleness["stale"])
            out["staleness"] = staleness
        return AdapterResult(status="completed", result=out)

    def _probe_cellview_state(
        self,
        sess: Mapping[str, Any],
        lib: str | None,
        cell: str | None,
        view: str | None,
        *,
        timeout_seconds: float,
    ) -> tuple[str | None, str | None, str | None, bool | None]:
        if lib and cell and view:
            probe_skill = (
                f"let((cv) cv = {_skill_find_open_cv(lib, cell, view)} "
                "list(when(cv cv~>libName) when(cv cv~>cellName) when(cv cv~>viewName) "
                "if(cv && dbIsCellViewModified(cv) t nil) "
                "when(hiGetCurrentForm() t)))"
            )
        else:
            probe_skill = (
                "let((cv) cv = or(geGetEditCellView() geGetWindowCellView(hiGetCurrentWindow())) "
                "list(when(cv cv~>libName) when(cv cv~>cellName) when(cv cv~>viewName) "
                "if(cv && dbIsCellViewModified(cv) t nil) "
                "when(hiGetCurrentForm() t)))"
            )
        resp = self._eval_on_session(sess, probe_skill, timeout_seconds=timeout_seconds)
        decoded = decode_skill_output(str(resp.get("result") or ""))
        if isinstance(decoded, list) and len(decoded) >= 5 and decoded[4] is True:
            raise ExecutionError(
                "ciw_blocked",
                "Virtuoso has an active modal form/dialog open (hiGetCurrentForm() != nil)",
                phase="admission",
                evidence={"pid": sess.get("pid")},
            )
        if isinstance(decoded, list) and len(decoded) >= 4:
            return (
                str(decoded[0]) if decoded[0] else None,
                str(decoded[1]) if decoded[1] else None,
                str(decoded[2]) if decoded[2] else None,
                (decoded[3] is True) if all(decoded[:3]) else None,
            )
        return (lib, cell, view, None)

    def _execute_eda_live_patch(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        payload = request.payload or {}
        code = str(payload.get("code") or "")
        if not code.strip():
            raise ValueError("eda.live_patch requires payload.code")
        target = self._hydrate_target(request.target)
        ctx_record = target.get("_context_record")
        if isinstance(ctx_record, Mapping) and not payload.get("allow_stale", False):
            staleness = check_context_staleness(ctx_record)
            if staleness["stale"]:
                msg = (
                    "Target design file disappeared after Copy for AI context was captured; "
                    "re-capture context or pass allow_stale=True."
                    if staleness.get("reason") == "target_path_missing"
                    else "Target design file mtime changed after Copy for AI context was captured; "
                    "re-capture context or pass allow_stale=True."
                )
                raise ExecutionError(
                    "stale_context",
                    msg,
                    phase="admission",
                    evidence=staleness,
                )
        sess = self._resolve_session(target, payload, require_unique=True)
        timeout = float(payload.get("timeout_seconds") or request.timeout_seconds or 120)
        patch_id = str(payload.get("patch_id") or f"patch_{request.request_id[-8:]}")
        branch_name = str(payload.get("branch_name") or "").strip() or None

        cv_raw = (
            payload.get("design_or_cellview")
            or payload.get("cellview")
            or target.get("design_or_cellview")
            or target.get("cellview")
        )
        req_lib, req_cell, req_view = _parse_cellview_triplet(cv_raw)
        lib, cell, view, pre_modified = self._probe_cellview_state(
            sess,
            req_lib,
            req_cell,
            req_view,
            timeout_seconds=min(15.0, timeout),
        )

        save_policy = payload.get("save_policy", "user_approval")
        if save_policy not in ("user_approval", "agent_decided", "auto_save"):
            raise ValueError("save_policy must be user_approval, agent_decided, or auto_save")

        def disk_snapshot() -> tuple[Any, ...] | None:
            if not isinstance(ctx_record, Mapping):
                return None
            state = check_context_staleness(ctx_record)
            if state.get("current_mtime_ns") is not None:
                return (state.get("checked_path"), state["current_mtime_ns"])
            if state.get("reason") == "target_path_missing":
                return (state.get("checked_path"), "missing")
            return None

        disk_before = disk_snapshot()
        effective_cell = branch_name or cell
        cellview = f"{lib}:{effective_cell}:{view}" if lib and effective_cell and view else None
        branch_created = False
        save_result = "not_saved"

        def observations() -> dict[str, Any]:
            disk_after = disk_snapshot()
            dirty = None
            try:
                observed = self._probe_cellview_state(
                    sess, lib, effective_cell, view, timeout_seconds=min(15.0, timeout)
                )
                if observed[:3] == (lib, effective_cell, view):
                    dirty = observed[3]
            except Exception:
                pass
            return {
                "save_policy": save_policy,
                "source_disk_state": (
                    "unknown"
                    if disk_before is None or disk_after is None
                    else "unchanged"
                    if disk_before == disk_after
                    else "changed"
                ),
                "target_dirty": dirty,
                "post_modified": dirty,
                "save_result": save_result,
            }

        def verify_binding() -> None:
            resp = self._eval_on_session(
                sess,
                "let((cv) cv = geGetEditCellView() "
                "list(when(cv cv~>libName) when(cv cv~>cellName) when(cv cv~>viewName)))",
                timeout_seconds=min(15.0, timeout),
            )
            actual = decode_skill_output(str(resp.get("result") or ""))
            if not cellview or actual != [lib, effective_cell, view]:
                raise ExecutionError(
                    "target_binding_failed",
                    "Edit cellview does not match target",
                    evidence={"actual_cellview": actual},
                )

        if branch_name:
            if not (lib and cell and view):
                raise ExecutionError(
                    "cellview_unresolved", "branch_name requires a source cellview"
                )
            if pre_modified is not False:
                raise ExecutionError(
                    "dirty_source_branch", "Source must be known clean before branching"
                )
            args = f"{_skill_quote(lib)} {_skill_quote(branch_name)} {_skill_quote(view)}"
            branch_skill = (
                f'let((src dst) if(ddGetObj({args}) then "branch_exists" else '
                f"src = {_skill_find_open_cv(lib, cell, view)} "
                f"unless(src src = dbOpenCellViewByType({_skill_quote(lib)} "
                f'{_skill_quote(cell)} {_skill_quote(view)} "" "r")) '
                'unless(src error("Cannot open source cellview")) '
                'if(dbIsCellViewModified(src) then "dirty_source_branch" else '
                f"dst = dbCopyCellView(src {args} nil nil nil) "
                'if(dst then "created" else "copy_failed"))))'
            )
            copied = self._eval_on_session(sess, branch_skill, timeout_seconds=min(30.0, timeout))
            outcome = decode_skill_output(str(copied.get("result") or ""))
            if outcome in ("branch_exists", "dirty_source_branch"):
                raise ExecutionError(
                    outcome, "Branch creation refused", evidence={"cellview": cellview}
                )
            if outcome != "created":
                raise ExecutionError(
                    "branch_copy_failed",
                    "Branch creation was not confirmed",
                    evidence={"cellview": cellview, "branch_created": "unknown"},
                )
            branch_created = True
            try:
                self._eval_on_session(
                    sess,
                    f'let((win) win = deOpenCellView({args} "" nil "a") '
                    'unless(win error("Cannot open branch editor")) hiSetCurrentWindow(win))',
                    timeout_seconds=min(30.0, timeout),
                )
                verify_binding()
            except Exception as exc:
                raise ExecutionError(
                    "target_binding_failed",
                    "Branch created but edit context binding failed",
                    evidence={
                        "cellview": cellview,
                        "branch_created": True,
                        "partial_mutation_possible": False,
                        "detail": str(exc),
                        **observations(),
                    },
                ) from exc

        try:
            patch_resp = self._eval_on_session(sess, code, timeout_seconds=timeout)
            raw_out = str(patch_resp.get("result") or "")
            decoded_out = decode_skill_output(raw_out)
            validate_code = payload.get("validate_code")
            val_decoded: Any = None
            if isinstance(validate_code, str) and validate_code.strip():
                val_resp = self._eval_on_session(sess, validate_code, timeout_seconds=timeout)
                val_decoded = decode_skill_output(str(val_resp.get("result") or ""))
                if val_decoded in (None, False) or (
                    isinstance(val_decoded, dict) and val_decoded.get("ok") is False
                ):
                    raise ExecutionError(
                        "validation_failed",
                        f"Virtuoso live_patch validation failed: {val_decoded!r}",
                        phase="validation",
                    )
        except Exception as exc:
            evidence = {
                "partial_mutation_possible": True,
                "cellview": cellview,
                "branch_created": branch_created,
                **observations(),
            }
            if isinstance(exc, ExecutionError):
                exc.evidence.update(evidence)
                raise
            raise ExecutionError("live_patch_failed", str(exc), evidence=evidence) from exc

        save_error = None
        if save_policy == "auto_save":
            try:
                verify_binding()
                # Re-check in the same evaluation as dbSave to avoid saving a drifted target.
                saved = self._eval_on_session(
                    sess,
                    "let((cv) cv = geGetEditCellView() "
                    f"if(cv && cv~>libName == {_skill_quote(lib)} "
                    f"&& cv~>cellName == {_skill_quote(effective_cell)} "
                    f"&& cv~>viewName == {_skill_quote(view)} then dbSave(cv) else nil))",
                    timeout_seconds=timeout,
                )
                save_result = (
                    "saved"
                    if decode_skill_output(str(saved.get("result") or "")) is True
                    else "failed"
                )
            except Exception as exc:
                save_result = "failed"
                save_error = str(exc)

        data = {
            "patch_id": patch_id,
            "pre_modified": pre_modified,
            **observations(),
            "stdout": "",
            "stderr": "",
            "raw": raw_out,
            "result": decoded_out,
            "validation_result": val_decoded,
            "cellview": cellview,
            "branch_name": branch_name,
            "branch_created": branch_created,
            "session": {"pid": sess.get("pid"), "sock": sess.get("sock")},
            "elapsed_ms": patch_resp.get("elapsed_ms"),
        }
        if save_error:
            data["save_error"] = save_error
        patches = self._load_patches()
        patches[patch_id] = {**data, "state": "applied", "created_at": _utc_now()}
        self._save_patches(patches)
        return AdapterResult(status="completed", result=data)

    def _execute_eda_rollback(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        raise ExecutionError(
            "unsupported_operation",
            "In-place programmatic rollback has been retired. "
            "Inspect and recover the design manually.",
        )

    def _execute_eda_copy_solve(
        self, request: RequestEnvelope, context: AdapterContext
    ) -> AdapterResult:
        del context
        check_cancellation()
        payload = request.payload or {}
        target = self._hydrate_target(request.target)
        code = str(payload.get("code") or "")
        netlist_raw = str(payload.get("netlist") or payload.get("netlist_path") or "").strip()
        ocean_raw = str(payload.get("ocean_script") or "").strip()
        command = payload.get("command")
        executor = str(payload.get("executor_ref") or payload.get("solver") or "").strip().lower()
        if not (
            netlist_raw
            or ocean_raw
            or (isinstance(command, list) and command)
            or (executor in ("spectre", "ocean") and code.strip())
        ):
            raise ExecutionError(
                "unsupported_execution",
                "Provide netlist, ocean_script, command, or code with "
                "executor_ref/solver spectre or ocean",
            )

        patch_id = str(payload.get("patch_id") or f"patch_{request.request_id[-8:]}")
        isolate_copy = bool(payload.get("isolate_copy", True))
        cfg = load_config()
        max_iso = max(1, int(cfg.get("max_isolated_runs") or 3))

        rt_root = self._effective_runtime_dir()
        if self._runtime_path is not None:
            iso_root = rt_root / "isolated_runs"
            bg_root = rt_root / "runs"
        else:
            iso_root = isolated_runs_dir(ensure=True)
            bg_root = runs_dir(ensure=True)

        if isolate_copy:
            iso_root.mkdir(parents=True, exist_ok=True)
            _prune_oldest_dirs(iso_root, keep=max(0, max_iso - 1))
            stage_dir = (
                Path(str(payload["stage_dir"])).expanduser().resolve()
                if payload.get("stage_dir")
                else (iso_root / patch_id)
            )
        else:
            bg_root.mkdir(parents=True, exist_ok=True)
            ws_dir = (
                payload.get("work_dir")
                or payload.get("stage_dir")
                or target.get("workspace_or_project")
            )
            stage_dir = (
                Path(str(ws_dir)).expanduser().resolve()
                if ws_dir and Path(str(ws_dir)).expanduser().is_dir()
                else (bg_root / patch_id)
            )

        stage_dir.mkdir(parents=True, exist_ok=True)
        artifact_dir = stage_dir / "artifacts"
        artifact_dir.mkdir(parents=True, exist_ok=True)

        timeout_sec = max(
            5.0, float(payload.get("max_runtime_seconds") or request.timeout_seconds or 1800.0)
        )
        stall_timeout = (
            float(payload["stall_timeout_seconds"])
            if payload.get("stall_timeout_seconds") is not None
            else 900.0
        )

        emit_progress(
            {"stage": "staging", "patch_id": patch_id, "stage_dir": str(stage_dir), "percent": 5}
        )

        proc_result: dict[str, Any] = {"returncode": 0, "stdout": "", "stderr": ""}
        psf_data: dict[str, Any] | None = None

        if (
            netlist_raw
            or str(payload.get("executor_ref") or payload.get("solver") or "").strip().lower()
            == "spectre"
        ):
            if netlist_raw:
                src_netlist = Path(netlist_raw).expanduser().resolve()
                if not src_netlist.is_file():
                    raise FileNotFoundError(f"Spectre netlist does not exist: {src_netlist}")
                run_netlist = stage_dir / src_netlist.name if isolate_copy else src_netlist
                if isolate_copy and src_netlist != run_netlist:
                    shutil.copy2(src_netlist, run_netlist)
            else:
                run_netlist = stage_dir / "input.scs"
                run_netlist.write_text(code, encoding="utf-8")

            sim = SpectreRunner(payload.get("spectre_bin")).run(
                run_netlist,
                work_dir=stage_dir,
                raw_dir=artifact_dir / "psf",
                log_file=artifact_dir / "spectre.log",
                output_format=str(payload.get("output_format") or "psfascii"),
                timeout_seconds=timeout_sec,
                stall_timeout_seconds=stall_timeout,
                progress_callback=emit_progress,
            )
            proc_result = {
                "returncode": sim["returncode"],
                "stdout": str(sim["stdout"])[-8000:],
                "stderr": str(sim["stderr"])[-8000:],
                "log_file": sim["log_file"],
                "raw_dir": sim["raw_dir"],
            }
            psf_data = sim.get("psf")
            if isinstance(psf_data, Mapping):
                (artifact_dir / "psf_results.json").write_text(
                    json.dumps(psf_data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            if sim["returncode"] != 0:
                raise ExecutionError(
                    "copy_solve_failed",
                    f"Spectre simulation failed with exit code {sim['returncode']}",
                    evidence=proc_result,
                )
        elif (
            ocean_raw
            or str(payload.get("executor_ref") or payload.get("solver") or "").strip().lower()
            == "ocean"
        ):
            if ocean_raw:
                src_ocn = Path(ocean_raw).expanduser().resolve()
                if not src_ocn.is_file():
                    raise FileNotFoundError(f"OCEAN script does not exist: {src_ocn}")
                run_ocn = stage_dir / src_ocn.name if isolate_copy else src_ocn
                if isolate_copy and src_ocn != run_ocn:
                    shutil.copy2(src_ocn, run_ocn)
            else:
                run_ocn = stage_dir / "solve_task.ocn"
                run_ocn.write_text(code, encoding="utf-8")

            ocn = run_ocean_script(
                run_ocn,
                work_dir=stage_dir,
                ocean_bin=payload.get("ocean_bin"),
                timeout_seconds=timeout_sec,
                stall_timeout_seconds=stall_timeout,
                progress_callback=emit_progress,
            )
            proc_result = {
                "returncode": ocn["returncode"],
                "stdout": str(ocn["stdout"])[-8000:],
                "stderr": str(ocn["stderr"])[-8000:],
                "log_file": ocn["log_file"],
            }
            if ocn["returncode"] != 0:
                raise ExecutionError(
                    "copy_solve_failed",
                    f"OCEAN execution failed with exit code {ocn['returncode']}",
                    evidence=proc_result,
                )
        elif isinstance(command, list) and command:
            completed = run_owned_process(
                [str(x) for x in command],
                cwd=stage_dir,
                timeout=timeout_sec,
                stall_timeout=stall_timeout,
                grace_seconds=3.0,
                isolated_copy=isolate_copy,
                progress_callback=emit_progress,
                progress_interval_seconds=0.5,
                watch_paths=[stage_dir, artifact_dir],
                kill_tree=True,
                log_path=artifact_dir / "command.log",
            )
            proc_result = {
                "returncode": completed.returncode,
                "stdout": (completed.stdout or "")[-8000:],
                "stderr": (completed.stderr or "")[-8000:],
            }
            if completed.returncode != 0:
                raise ExecutionError(
                    "copy_solve_failed",
                    f"Background process failed with exit code {completed.returncode}",
                    evidence=proc_result,
                )
        else:
            raise ExecutionError("unsupported_execution", "No matching execution route")

        summary: dict[str, Any] = {
            "patch_id": patch_id,
            "in_place": not isolate_copy,
            "stage_dir": str(stage_dir),
            "artifact_root": str(artifact_dir),
            "process": proc_result,
            "completed_at": _utc_now(),
        }
        if psf_data is not None:
            summary["psf"] = psf_data
        (artifact_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        emit_progress({"stage": "completed", "patch_id": patch_id, "percent": 100})
        return AdapterResult(
            status="completed",
            result={
                "patch_id": patch_id,
                "in_place": not isolate_copy,
                "stage_dir": str(stage_dir),
                "artifact_root": str(artifact_dir),
                "result": summary,
                "psf": psf_data,
                "artifacts": [str(stage_dir), str(artifact_dir)],
            },
        )


def build_runtime(
    ledger_path: str | Path,
    *,
    sessions_path: Path | None = None,
    contexts_path: Path | None = None,
    runtime_path: Path | None = None,
    client_factory: Callable[[Any], Any] | None = None,
    is_alive: Callable[[int], bool] | None = None,
) -> Runtime:
    ledger_p = Path(ledger_path)
    eff_runtime_dir = runtime_path if runtime_path is not None else ledger_p.parent
    runtime = Runtime(
        ExecutionLedger(ledger_p),
        resource_path=eff_runtime_dir / "resources.sqlite3",
    )
    adapter = VirtuosoAdapter(
        sessions_path=sessions_path,
        contexts_path=contexts_path,
        runtime_path=eff_runtime_dir,
        client_factory=client_factory,
        is_alive=is_alive,
    )
    runtime.register("virtuoso", adapter)
    runtime.register("cadence-virtuoso", adapter)
    runtime.register("", adapter)
    return runtime


class VirtuosoDurableService(DurableService):
    """Protocol v2 durable service: only ``eda.copy_solve`` detaches to a worker."""

    def prepare_request(self, request: RequestEnvelope) -> RequestEnvelope:
        target = dict(request.target or {})
        if not target.get("eda") and not target.get("bridge"):
            target["eda"] = "virtuoso"
        payload = dict(request.payload or {})
        op = request.operation
        if op == "eda.run":
            mode = str(payload.get("mode") or "copy_solve").strip().lower()
            if mode == "live":
                op = "eda.live_patch"
            elif mode == "background":
                op = "eda.copy_solve"
                payload["isolate_copy"] = False
            else:
                op = "eda.copy_solve"
                payload.setdefault("isolate_copy", True)
        if op == "eda.copy_solve":
            patch_id = str(payload.get("patch_id") or f"patch_{request.request_id[-8:]}")
            payload["patch_id"] = patch_id
        return RequestEnvelope(
            protocol=request.protocol,
            request_id=request.request_id,
            operation=op,
            target=target,
            payload=payload,
            timeout_seconds=request.timeout_seconds,
            idempotency_key=request.idempotency_key,
            created_at=request.created_at,
        )

    def should_detach(self, request: RequestEnvelope) -> bool:
        return request.operation == "eda.copy_solve"


def serve(
    ledger_path: str | Path,
    input_stream: Any,
    output_stream: Any,
    *,
    jobs_path: str | Path | None = None,
    sessions_path: Path | None = None,
    contexts_path: Path | None = None,
    client_factory: Callable[[Any], Any] | None = None,
    is_alive: Callable[[int], bool] | None = None,
) -> None:
    ledger_p = Path(ledger_path)
    jobs_p = Path(jobs_path) if jobs_path is not None else (ledger_p.parent / "jobs.sqlite3")
    rt_dir = ledger_p.parent

    def _factory(path: Path) -> Runtime:
        return build_runtime(
            path,
            sessions_path=sessions_path,
            contexts_path=contexts_path,
            runtime_path=rt_dir,
            client_factory=client_factory,
            is_alive=is_alive,
        )

    def _worker_cmd(request: RequestEnvelope, job_id: str) -> list[str]:
        del request
        return [
            sys.executable,
            "-m",
            "virtuoso_agent_bridge",
            "runtime",
            "worker",
            "--jobs",
            str(jobs_p),
            "--ledger",
            str(ledger_p),
            "--job-id",
            job_id,
        ]

    service = VirtuosoDurableService(
        jobs_p,
        ledger_p,
        runtime_factory=_factory,
        worker_command=_worker_cmd,
        resource_path=rt_dir / "resources.sqlite3",
    )
    serve_json_lines(
        input_stream,
        output_stream,
        service.handle,
        bridge="virtuoso",
        bridge_version=__version__,
        fast_ops=FAST_OPS_LIST,
    )


def run_worker(jobs_path: str | Path, ledger_path: str | Path, job_id: str) -> ResponseEnvelope:
    return run_job_worker(
        JobStore(jobs_path, resource_path=Path(ledger_path).parent / "resources.sqlite3"),
        job_id,
        build_runtime(ledger_path).execute,
    )
