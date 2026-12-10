"""Finder index reuse and explicit refresh regression coverage."""

from pathlib import Path
from unittest.mock import patch

import pytest

from virtuoso_agent_bridge import docs_backend
from virtuoso_agent_bridge.docs_backend import VirtuosoDocsBackend


def write_symbol(root: Path, symbol: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{symbol}.fnd"
    path.write_text(f'("{symbol}" "{symbol}()" "Example API")', encoding="utf-8")
    return path


def test_hot_queries_and_disk_cache_skip_corpus_scan(tmp_path: Path) -> None:
    root = tmp_path / "docs"
    source = write_symbol(root, "dbExample")
    # Count empty Finder files too; counting distinct symbol paths would miss them.
    (root / "empty.fnd").touch()
    cache = tmp_path / "cache"
    backend = VirtuosoDocsBackend(cache_dir_path=cache)
    with patch.object(
        docs_backend, "_compute_corpus_stamp", wraps=docs_backend._compute_corpus_stamp
    ) as stamp:
        assert backend.query("dbExample", explicit_docs_root=root)["total_matches"] == 1
        assert stamp.call_count == 1

    with (
        patch.object(docs_backend, "_compute_corpus_stamp", side_effect=AssertionError("stamp")),
        patch.object(Path, "rglob", side_effect=AssertionError("directory scan")),
    ):
        for instance in (backend, VirtuosoDocsBackend(cache_dir_path=cache)):
            assert instance.query("dbExample", explicit_docs_root=root)["total_matches"] == 1
            assert len(instance.lookup_symbol("dbExample", explicit_docs_root=root)["symbols"]) == 1
            assert "dbExample" in instance.get_doc(str(source))["content"]
            status = instance.status(explicit_docs_root=root)
            assert status["doc_count"] == 2
            assert status["symbol_count"] == 1


@pytest.mark.parametrize("operation", ["status", "query", "lookup_symbol"])
def test_refresh_discovers_new_finder_files(tmp_path: Path, operation: str) -> None:
    root = tmp_path / "docs"
    write_symbol(root, "dbOriginal")
    backend = VirtuosoDocsBackend(cache_dir_path=tmp_path / "cache")
    backend.query("db", explicit_docs_root=root)
    write_symbol(root, "dbNew")
    assert backend.query("dbNew", explicit_docs_root=root)["hits"] == []

    original_rglob = Path.rglob
    with (
        patch.object(
            docs_backend, "_compute_corpus_stamp", wraps=docs_backend._compute_corpus_stamp
        ) as stamp,
        patch.object(Path, "rglob", autospec=True, side_effect=original_rglob) as scan,
    ):
        args = () if operation == "status" else ("dbNew",)
        getattr(backend, operation)(*args, explicit_docs_root=root, refresh=True)
        assert stamp.call_count == 1
        assert scan.call_count == 1

    assert backend.query("dbNew", explicit_docs_root=root)["total_matches"] == 1
    status = backend.status(explicit_docs_root=root)
    assert status["doc_count"] == status["symbol_count"] == 2


def test_status_build_scans_once_and_indexes_are_bound_to_root(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    write_symbol(first, "dbFirst")
    write_symbol(second, "dbSecond")
    backend = VirtuosoDocsBackend(cache_dir_path=tmp_path / "cache")
    original_rglob = Path.rglob
    with patch.object(Path, "rglob", autospec=True, side_effect=original_rglob) as scan:
        assert backend.status(explicit_docs_root=first)["symbol_count"] == 1
        assert scan.call_count == 1
    assert backend.query("dbSecond", explicit_docs_root=second)["total_matches"] == 1
    with patch.object(Path, "rglob", side_effect=AssertionError("directory scan")):
        assert backend.query("dbFirst", explicit_docs_root=first)["total_matches"] == 1
        assert backend.query("dbSecond", explicit_docs_root=first)["hits"] == []
        assert backend.query("dbFirst", explicit_docs_root=second)["hits"] == []
