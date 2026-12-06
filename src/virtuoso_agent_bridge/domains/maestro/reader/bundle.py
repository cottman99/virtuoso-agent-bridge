"""Local pure-stdlib Maestro bundle collector (``Path.stat()`` / ``shutil.copy2``)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any


def collect_maestro_bundle(
    maestro_dir: str | Path,
    dest_dir: str | Path,
    *,
    include_patterns: tuple[str, ...] = (
        "*.sdb",
        "active.state",
        "*.ocn",
        "*.cdsenv",
        "documents/*",
    ),
) -> dict[str, Any]:
    """Copy lightweight Maestro setup metadata files into ``dest_dir`` safely on local disk."""
    src = Path(maestro_dir).expanduser().resolve()
    dst = Path(dest_dir).expanduser().resolve()
    dst.mkdir(parents=True, exist_ok=True)
    if not src.is_dir():
        return {"ok": False, "source": str(src), "dest": str(dst), "files": []}

    copied: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for pattern in include_patterns:
        for item in sorted(src.glob(pattern)):
            if not item.is_file() or item in seen:
                continue
            seen.add(item)
            rel = item.relative_to(src)
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            st = target.stat()
            copied.append(
                {
                    "relative_path": rel.as_posix(),
                    "size_bytes": st.st_size,
                    "mtime_ns": st.st_mtime_ns,
                }
            )
    return {
        "ok": True,
        "source": str(src),
        "dest": str(dst),
        "files": copied,
    }
