"""Pure-stdlib parsers for Spectre ASCII PSF waveforms/operating points and simulation logs.

Adapted from ``virtuoso_bridge.spectre.parsers`` in ``Arcadia-1/virtuoso-bridge-lite``
(MIT License); replaces Pydantic models with standard library ``dataclasses``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_QUOTED_PAIR_RE = re.compile(r'^"([^"]+)"\s+"([^"]+)"(?:\s+(.*))?$')
_VALUE_COMPLEX_RE = re.compile(
    r'^"([^"]+)"\s+\(\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s+'
    r"([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*\)"
)
_VALUE_REAL_RE = re.compile(r'^"([^"]+)"\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)(?:\s|$)')
_LOG_ERROR_RE = re.compile(r"^\s*ERROR\s+\([^)]+\):\s*(.*)$")
_LOG_WARN_RE = re.compile(r"^\s*WARNING\s+\([^)]+\):\s*(.*)$")


@dataclass(frozen=True)
class PsfSignal:
    """One parsed scalar or swept trace from a Spectre PSF ASCII file."""

    name: str
    signal_type: str = ""
    values: list[float] = field(default_factory=list)
    imag_values: list[float] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "type": self.signal_type,
            "count": len(self.values),
        }
        if self.values:
            finite = [v for v in self.values if math.isfinite(v)]
            out["initial"] = self.values[0]
            out["final"] = self.values[-1]
            if finite:
                out["min"] = min(finite)
                out["max"] = max(finite)
        if self.imag_values:
            out["complex"] = True
            out["imag_initial"] = self.imag_values[0]
            out["imag_final"] = self.imag_values[-1]
        return out


@dataclass(frozen=True)
class SimulationResult:
    """Structured simulation result decoded from Spectre PSF directory & log."""

    analysis: str
    psf_file: str | None = None
    sweep_name: str | None = None
    sweep_values: list[float] = field(default_factory=list)
    signals: dict[str, PsfSignal] = field(default_factory=dict)
    operating_point: dict[str, float] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self, *, max_points: int = 200) -> dict[str, Any]:
        sig_dict: dict[str, Any] = {}
        for name, sig in self.signals.items():
            entry = sig.summary()
            if len(sig.values) <= max_points:
                entry["values"] = sig.values
                if sig.imag_values:
                    entry["imag_values"] = sig.imag_values
            else:
                step = max(1, len(sig.values) // max_points)
                entry["values_sampled"] = sig.values[::step][:max_points]
            sig_dict[name] = entry
        sweep_out = (
            self.sweep_values
            if len(self.sweep_values) <= max_points
            else self.sweep_values[:: max(1, len(self.sweep_values) // max_points)][:max_points]
        )
        return {
            "analysis": self.analysis,
            "psf_file": self.psf_file,
            "sweep_name": self.sweep_name,
            "point_count": len(self.sweep_values),
            "sweep_values": sweep_out,
            "signals": sig_dict,
            "operating_point": self.operating_point,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def parse_psf_ascii(psf_path: str | Path, *, analysis_name: str | None = None) -> SimulationResult:
    """Parse one Spectre ASCII PSF file (scalar DC OP, transient, DC sweep, AC)."""
    path = Path(psf_path)
    text = path.read_text(encoding="utf-8", errors="replace")
    analysis = analysis_name or path.stem
    section = ""
    sweep_names: list[str] = []
    trace_types: dict[str, str] = {}
    sweep_vals: list[float] = []
    sig_real: dict[str, list[float]] = {}
    sig_imag: dict[str, list[float]] = {}
    scalar_vals: dict[str, float] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line in {"HEADER", "TYPE", "SWEEP", "TRACE", "VALUE", "END"}:
            section = line
            continue

        if section == "SWEEP":
            m = _QUOTED_PAIR_RE.match(line)
            if m:
                sweep_names.append(m.group(1))
        elif section == "TRACE":
            m = _QUOTED_PAIR_RE.match(line)
            if m:
                trace_types[m.group(1)] = m.group(2)
        elif section == "VALUE":
            mc = _VALUE_COMPLEX_RE.match(line)
            if mc:
                name = mc.group(1)
                rval = float(mc.group(2))
                ival = float(mc.group(3))
                if name in sweep_names:
                    sweep_vals.append(rval)
                else:
                    sig_real.setdefault(name, []).append(rval)
                    sig_imag.setdefault(name, []).append(ival)
                continue
            mr = _VALUE_REAL_RE.match(line)
            if mr:
                name = mr.group(1)
                val = float(mr.group(2))
                if name in sweep_names:
                    sweep_vals.append(val)
                else:
                    sig_real.setdefault(name, []).append(val)
                    scalar_vals[name] = val

    signals: dict[str, PsfSignal] = {}
    for name, vals in sig_real.items():
        signals[name] = PsfSignal(
            name=name,
            signal_type=trace_types.get(name, ""),
            values=vals,
            imag_values=sig_imag.get(name, []),
        )

    op = {} if sweep_vals else scalar_vals
    return SimulationResult(
        analysis=analysis,
        psf_file=str(path),
        sweep_name=sweep_names[0] if sweep_names else None,
        sweep_values=sweep_vals,
        signals=signals,
        operating_point=op,
    )


def parse_spectre_log(log_path: str | Path) -> dict[str, Any]:
    """Extract error/warning counts and diagnostic lines from a Spectre log file."""
    path = Path(log_path)
    if not path.is_file():
        return {"errors": [], "warnings": []}
    errors: list[str] = []
    warnings: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        em = _LOG_ERROR_RE.match(line)
        if em:
            errors.append(em.group(1).strip())
            continue
        wm = _LOG_WARN_RE.match(line)
        if wm:
            warnings.append(wm.group(1).strip())
    return {"errors": errors, "warnings": warnings}


def _looks_ascii_psf(path: Path) -> bool:
    try:
        head = path.read_bytes()[:256]
    except OSError:
        return False
    return b"HEADER" in head and b"\x00" not in head[:64]


def parse_psf_dir(
    psf_dir: str | Path,
    *,
    log_path: str | Path | None = None,
    candidate_names: Sequence[str] = (".tran", ".dc", ".ac", ".sp", ".stb", ".noise"),
) -> dict[str, Any]:
    """Parse all readable ASCII PSF analysis files inside ``psf_dir`` plus optional Spectre log."""
    root = Path(psf_dir)
    analyses: dict[str, Any] = {}
    if root.is_dir():
        for item in sorted(root.iterdir()):
            if not item.is_file():
                continue
            name_low = item.name.lower()
            if name_low in {"log", "runobjfile", "artistlog"}:
                continue
            if not any(suffix in name_low for suffix in candidate_names) and "." not in name_low:
                continue
            if _looks_ascii_psf(item):
                res = parse_psf_ascii(item)
                analyses[item.name] = res.to_dict()

    log_info = parse_spectre_log(log_path) if log_path else {"errors": [], "warnings": []}
    return {
        "psf_dir": str(root),
        "analyses": analyses,
        "analysis_count": len(analyses),
        "errors": log_info["errors"],
        "warnings": log_info["warnings"],
    }
