"""Static AST check verifying pure-stdlib core and KERNEL_MODULES boundary."""

from __future__ import annotations

import ast
from pathlib import Path

from eda_bridge_runtime.kernel import KERNEL_MODULES

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "virtuoso_agent_bridge"

FORBIDDEN_TOP_MODULES: frozenset[str] = frozenset(
    {
        "yaml",
        "pyyaml",
        "pydantic",
        "markdownify",
        "dotenv",
        "paramiko",
        "ramic_bridge",
        "bs4",
        "lxml",
    }
)

KERNEL_TOP_NAMES: frozenset[str] = {
    Path(rel).stem if rel != "__init__.py" else "__init__" for rel in KERNEL_MODULES
} | {"kernel"}


def test_no_forbidden_third_party_or_non_kernel_runtime_imports() -> None:
    violations: list[str] = []
    for py_file in sorted(SRC_ROOT.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in FORBIDDEN_TOP_MODULES:
                        violations.append(f"{py_file}: forbidden import {alias.name}")
                    if alias.name.startswith("eda_bridge_runtime."):
                        sub = alias.name.split(".")[1]
                        if sub not in KERNEL_TOP_NAMES:
                            violations.append(f"{py_file}: non-kernel import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in FORBIDDEN_TOP_MODULES:
                    violations.append(f"{py_file}: forbidden from-import {node.module}")
                if node.module.startswith("eda_bridge_runtime."):
                    sub = node.module.split(".")[1]
                    if sub not in KERNEL_TOP_NAMES:
                        violations.append(f"{py_file}: non-kernel from-import {node.module}")
    assert not violations, "\n".join(violations)


def test_python39_compatible_sidecar_and_transport_syntax() -> None:
    """Ensure UDS daemon & sidecar avoid Python 3.10+ runtime-only constructs."""
    sidecar_files = [
        SRC_ROOT / "skill_assets" / "virtuoso_agent_daemon.py",
        SRC_ROOT / "skill_assets" / "uds_sidecar.py",
        SRC_ROOT / "transport" / "unix_socket.py",
        SRC_ROOT / "clipboard.py",
    ]
    for path in sidecar_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        assert any(
            isinstance(n, ast.ImportFrom)
            and n.module == "__future__"
            and any(a.name == "annotations" for a in n.names)
            for n in tree.body
        ), f"{path} must enable from __future__ import annotations"
        for node in ast.walk(tree):
            # Avoid PEP 634 Match statement for Python 3.9 sidecar compatibility
            assert type(node).__name__ != "Match", f"{path} uses match/case"
            # Avoid X | Y runtime BinOp in isinstance(..., A | B)
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "isinstance"
                and len(node.args) >= 2
            ):
                assert not isinstance(node.args[1], ast.BinOp), (
                    f"{path} uses runtime | union in isinstance"
                )
