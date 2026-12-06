"""Pure-stdlib XML parser for Virtuoso Maestro ``maestro.sdb`` / ``active.state`` files.

Adapted from ``virtuoso_bridge.maestro.reader._parse_sdb``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ParsedSdb:
    """Structured summary decoded from ``maestro.sdb`` or ``active.state`` XML."""

    path: str
    tests: list[dict[str, Any]] = field(default_factory=list)
    corners: list[dict[str, Any]] = field(default_factory=list)
    global_vars: list[dict[str, Any]] = field(default_factory=list)
    outputs: list[dict[str, Any]] = field(default_factory=list)
    histories: list[dict[str, Any]] = field(default_factory=list)
    run_options: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "tests": self.tests,
            "corners": self.corners,
            "global_vars": self.global_vars,
            "outputs": self.outputs,
            "histories": self.histories,
            "run_options": self.run_options,
        }


def _node_value(elem: ET.Element, child_tag: str) -> str | None:
    child = elem.find(child_tag)
    if child is not None and child.text is not None:
        return child.text.strip()
    return None


def _is_enabled_elem(elem: ET.Element) -> bool:
    for key in ("enabled", "active"):
        attr = elem.get(key)
        if attr is not None:
            return attr.strip().lower() not in {"0", "false", "nil", "no"}
        val = _node_value(elem, key)
        if val is not None:
            return val.lower() not in {"0", "false", "nil", "no"}
    return True


def parse_maestro_sdb(sdb_path: str | Path) -> ParsedSdb:
    """Parse a Maestro ``maestro.sdb`` / ``active.state`` XML file without side effects."""
    path = Path(sdb_path)
    if path.is_dir():
        for cand in (path / "maestro.sdb", path / "active.state"):
            if cand.is_file():
                path = cand
                break
    text = path.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(text)

    # Locate active block if nested inside <setupdb>
    active = root.find(".//active")
    scope = active if active is not None else root

    tests: list[dict[str, Any]] = []
    for test_el in scope.findall("./tests/test"):
        name = test_el.get("name") or _node_value(test_el, "name") or (test_el.text or "").strip()
        design: dict[str, Any] = {}
        tb = test_el.find("tooloptions")
        if tb is not None:
            for opt in tb.findall("option"):
                oname = opt.get("name") or ""
                val = (opt.text or "").strip()
                if oname in {"lib", "cell", "view", "sim", "simulator"} and val:
                    design[oname] = val
        test_outputs: list[dict[str, Any]] = []
        for out_el in test_el.findall("./outputs/output"):
            out_name = out_el.get("name") or _node_value(out_el, "name") or ""
            expr = (
                _node_value(out_el, "evalType")
                or _node_value(out_el, "expression")
                or (out_el.text or "").strip()
            )
            if out_name:
                test_outputs.append(
                    {
                        "name": out_name,
                        "test": name,
                        "enabled": _is_enabled_elem(out_el),
                        "expression": expr,
                    }
                )
        tests.append(
            {
                "name": name,
                "enabled": _is_enabled_elem(test_el),
                "design": design,
                "outputs": test_outputs,
            }
        )

    corners: list[dict[str, Any]] = []
    for corner_el in scope.findall("./corners/corner"):
        cname = (
            corner_el.get("name")
            or _node_value(corner_el, "name")
            or (corner_el.text or "").strip()
        )
        cvars: dict[str, str] = {}
        for var_el in corner_el.findall("./vars/var"):
            vname = var_el.get("name") or _node_value(var_el, "name") or ""
            vval = _node_value(var_el, "value") or (var_el.text or "").strip()
            if vname:
                cvars[vname] = vval
        if cname:
            corners.append(
                {
                    "name": cname,
                    "enabled": _is_enabled_elem(corner_el),
                    "vars": cvars,
                }
            )

    global_vars: list[dict[str, Any]] = []
    for var_el in scope.findall("./vars/var"):
        vname = var_el.get("name") or _node_value(var_el, "name") or ""
        vval = _node_value(var_el, "value") or (var_el.text or "").strip()
        if vname:
            global_vars.append(
                {
                    "name": vname,
                    "value": vval,
                    "enabled": _is_enabled_elem(var_el),
                }
            )

    outputs: list[dict[str, Any]] = []
    for t in tests:
        outputs.extend(t.get("outputs", []))
    for out_el in scope.findall("./outputs/output"):
        oname = out_el.get("name") or _node_value(out_el, "name") or ""
        if oname:
            outputs.append(
                {
                    "name": oname,
                    "test": None,
                    "enabled": _is_enabled_elem(out_el),
                    "expression": (out_el.text or "").strip(),
                }
            )

    histories: list[dict[str, Any]] = []
    for hist_el in root.findall("./history/historyentry"):
        hname = hist_el.get("name") or _node_value(hist_el, "name") or (hist_el.text or "").strip()
        res_dir = _node_value(hist_el, "resultsdir") or hist_el.get("resultsdir") or ""
        if hname:
            histories.append({"name": hname, "results_dir": res_dir})

    run_options: dict[str, Any] = {}
    for opt in scope.findall("./runoptions/mode"):
        mname = opt.get("name")
        if mname:
            run_options[mname] = {"enabled": _is_enabled_elem(opt)}

    return ParsedSdb(
        path=str(path),
        tests=tests,
        corners=corners,
        global_vars=global_vars,
        outputs=outputs,
        histories=histories,
        run_options=run_options,
    )
