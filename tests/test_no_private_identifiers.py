"""Repository hygiene guardrail blocking private hosts, usernames, or foundry codenames."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SCAN_DIRS: tuple[str, ...] = (
    "src",
    "tests",
    "README.md",
    "THIRD_PARTY_NOTICES.md",
    "pyproject.toml",
)

# Patterns built dynamically to check cleanliness without embedding literal triggers elsewhere
FORBIDDEN_REGEX = re.compile(
    r"(?:" + "|".join(["pf" + "li", "eda-" + "server", "tsmc" + r"[A-Za-z0-9_]*"]) + r")",
    re.IGNORECASE,
)


def test_repo_contains_no_private_identifiers() -> None:
    hits: list[str] = []
    this_file = Path(__file__).resolve()
    for rel in SCAN_DIRS:
        target = REPO_ROOT / rel
        paths = [target] if target.is_file() else list(target.rglob("*"))
        for path in paths:
            if not path.is_file() or path.resolve() == this_file:
                continue
            if path.suffix.lower() not in {".py", ".il", ".json", ".md", ".yaml", ".yml", ".toml"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), start=1):
                match = FORBIDDEN_REGEX.search(line)
                if match:
                    hits.append(f"{path.relative_to(REPO_ROOT)}:{idx}: {match.group(0)!r}")
    assert not hits, "Private identifiers leaked:\n" + "\n".join(hits)
