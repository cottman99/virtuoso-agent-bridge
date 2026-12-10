"""Pure-stdlib local Cadence Finder (``.fnd``), TGF manual map, and HTML->Markdown backend.

Adapted from ``virtuoso_bridge.skill_finder`` and ``virtuoso_bridge.docs_search`` in
``Arcadia-1/virtuoso-bridge-lite`` (MIT License); delegates HTML conversion cleanly to
:func:`eda_bridge_runtime.kernel.html_to_markdown` with SQLite indexing.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eda_bridge_runtime.kernel import html_to_markdown

from .discovery import discover_docs_roots
from .paths import docs_cache_dir

_FND_ENTRY_RE = re.compile(
    r'\(\s*"((?:[^"\\]+|\\.)*)"\s+"((?:[^"\\]+|\\.)*)"\s+"((?:[^"\\]+|\\.)*)"',
    re.DOTALL,
)


@dataclass(frozen=True)
class FinderSymbol:
    symbol: str
    signature: str
    summary: str
    category: str
    fnd_path: str
    manual_rel_path: str | None = None
    manual_abs_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "signature": self.signature,
            "summary": self.summary,
            "category": self.category,
            "path": self.fnd_path,
            "manual_path": self.manual_abs_path,
            "manual_rel_path": self.manual_rel_path,
        }


def _unescape_fnd(raw: str) -> str:
    if "\\" not in raw:
        return raw.strip()
    return (
        raw.replace('\\"', '"')
        .replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\r", "\r")
        .replace("\\\\", "\\")
        .strip()
    )


def _iter_fnd_entries(fnd_path: Path, docs_root: Path) -> list[tuple[str, str, str, str, str]]:
    """Fast C-regex extractor for ``(symbol signature summary)`` entries in ``.fnd`` files."""
    try:
        raw = fnd_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    category = fnd_path.parent.name if fnd_path.parent != docs_root else "SKILL"
    fnd_str = str(fnd_path)
    entries: list[tuple[str, str, str, str, str]] = []
    for m in _FND_ENTRY_RE.finditer(raw):
        sym = _unescape_fnd(m.group(1))
        if not sym:
            continue
        sig = _unescape_fnd(m.group(2))
        summary = _unescape_fnd(m.group(3))
        entries.append((sym, sig, summary, category, fnd_str))
    return entries


def _load_tgf_map(more_info_dir: Path | None) -> dict[str, str]:
    """Load symbol -> relative manual HTML path mappings from ``api_more_info/*.tgf``."""
    mapping: dict[str, str] = {}
    if more_info_dir is None or not more_info_dir.is_dir():
        return mapping
    for tgf_file in sorted(more_info_dir.glob("*.tgf")):
        try:
            lines = tgf_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            sym = parts[0].strip()
            rel = parts[1].strip()
            if sym and rel and ".htm" in rel.lower():
                mapping.setdefault(sym, rel)
    return mapping


def _resolve_manual_path(docs_root: Path, rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    clean = rel_path.split("#", 1)[0].lstrip("/")
    # docs_root is typically <IC>/doc/finder/SKILL -> doc base is docs_root.parent.parent
    for base in (docs_root.parent.parent, docs_root.parent, docs_root):
        cand = base / clean
        if cand.is_file():
            return str(cand)
    return None


def _compute_corpus_stamp(
    docs_root: Path, more_info_dir: Path | None, *, fnd_files: list[Path] | None = None
) -> str:
    if fnd_files is None:
        fnd_files = sorted(docs_root.rglob("*.fnd"))
    max_mtime = 0
    for fnd in fnd_files:
        with suppress(OSError):
            mt = fnd.stat().st_mtime_ns
            if mt > max_mtime:
                max_mtime = mt
    mi_mtime = 0
    if more_info_dir and more_info_dir.is_dir():
        for tgf in sorted(more_info_dir.glob("*.tgf")):
            with suppress(OSError):
                mt = tgf.stat().st_mtime_ns
                if mt > mi_mtime:
                    mi_mtime = mt
    return f"{docs_root.resolve()}|{len(fnd_files)}|{max_mtime}|{mi_mtime}"


class VirtuosoDocsBackend:
    """Indexed SKILL documentation backend with SQLite cache + HTML->Markdown reader."""

    def __init__(self, cache_dir_path: Path | None = None) -> None:
        self._cache_dir = cache_dir_path
        # Reuse initialized indexes by canonical root, without retaining thread-bound connections.
        self._indexes: dict[Path, Path] = {}

    def _db_path_for(self, docs_root: Path) -> Path:
        base = self._cache_dir if self._cache_dir is not None else docs_cache_dir(ensure=True)
        base.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(str(docs_root.resolve()).encode("utf-8")).hexdigest()[:16]
        return base / f"skill_docs_{digest}.sqlite3"

    def _ensure_index(
        self,
        docs_root: Path,
        more_info_dir: Path | None,
        *,
        refresh: bool = False,
    ) -> sqlite3.Connection:
        """Reuse memory/disk index state; corpus changes require an explicit refresh."""
        docs_root = docs_root.resolve()
        db_path = self._indexes.get(docs_root)
        loaded = db_path is not None and db_path.is_file()
        if not loaded:
            db_path = self._db_path_for(docs_root)
        conn = sqlite3.connect(str(db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        if loaded and not refresh:
            return conn
        conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS symbols (
                symbol TEXT NOT NULL,
                symbol_low TEXT NOT NULL,
                signature TEXT NOT NULL,
                summary TEXT NOT NULL,
                category TEXT NOT NULL,
                fnd_path TEXT NOT NULL,
                manual_rel TEXT,
                manual_abs TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sym_low ON symbols(symbol_low)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cat ON symbols(category)")

        row = conn.execute("SELECT v FROM meta WHERE k = 'stamp'").fetchone()
        if row is not None and not refresh:
            self._indexes[docs_root] = db_path
            return conn

        fnd_files = sorted(docs_root.rglob("*.fnd"))
        stamp = _compute_corpus_stamp(docs_root, more_info_dir, fnd_files=fnd_files)
        tgf_map = _load_tgf_map(more_info_dir)
        records: list[tuple[str, str, str, str, str, str, str | None, str | None]] = []
        for fnd_path in fnd_files:
            for sym, sig, summary, category, fpath in _iter_fnd_entries(fnd_path, docs_root):
                rel = tgf_map.get(sym)
                abs_manual = _resolve_manual_path(docs_root, rel) if rel else None
                records.append((sym, sym.lower(), sig, summary, category, fpath, rel, abs_manual))

        with conn:
            conn.execute("DELETE FROM symbols")
            conn.executemany(
                "INSERT INTO symbols (symbol, symbol_low, signature, summary, category, "
                "fnd_path, manual_rel, manual_abs) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                records,
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (k, v) VALUES ('stamp', ?)",
                (stamp,),
            )
        self._indexes[docs_root] = db_path
        return conn

    def status(
        self,
        *,
        explicit_docs_root: str | Path | None = None,
        extra_roots: tuple[Path | str, ...] = (),
        refresh: bool = False,
    ) -> dict[str, Any]:
        docs_root, more_info_dir = discover_docs_roots(explicit_docs_root, extra_roots=extra_roots)
        if docs_root is None or not docs_root.is_dir():
            return {
                "ready": False,
                "docs_root": str(docs_root) if docs_root else None,
                "more_info_dir": str(more_info_dir) if more_info_dir else None,
                "doc_count": 0,
                "symbol_count": 0,
                "categories": [],
            }
        conn = self._ensure_index(docs_root, more_info_dir, refresh=refresh)
        try:
            # The stored stamp includes all Finder files, including empty ones.
            stamp = conn.execute("SELECT v FROM meta WHERE k = 'stamp'").fetchone()[0]
            doc_count = int(stamp.rsplit("|", 3)[1])
            sym_count = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            cats = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT category FROM symbols ORDER BY category"
                ).fetchall()
            ]
        finally:
            conn.close()
        return {
            "ready": doc_count > 0,
            "docs_root": str(docs_root),
            "more_info_dir": str(more_info_dir) if more_info_dir else None,
            "doc_count": doc_count,
            "symbol_count": int(sym_count),
            "categories": cats,
        }

    def query(
        self,
        query: str,
        *,
        limit: int = 10,
        category: str | None = None,
        explicit_docs_root: str | Path | None = None,
        extra_roots: tuple[Path | str, ...] = (),
        refresh: bool = False,
    ) -> dict[str, Any]:
        docs_root, more_info_dir = discover_docs_roots(explicit_docs_root, extra_roots=extra_roots)
        if docs_root is None or not docs_root.is_dir():
            return {"ready": False, "docs_root": None, "hits": []}
        q = (query or "").strip()
        q_low = q.lower()
        bounded = max(1, min(100, int(limit)))
        if not q:
            return {"ready": True, "docs_root": str(docs_root), "hits": []}

        conn = self._ensure_index(docs_root, more_info_dir, refresh=refresh)
        try:
            sql = (
                "SELECT symbol, symbol_low, signature, summary, category, fnd_path, "
                "manual_rel, manual_abs FROM symbols WHERE (symbol_low LIKE ? "
                "OR LOWER(signature) LIKE ? OR LOWER(summary) LIKE ?)"
            )
            like = f"%{q_low}%"
            params: list[Any] = [like, like, like]
            if category:
                sql += " AND LOWER(category) = ?"
                params.append(category.strip().lower())
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()

        scored: list[tuple[int, str, dict[str, Any]]] = []
        for row in rows:
            sym_low = row["symbol_low"]
            if sym_low == q_low:
                score = 0
            elif sym_low.startswith(q_low):
                score = 1
            elif q_low in sym_low:
                score = 2
            elif q_low in row["signature"].lower():
                score = 3
            else:
                score = 4
            hit = FinderSymbol(
                symbol=row["symbol"],
                signature=row["signature"],
                summary=row["summary"],
                category=row["category"],
                fnd_path=row["fnd_path"],
                manual_rel_path=row["manual_rel"],
                manual_abs_path=row["manual_abs"],
            ).to_dict()
            scored.append((score, sym_low, hit))

        scored.sort(key=lambda item: (item[0], item[1]))
        hits = [item[2] for item in scored[:bounded]]
        return {
            "ready": True,
            "docs_root": str(docs_root),
            "query": q,
            "total_matches": len(scored),
            "hits": hits,
        }

    def lookup_symbol(
        self,
        symbol: str,
        *,
        limit: int = 10,
        explicit_docs_root: str | Path | None = None,
        extra_roots: tuple[Path | str, ...] = (),
        refresh: bool = False,
    ) -> dict[str, Any]:
        res = self.query(
            symbol,
            limit=limit,
            explicit_docs_root=explicit_docs_root,
            extra_roots=extra_roots,
            refresh=refresh,
        )
        return {
            "ready": res["ready"],
            "docs_root": res["docs_root"],
            "symbol": symbol,
            "symbols": res["hits"],
        }

    def get_doc(
        self,
        path_or_topic: str,
        *,
        focus: str | None = None,
        max_chars: int = 8000,
        explicit_docs_root: str | Path | None = None,
        extra_roots: tuple[Path | str, ...] = (),
    ) -> dict[str, Any]:
        target = Path(path_or_topic)
        if not target.is_file():
            docs_root, _ = discover_docs_roots(explicit_docs_root, extra_roots=extra_roots)
            if docs_root is not None:
                for base in (docs_root, docs_root.parent, docs_root.parent.parent):
                    cand = base / path_or_topic
                    if cand.is_file():
                        target = cand
                        break
        if not target.is_file():
            raise FileNotFoundError(f"Documentation path does not exist: {path_or_topic}")

        raw_text = target.read_text(encoding="utf-8", errors="replace")
        suffix = target.suffix.lower()
        title: str | None = target.name
        if suffix in {".html", ".htm", ".xhtml"}:
            extracted_title, _heading, md = html_to_markdown(raw_text, skip_internal_links=False)
            if extracted_title:
                title = extracted_title
            text = md
        elif suffix == ".fnd":
            # Render readable SKILL Finder Markdown sections so focus slicing & agents read cleanly.
            docs_root = target.parent.parent if target.parent.parent.is_dir() else target.parent
            entries = _iter_fnd_entries(target, docs_root)
            if entries:
                lines = [f"# {target.stem}\n"]
                for sym, sig, summary, _cat, _fpath in entries:
                    lines.append(f"## {sym}\n\n```skill\n{sig}\n```\n\n{summary}\n")
                text = "\n".join(lines)
            else:
                text = raw_text
        else:
            text = raw_text

        bounded_max = max(500, min(65536, int(max_chars)))
        focus_term = (focus or "").strip()
        if focus_term:
            idx = text.lower().find(focus_term.lower())
            if idx != -1:
                start = max(0, idx - 400)
                end = min(len(text), start + bounded_max)
                excerpt = text[start:end]
                return {
                    "path": str(target),
                    "title": title,
                    "focus": focus_term,
                    "content": excerpt,
                    "truncated": end < len(text) or start > 0,
                    "total_chars": len(text),
                }

        truncated = len(text) > bounded_max
        return {
            "path": str(target),
            "title": title,
            "focus": focus_term or None,
            "content": text[:bounded_max],
            "truncated": truncated,
            "total_chars": len(text),
        }


def query_docs_default(
    query: str,
    *,
    limit: int = 10,
    explicit_docs_root: str | Path | None = None,
) -> dict[str, Any]:
    """Convenience one-shot docs query helper."""
    return VirtuosoDocsBackend().query(query, limit=limit, explicit_docs_root=explicit_docs_root)
