"""Pure-stdlib atomic ``eda.context-ref/v1`` storage and <5 ms Fast Lane lookup."""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import socket
import urllib.parse
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import contexts_dir

CONTEXT_REF_SCHEMA = "eda.context-ref/v1"
DEFAULT_MCP_SERVER_NAME = "eda-bridge-runtime"
DEFAULT_COPY_LINK_FORMAT = "mcp-resource"
VALID_COPY_LINK_FORMATS: tuple[str, ...] = ("mcp-resource", "eda", "at")
VALID_SCOPES: frozenset[str] = frozenset(
    {"selection", "design", "workspace", "project", "branch", "dds"}
)

CONTEXT_ID_RE = re.compile(r"^[a-z0-9]{6,16}$")
LIVE_CONN_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EDA_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((eda://c/([a-z0-9]{6,16}))\)")
MCP_RESOURCE_LINK_RE = re.compile(
    r"\[([^\]\n]+)\]\((mcp-resource://([^/\s)]+)/([^\s)?]+)(?:\?[^\s)]*)?)\)"
)
MCP_RESOURCE_URI_RE = re.compile(r"\bmcp-resource://([^/\s)]+)/([^\s)?]+)(?:\?[^\s)]*)?")
AT_MENTION_URI_RE = re.compile(
    r"(?:^|[\s\u3002\u3001\uFF0C\uFF1F\uFF01])@([^\s:]+):(eda://(?:c/[a-z0-9]{6,16}|live/[A-Za-z0-9._-]+|recent|connections))\b"
)

RING_KEEP = 200
RING_PRUNE_THRESHOLD = 220


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_mcp_server_name() -> str:
    raw = os.environ.get("EDA_MCP_SERVER_NAME", "").strip()
    return raw or DEFAULT_MCP_SERVER_NAME


def default_copy_link_format() -> str:
    raw = os.environ.get("EDA_COPY_LINK_FORMAT", "").strip().lower()
    if raw in VALID_COPY_LINK_FORMATS:
        return raw
    return DEFAULT_COPY_LINK_FORMAT


def _sanitize_label(label: str) -> str:
    text = str(label or "").strip()
    if "]" in text or "\n" in text or "\r" in text:
        text = text.replace("]", ")").replace("\r", " ").replace("\n", " ").strip()
    return text or "EDA"


def format_selection_summary(selection: Sequence[Any]) -> str:
    """Summarize up to 3 selected names, compacting >3 items."""
    names: list[str] = []
    for item in selection:
        if isinstance(item, Mapping):
            name = str(item.get("name") or item.get("id") or item.get("kind") or "").strip()
        else:
            name = str(item or "").strip()
        if name:
            names.append(name)
    if not names:
        return ""
    if len(names) <= 3:
        return ",".join(names)
    return f"{names[0]},{names[1]} +{len(names) - 2}"


def build_context_label(
    eda_prefix: str,
    design_or_cell: str,
    *,
    selection_summary: str = "",
    host: str | None = None,
) -> str:
    prefix = str(eda_prefix or "EDA").strip()
    if host and str(host).strip():
        prefix = f"{prefix}@{str(host).strip()}"
    parts = [prefix, str(design_or_cell or "design").strip()]
    if selection_summary and str(selection_summary).strip():
        parts.append(str(selection_summary).strip())
    return " · ".join(parts)


def format_markdown_link(context_id: str, label: str) -> str:
    cid = str(context_id or "").strip().lower()
    if not CONTEXT_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {context_id!r}")
    return f"[{_sanitize_label(label)}](eda://c/{cid})"


def format_copy_link(
    context_id: str,
    label: str | None = None,
    *,
    fmt: str | None = None,
    server_name: str | None = None,
    eda_prefix: str | None = None,
    design_or_cell: str | None = None,
    selection_summary: str = "",
    host: str | None = None,
) -> str:
    """Format one context reference for clipboard copy (``mcp-resource``, ``eda``, or ``at``)."""
    cid = str(context_id or "").strip().lower()
    if not CONTEXT_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {context_id!r}")
    effective_label = _sanitize_label(
        str(label).strip()
        if label is not None and str(label).strip()
        else build_context_label(
            eda_prefix or "EDA",
            design_or_cell or "design",
            selection_summary=selection_summary,
            host=host,
        )
    )
    clean_uri = f"eda://c/{cid}"
    eff_fmt = (fmt or default_copy_link_format()).strip().lower()
    if eff_fmt not in VALID_COPY_LINK_FORMATS:
        eff_fmt = DEFAULT_COPY_LINK_FORMAT
    eff_server = (server_name or default_mcp_server_name()).strip() or DEFAULT_MCP_SERVER_NAME
    if eff_fmt == "eda":
        return f"[{effective_label}]({clean_uri})"
    if eff_fmt == "at":
        return f"@{eff_server}:{clean_uri}"
    encoded_server = urllib.parse.quote(eff_server, safe="")
    encoded_uri = urllib.parse.quote(clean_uri, safe="")
    return f"[{effective_label}](mcp-resource://{encoded_server}/{encoded_uri})"


def _unwrap_resource_uri(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    md_mcp = MCP_RESOURCE_LINK_RE.fullmatch(text)
    if md_mcp is not None:
        return urllib.parse.unquote(md_mcp.group(4)).strip()
    md_eda = EDA_LINK_RE.fullmatch(text)
    if md_eda is not None:
        return md_eda.group(2).strip()
    if text.startswith("[") and text.endswith(")") and "](" in text:
        href = text.rsplit("](", 1)[1][:-1].strip()
        if href:
            text = href
    mcp_match = MCP_RESOURCE_URI_RE.fullmatch(text)
    if mcp_match is not None:
        return urllib.parse.unquote(mcp_match.group(2)).strip()
    at_match = AT_MENTION_URI_RE.fullmatch(text)
    if at_match is not None:
        return at_match.group(2).strip()
    if text.startswith("@") and ":eda://" in text:
        return text.split(":", 1)[1].strip()
    return text


def parse_eda_resource_uri(raw: str) -> tuple[str, str] | None:
    inner = _unwrap_resource_uri(raw)
    if not inner:
        return None
    if inner == "eda://recent":
        return ("recent", "")
    if inner == "eda://connections":
        return ("connections", "")
    if inner.startswith("eda://c/"):
        cid = inner[len("eda://c/") :].strip().lower()
        return ("context", cid) if CONTEXT_ID_RE.fullmatch(cid) else None
    if inner.startswith("eda://live/"):
        conn_id = urllib.parse.unquote(inner[len("eda://live/") :]).strip()
        return ("live", conn_id) if LIVE_CONN_RE.fullmatch(conn_id) else None
    if CONTEXT_ID_RE.fullmatch(inner.lower()):
        return ("context", inner.lower())
    return None


def extract_context_id(raw: str) -> str | None:
    """Normalize a bare ID, ``eda://c/<id>``, ``mcp-resource://``, or Markdown link."""
    parsed = parse_eda_resource_uri(raw)
    if parsed is not None and parsed[0] == "context":
        return parsed[1]
    clean = str(raw or "").strip().lower()
    if CONTEXT_ID_RE.fullmatch(clean):
        return clean
    return None


def validate_context_ref(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one ``eda.context-ref/v1`` JSON object purely via stdlib."""
    if not isinstance(payload, Mapping):
        raise TypeError("context ref must be an object")
    schema = payload.get("schema")
    if schema != CONTEXT_REF_SCHEMA:
        raise ValueError(f"unsupported context ref schema: {schema!r}")

    cid = str(payload.get("id") or "").strip().lower()
    if not CONTEXT_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {cid!r}")

    expected_uri = f"eda://c/{cid}"
    uri = str(payload.get("uri") or "").strip()
    if uri != expected_uri:
        raise ValueError(f"context uri {uri!r} does not match {expected_uri!r}")

    label = str(payload.get("label") or "").strip()
    if not label:
        raise ValueError("context label is required")

    markdown = str(payload.get("markdown") or "").strip()
    link_match = EDA_LINK_RE.fullmatch(markdown)
    mcp_match = MCP_RESOURCE_LINK_RE.fullmatch(markdown)
    valid_markdown = bool(
        (link_match and link_match.group(3) == cid)
        or (mcp_match and urllib.parse.unquote(mcp_match.group(4)).strip() == expected_uri)
    )
    if not valid_markdown:
        raise ValueError(f"context markdown {markdown!r} does not match canonical link format")

    eda = str(payload.get("eda") or "").strip()
    if not eda:
        raise ValueError("context eda is required")

    hostname = str(payload.get("hostname") or "").strip()
    if not hostname:
        raise ValueError("context hostname is required")

    captured_at = str(payload.get("captured_at") or "").strip()
    if not captured_at:
        raise ValueError("context captured_at is required")

    scope = str(payload.get("scope") or "").strip()
    if scope not in VALID_SCOPES:
        raise ValueError(f"unsupported context scope: {scope!r}")

    workspace_or_project = payload.get("workspace_or_project")
    if not isinstance(workspace_or_project, str):
        raise ValueError("workspace_or_project must be a string")

    design_or_cellview = payload.get("design_or_cellview")
    if not isinstance(design_or_cellview, str):
        raise ValueError("design_or_cellview must be a string")

    session = payload.get("session")
    if session is not None and not isinstance(session, Mapping):
        raise ValueError("session must be an object")

    selection = payload.get("selection")
    if selection is not None and not isinstance(selection, list):
        raise ValueError("selection must be a list")

    branch_items = payload.get("branch_items")
    if branch_items is not None and not isinstance(branch_items, list):
        raise ValueError("branch_items must be a list")

    bbox_uu = payload.get("bbox_uu")
    if bbox_uu is not None and (
        not isinstance(bbox_uu, list)
        or len(bbox_uu) != 4
        or any(not isinstance(v, int | float) or isinstance(v, bool) for v in bbox_uu)
    ):
        raise ValueError("bbox_uu must be null or a 4-number list")

    revision = payload.get("revision")
    if revision is not None and not isinstance(revision, Mapping):
        raise ValueError("revision must be null or an object")

    normalized: dict[str, Any] = {
        "schema": CONTEXT_REF_SCHEMA,
        "id": cid,
        "uri": expected_uri,
        "label": label,
        "markdown": markdown,
        "eda": eda,
        "eda_version": payload.get("eda_version"),
        "hostname": hostname,
        "captured_at": captured_at,
        "scope": scope,
        "workspace_or_project": workspace_or_project,
        "design_or_cellview": design_or_cellview,
        "editor": payload.get("editor"),
        "session": copy.deepcopy(dict(session or {})),
        "selection": copy.deepcopy(list(selection or [])),
        "branch_items": [str(item) for item in (branch_items or [])],
        "bbox_uu": [float(v) for v in bbox_uu] if bbox_uu is not None else None,
        "revision": copy.deepcopy(dict(revision)) if revision is not None else None,
    }
    if payload.get("connection_id"):
        normalized["connection_id"] = str(payload["connection_id"])
    raw_total = payload.get("total_selected")
    if isinstance(raw_total, int) and not isinstance(raw_total, bool) and raw_total >= 0:
        normalized["total_selected"] = raw_total
    return normalized


def build_virtuoso_context_ref(
    *,
    design_or_cellview: str,
    workspace_or_project: str = "",
    scope: str = "selection",
    editor: str = "schematic",
    eda: str = "virtuoso",
    selection: Sequence[Mapping[str, Any]] = (),
    branch_items: Sequence[str] = (),
    bbox_uu: Sequence[float] | None = None,
    session: Mapping[str, Any] | None = None,
    revision: Mapping[str, Any] | None = None,
    eda_version: str | None = None,
    hostname: str | None = None,
    context_id: str | None = None,
    captured_at: str | None = None,
) -> dict[str, Any]:
    """Construct and validate a canonical ``eda.context-ref/v1`` record for Virtuoso/Maestro."""
    cid = (context_id or secrets.token_hex(3)).strip().lower()
    eff_host = (hostname or socket.gethostname() or "localhost").strip()
    short_host = eff_host.split("@")[-1].split(".")[0] or eff_host
    sel_list = [dict(item) for item in selection]
    sel_summary = format_selection_summary(sel_list)
    short_design = design_or_cellview or "CIW"
    if ":" in short_design:
        parts = short_design.split(":")
        if len(parts) >= 3:
            short_design = parts[1] if parts[2].lower() == "schematic" else f"{parts[1]}:{parts[2]}"
    eff_eda = (eda or "virtuoso").strip().lower()
    prefix = "Maestro" if eff_eda == "maestro" else "Virtuoso"
    label = build_context_label(
        prefix,
        short_design,
        selection_summary=sel_summary,
        host=short_host,
    )
    markdown = format_markdown_link(cid, label)
    payload: dict[str, Any] = {
        "schema": CONTEXT_REF_SCHEMA,
        "id": cid,
        "uri": f"eda://c/{cid}",
        "label": label,
        "markdown": markdown,
        "eda": eff_eda,
        "eda_version": eda_version,
        "hostname": eff_host,
        "captured_at": captured_at or utc_now(),
        "scope": scope,
        "workspace_or_project": workspace_or_project,
        "design_or_cellview": design_or_cellview,
        "editor": editor,
        "session": dict(session or {}),
        "selection": sel_list,
        "branch_items": [str(x) for x in branch_items],
        "bbox_uu": list(bbox_uu) if bbox_uu is not None else None,
        "revision": dict(revision) if revision is not None else None,
    }
    return validate_context_ref(payload)


def _is_same_host(record_hostname: Any) -> bool:
    if not isinstance(record_hostname, str) or not record_hostname.strip():
        return True
    rec = record_hostname.strip().lower()
    if rec in {"localhost", "127.0.0.1", "::1"}:
        return True
    local_full = (socket.gethostname() or "").strip().lower()
    if not local_full:
        return True
    if rec == local_full:
        return True
    if "." in rec and "." in local_full:
        return False
    return rec.split(".")[0] == local_full.split(".")[0]


def _resolve_dir_primary_file(directory: Path) -> Path | None:
    for oa_file in ("sch.oa", "layout.oa", "symbol.oa", "maestro.sdb"):
        candidate = directory / oa_file
        if candidate.is_file():
            return candidate
    for ext_pat in ("*.oa", "*.sdb"):
        matched = sorted(directory.glob(ext_pat))
        if matched and matched[0].is_file():
            return matched[0]
    return None


def _compare_mtime(target: Path, recorded_ns: int) -> dict[str, Any] | None:
    try:
        cur_ns = target.stat().st_mtime_ns
    except OSError:
        return None
    # SKILL fileTimeModified() only has 1-second resolution (recorded as sec * 1e9).
    # Avoid false stale positives when OS filesystems carry sub-second nanoseconds.
    if recorded_ns % 1_000_000_000 == 0:
        is_stale = (cur_ns // 1_000_000_000) != (recorded_ns // 1_000_000_000)
    else:
        is_stale = cur_ns != recorded_ns
    return {
        "stale": is_stale,
        "reason": "mtime_changed" if is_stale else None,
        "recorded_mtime_ns": recorded_ns,
        "current_mtime_ns": cur_ns,
        "checked_path": str(target),
    }


def check_context_staleness(record: Mapping[str, Any]) -> dict[str, Any]:
    """Check whether disk artifact mtime changed or disappeared since capture (disk-only)."""
    revision = record.get("revision")
    if not isinstance(revision, Mapping):
        return {"stale": False, "reason": None, "recorded_mtime_ns": None, "current_mtime_ns": None}
    recorded_raw = revision.get("stat_mtime_ns")
    if recorded_raw is None:
        recorded_raw = revision.get("mtime_ns")
    if recorded_raw is None:
        return {"stale": False, "reason": None, "recorded_mtime_ns": None, "current_mtime_ns": None}
    try:
        recorded_ns = int(recorded_raw)
    except (TypeError, ValueError):
        return {"stale": False, "reason": None, "recorded_mtime_ns": None, "current_mtime_ns": None}

    path_is_dir = bool(revision.get("path_is_dir"))
    raw_rev_path = revision.get("path")
    rev_path_obj = (
        Path(raw_rev_path.strip())
        if isinstance(raw_rev_path, str) and raw_rev_path.strip()
        else None
    )
    explicit_paths: list[Path] = []
    for raw in (revision.get("path"), revision.get("file")):
        if isinstance(raw, str) and raw.strip():
            explicit_paths.append(Path(raw.strip()))

    if explicit_paths:
        for candidate in explicit_paths:
            if path_is_dir and rev_path_obj is not None and candidate == rev_path_obj:
                if candidate.is_dir():
                    compared = _compare_mtime(candidate, recorded_ns)
                    if compared is not None:
                        return compared
                continue
            target = candidate
            if target.is_dir():
                resolved = _resolve_dir_primary_file(target)
                if resolved is None:
                    continue
                target = resolved
            if target.is_file():
                compared = _compare_mtime(target, recorded_ns)
                if compared is not None:
                    return compared
        if _is_same_host(record.get("hostname")):
            return {
                "stale": True,
                "reason": "target_path_missing",
                "recorded_mtime_ns": recorded_ns,
                "current_mtime_ns": None,
                "checked_path": str(explicit_paths[0]),
            }
        return {
            "stale": False,
            "reason": "target_path_unavailable",
            "recorded_mtime_ns": recorded_ns,
            "current_mtime_ns": None,
        }

    # Pathless / legacy records (e.g. CIW/ViVA or older records carrying only workspace_or_project).
    raw_ws = record.get("workspace_or_project")
    if isinstance(raw_ws, str) and raw_ws.strip():
        target = Path(raw_ws.strip())
        if target.is_dir():
            resolved = _resolve_dir_primary_file(target)
            if resolved is not None:
                target = resolved
        if target.is_file():
            compared = _compare_mtime(target, recorded_ns)
            if compared is not None:
                return compared

    return {
        "stale": False,
        "reason": "target_path_unavailable",
        "recorded_mtime_ns": recorded_ns,
        "current_mtime_ns": None,
    }


def persist_context_ref(record: Mapping[str, Any], directory: Path | None = None) -> Path:
    """Validate and atomically write ``<id>.json`` with ``0o600`` and bounded 200-item ring."""
    normalized = validate_context_ref(record)
    cid = normalized["id"]
    root = Path(directory) if directory is not None else contexts_dir(ensure=True)
    root.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        with suppress(OSError):
            os.chmod(root, 0o700)
    final_path = root / f"{cid}.json"
    tmp_path = root / f"{cid}.json.tmp.{os.getpid()}"
    encoded = json.dumps(normalized, ensure_ascii=False, indent=2) + "\n"
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
        if os.name != "nt":
            with suppress(OSError):
                os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, final_path)
    finally:
        if tmp_path.exists():
            with suppress(OSError):
                tmp_path.unlink()
    _lazy_prune_contexts(root)
    return final_path


def _lazy_prune_contexts(root: Path) -> None:
    files = list(root.glob("*.json"))
    if len(files) <= RING_PRUNE_THRESHOLD:
        return
    scored: list[tuple[int, str, Path]] = []
    for path in files:
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            continue
        scored.append((mtime_ns, path.name, path))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    for _, _, stale in scored[RING_KEEP:]:
        with suppress(OSError):
            stale.unlink()


def read_context_ref(ref_or_id: str, directory: Path | None = None) -> dict[str, Any] | None:
    """Read one ``eda.context-ref/v1`` JSON file directly from disk."""
    cid = extract_context_id(ref_or_id)
    if not cid:
        return None
    root = Path(directory) if directory is not None else contexts_dir(ensure=False)
    path = root / f"{cid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != CONTEXT_REF_SCHEMA:
        return None
    try:
        return validate_context_ref(data)
    except Exception:
        return None


def _context_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    selection = record.get("selection")
    return {
        "id": record.get("id"),
        "uri": record.get("uri"),
        "label": record.get("label"),
        "markdown": record.get("markdown"),
        "eda": record.get("eda"),
        "eda_version": record.get("eda_version"),
        "hostname": record.get("hostname"),
        "captured_at": record.get("captured_at"),
        "scope": record.get("scope"),
        "workspace_or_project": record.get("workspace_or_project"),
        "design_or_cellview": record.get("design_or_cellview"),
        "editor": record.get("editor"),
        "selection_count": len(selection) if isinstance(selection, list) else 0,
        "session": record.get("session"),
    }


def list_context_refs(*, limit: int = 20, directory: Path | None = None) -> dict[str, Any]:
    """List persisted ``eda.context-ref/v1`` records newest-first directly from disk (<5 ms)."""
    bounded = max(1, min(RING_KEEP, int(limit)))
    root = Path(directory) if directory is not None else contexts_dir(ensure=False)
    if not root.is_dir():
        return {"contexts": [], "latest_id": None}
    records: list[tuple[str, int, dict[str, Any]]] = []
    for path in root.glob("*.json"):
        try:
            st = path.stat()
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("schema") != CONTEXT_REF_SCHEMA:
            continue
        with suppress(Exception):
            normalized = validate_context_ref(data)
            records.append((str(normalized.get("captured_at") or ""), st.st_mtime_ns, normalized))
    records.sort(key=lambda item: (item[0], item[1]), reverse=True)
    summaries = [_context_summary(item[2]) for item in records[:bounded]]
    latest_id = str(summaries[0]["id"]) if summaries and summaries[0].get("id") else None
    return {"contexts": summaries, "latest_id": latest_id}


def get_context_refs(ids: Sequence[str], directory: Path | None = None) -> dict[str, Any]:
    """Resolve one or more persisted ``eda.context-ref/v1`` records directly from disk (<5 ms)."""
    found: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for raw in ids:
        cid = extract_context_id(urllib.parse.unquote(str(raw or "")))
        if not cid:
            missing.append(str(raw))
            continue
        record = read_context_ref(cid, directory=directory)
        if record is None:
            if cid not in missing:
                missing.append(cid)
        else:
            staleness = check_context_staleness(record)
            if staleness["stale"]:
                record = dict(record)
                record["stale_context"] = True
                record["staleness"] = staleness
            found[cid] = record
    return {"contexts": found, "missing": missing}
