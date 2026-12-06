"""Pure-stdlib local Cadence IC, Spectre, OCEAN, and SKILL docs discovery."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import load_config

_VERSION_NUM_RE = re.compile(r"(\d+(?:\.\d+)*)")


@dataclass(frozen=True)
class CadenceInstallation:
    """One discovered Cadence IC installation directory."""

    root: Path
    version: str
    virtuoso_bin: Path | None
    ocean_bin: Path | None
    finder_dir: Path | None
    more_info_dir: Path | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "version": self.version,
            "virtuoso_bin": str(self.virtuoso_bin) if self.virtuoso_bin else None,
            "ocean_bin": str(self.ocean_bin) if self.ocean_bin else None,
            "finder_dir": str(self.finder_dir) if self.finder_dir else None,
            "more_info_dir": str(self.more_info_dir) if self.more_info_dir else None,
        }


def _version_sort_key(text: str) -> tuple[int, ...]:
    nums = [int(part) for match in _VERSION_NUM_RE.findall(text) for part in match.split(".")]
    return tuple(nums) if nums else (0,)


def _candidate_cadence_parents(extra_roots: Sequence[Path | str] = ()) -> list[Path]:
    candidates: list[Path] = []
    for item in extra_roots:
        if item:
            candidates.append(Path(item).expanduser())

    cfg = load_config()
    if cfg.get("virtuoso_home"):
        candidates.append(Path(str(cfg["virtuoso_home"])).expanduser())

    for env_key in ("CDS_INST_DIR", "CDSHOME", "CADENCE_HOME", "CDS_ROOT", "CDS_HOME"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            candidates.append(Path(raw).expanduser())

    for binary in ("virtuoso", "ocean"):
        found = shutil.which(binary)
        if found:
            resolved = Path(found).resolve()
            # Typically <IC_ROOT>/tools/dfII/bin/virtuoso -> climb up to IC root
            for parent in resolved.parents:
                if (parent / "tools" / "dfII" / "bin" / "virtuoso").exists() or (
                    parent / "doc" / "finder" / "SKILL"
                ).exists():
                    candidates.append(parent)
                    break

    home_eda = Path.home() / "eda" / "cadence"
    common_bases = [
        home_eda,
        Path.home() / "cadence",
        Path("/opt/cadence"),
        Path("/tools/cadence"),
        Path("/usr/cadence"),
    ]
    for base in common_bases:
        if base.is_dir():
            candidates.append(base)
            try:
                for child in sorted(base.iterdir()):
                    if child.is_dir():
                        candidates.append(child)
            except OSError:
                continue

    deduped: list[Path] = []
    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key not in seen:
            seen.add(key)
            deduped.append(cand)
    return deduped


def _probe_ic_root(candidate: Path) -> CadenceInstallation | None:
    if not candidate.is_dir():
        return None
    if "spectre" in candidate.name.lower():
        return None
    virtuoso_bin = None
    for rel in (
        Path("tools/dfII/bin/virtuoso"),
        Path("tools.lnx86/dfII/bin/virtuoso"),
        Path("bin/virtuoso"),
    ):
        probe = candidate / rel
        if probe.is_file():
            virtuoso_bin = probe
            break

    ocean_bin = None
    for rel in (
        Path("tools/dfII/bin/ocean"),
        Path("tools.lnx86/dfII/bin/ocean"),
        Path("bin/ocean"),
    ):
        probe = candidate / rel
        if probe.is_file():
            ocean_bin = probe
            break

    finder_dir = None
    for rel in (
        Path("doc/finder/SKILL"),
        Path("tools/dfII/etc/finder/SKILL"),
    ):
        probe = candidate / rel
        if probe.is_dir():
            finder_dir = probe
            break

    more_info_dir = candidate / "doc" / "api_more_info"
    if not more_info_dir.is_dir():
        more_info_dir = None

    if virtuoso_bin is None and ocean_bin is None and finder_dir is None:
        return None

    return CadenceInstallation(
        root=candidate,
        version=candidate.name,
        virtuoso_bin=virtuoso_bin,
        ocean_bin=ocean_bin,
        finder_dir=finder_dir,
        more_info_dir=more_info_dir,
    )


def discover_ic_installations(
    extra_roots: Iterable[Path | str] = (),
) -> list[CadenceInstallation]:
    """Discover local Cadence IC installations sorted newest-first."""
    found: list[CadenceInstallation] = []
    seen_roots: set[str] = set()
    for cand in _candidate_cadence_parents(list(extra_roots)):
        inst = _probe_ic_root(cand)
        if inst is None:
            continue
        key = str(inst.root.resolve()) if inst.root.exists() else str(inst.root)
        if key in seen_roots:
            continue
        seen_roots.add(key)
        found.append(inst)
    found.sort(key=lambda item: (_version_sort_key(item.version), item.version), reverse=True)
    return found


def discover_docs_roots(
    explicit_root: str | Path | None = None,
    *,
    extra_roots: Iterable[Path | str] = (),
) -> tuple[Path | None, Path | None]:
    """Return ``(finder_dir, more_info_dir)`` for local SKILL documentation."""
    if explicit_root:
        cand = Path(explicit_root).expanduser()
        if cand.is_dir():
            if cand.name.upper() == "SKILL" and (cand.parent / "api_more_info").is_dir():
                return cand, cand.parent / "api_more_info"
            if (cand / "doc" / "finder" / "SKILL").is_dir():
                mi = cand / "doc" / "api_more_info"
                return cand / "doc" / "finder" / "SKILL", mi if mi.is_dir() else None
            if (cand / "finder" / "SKILL").is_dir():
                mi = cand / "api_more_info"
                return cand / "finder" / "SKILL", mi if mi.is_dir() else None
            if cand.parent.parent.is_dir() and (cand.parent.parent / "api_more_info").is_dir():
                return cand, cand.parent.parent / "api_more_info"
            return cand, None

    cfg = load_config()
    if cfg.get("docs_root"):
        finder, mi = discover_docs_roots(str(cfg["docs_root"]))
        if finder is not None:
            return finder, mi

    for env_key in ("VIRTUOSO_DOCS_ROOT", "SKILL_FINDER_ROOT"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            finder, mi = discover_docs_roots(raw)
            if finder is not None:
                return finder, mi

    for inst in discover_ic_installations(extra_roots=extra_roots):
        if inst.finder_dir is not None:
            return inst.finder_dir, inst.more_info_dir
    return None, None


def discover_spectre_binary(explicit_path: str | Path | None = None) -> Path | None:
    """Locate local ``spectre`` executable from explicit path, config, env, or standard roots."""
    if explicit_path:
        cand = Path(explicit_path).expanduser()
        if cand.is_file():
            return cand

    for key in ("SPECTRE_BIN",):
        raw = os.environ.get(key, "").strip()
        if raw and Path(raw).expanduser().is_file():
            return Path(raw).expanduser()

    cfg = load_config()
    spectre_home = cfg.get("spectre_home") or os.environ.get("SPECTRE_HOME", "").strip()
    if spectre_home:
        home_path = Path(str(spectre_home)).expanduser()
        for rel in (
            Path("bin/spectre"),
            Path("tools/bin/spectre"),
            Path("tools.lnx86/bin/spectre"),
        ):
            probe = home_path / rel
            if probe.is_file():
                return probe

    which_spectre = shutil.which("spectre")
    if which_spectre:
        return Path(which_spectre)

    bases = [
        Path.home() / "eda" / "cadence",
        Path("/opt/cadence"),
        Path("/tools/cadence"),
        Path("/usr/cadence"),
    ]
    candidates: list[Path] = []
    for base in bases:
        if not base.is_dir():
            continue
        try:
            for child in base.iterdir():
                if not child.is_dir() or "spectre" not in child.name.lower():
                    continue
                for rel in (
                    Path("bin/spectre"),
                    Path("tools/bin/spectre"),
                    Path("tools.lnx86/bin/spectre"),
                ):
                    probe = child / rel
                    if probe.is_file():
                        candidates.append(probe)
        except OSError:
            continue

    candidates.sort(key=lambda p: _version_sort_key(str(p)), reverse=True)
    return candidates[0] if candidates else None


def discover_ocean_binary(explicit_path: str | Path | None = None) -> Path | None:
    """Locate local ``ocean`` executable."""
    if explicit_path:
        cand = Path(explicit_path).expanduser()
        if cand.is_file():
            return cand
    which_ocean = shutil.which("ocean")
    if which_ocean:
        return Path(which_ocean)
    for inst in discover_ic_installations():
        if inst.ocean_bin is not None:
            return inst.ocean_bin
    return None
