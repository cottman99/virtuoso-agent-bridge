"""Pure-stdlib Spectre & OCEAN runner powered by ``eda_bridge_runtime.kernel.run_owned_process``."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from eda_bridge_runtime.kernel import check_cancellation, emit_progress, run_owned_process

from ..discovery import discover_ocean_binary, discover_spectre_binary
from .parsers import parse_psf_dir


class SpectreRunner:
    """Execute Spectre simulations cleanly under owned process-group management."""

    def __init__(self, spectre_bin: str | Path | None = None) -> None:
        self.spectre_bin = Path(spectre_bin) if spectre_bin else discover_spectre_binary()

    def ensure_binary(self) -> Path:
        if self.spectre_bin is None or not self.spectre_bin.is_file():
            found = discover_spectre_binary()
            if found is None or not found.is_file():
                raise FileNotFoundError(
                    "Cadence Spectre executable not found; set SPECTRE_BIN or SPECTRE_HOME."
                )
            self.spectre_bin = found
        return self.spectre_bin

    def run(
        self,
        netlist_path: str | Path,
        *,
        work_dir: str | Path | None = None,
        raw_dir: str | Path | None = None,
        log_file: str | Path | None = None,
        output_format: str = "psfascii",
        extra_args: Sequence[str] = (),
        timeout_seconds: float = 1800.0,
        stall_timeout_seconds: float | None = 900.0,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Run ``spectre`` with process-group isolation, stall detection, and ASCII PSF parsing."""
        check_cancellation()
        exe = self.ensure_binary()
        netlist = Path(netlist_path).expanduser().resolve()
        if not netlist.is_file():
            raise FileNotFoundError(f"Spectre netlist does not exist: {netlist}")

        cwd = Path(work_dir).expanduser().resolve() if work_dir else netlist.parent
        cwd.mkdir(parents=True, exist_ok=True)
        psf_out = Path(raw_dir).expanduser().resolve() if raw_dir else (cwd / "psf")
        psf_out.mkdir(parents=True, exist_ok=True)
        log_path = Path(log_file).expanduser().resolve() if log_file else (cwd / "spectre.log")

        cmd = [
            str(exe),
            "-64",
            netlist.name if netlist.parent == cwd else str(netlist),
            "-raw",
            str(psf_out),
            "+log",
            str(log_path),
            "-format",
            output_format,
            *list(extra_args),
        ]

        cb = progress_callback or emit_progress
        cb({"phase": "spectre_start", "netlist": str(netlist), "psf_dir": str(psf_out)})
        proc = run_owned_process(
            cmd,
            cwd=cwd,
            env=env,
            timeout=timeout_seconds,
            stall_timeout=stall_timeout_seconds,
            grace_seconds=3.0,
            progress_callback=cb,
            progress_interval_seconds=0.5,
            watch_paths=[log_path, psf_out, cwd],
            kill_tree=True,
        )
        parsed = parse_psf_dir(psf_out, log_path=log_path)
        return {
            "returncode": proc.returncode,
            "netlist": str(netlist),
            "work_dir": str(cwd),
            "raw_dir": str(psf_out),
            "log_file": str(log_path),
            "stdout": proc.stdout or "",
            "stderr": proc.stderr or "",
            "psf": parsed,
        }


def run_spectre_netlist(
    netlist_path: str | Path,
    *,
    work_dir: str | Path | None = None,
    spectre_bin: str | Path | None = None,
    timeout_seconds: float = 1800.0,
    stall_timeout_seconds: float | None = 900.0,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Convenience helper staging/executing one netlist with :class:`SpectreRunner`."""
    return SpectreRunner(spectre_bin).run(
        netlist_path,
        work_dir=work_dir,
        timeout_seconds=timeout_seconds,
        stall_timeout_seconds=stall_timeout_seconds,
        progress_callback=progress_callback,
    )


def run_ocean_script(
    script_path: str | Path,
    *,
    work_dir: str | Path | None = None,
    ocean_bin: str | Path | None = None,
    timeout_seconds: float = 1800.0,
    stall_timeout_seconds: float | None = 900.0,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute ``ocean -nograph -restore <script>`` via :func:`run_owned_process`."""
    check_cancellation()
    exe = Path(ocean_bin) if ocean_bin else discover_ocean_binary()
    if exe is None or not exe.is_file():
        which_ocn = shutil.which("ocean")
        if not which_ocn:
            raise FileNotFoundError("Cadence 'ocean' binary not found.")
        exe = Path(which_ocn)

    script = Path(script_path).expanduser().resolve()
    if not script.is_file():
        raise FileNotFoundError(f"OCEAN script does not exist: {script}")
    cwd = Path(work_dir).expanduser().resolve() if work_dir else script.parent
    cwd.mkdir(parents=True, exist_ok=True)
    log_path = cwd / "ocean.log"
    cb = progress_callback or emit_progress
    cb({"phase": "ocean_start", "script": str(script), "work_dir": str(cwd)})
    proc = run_owned_process(
        [str(exe), "-nograph", "-log", str(log_path), "-restore", str(script)],
        cwd=cwd,
        env=env,
        timeout=timeout_seconds,
        stall_timeout=stall_timeout_seconds,
        grace_seconds=3.0,
        progress_callback=cb,
        progress_interval_seconds=0.5,
        watch_paths=[log_path, cwd],
        kill_tree=True,
    )
    return {
        "returncode": proc.returncode,
        "script": str(script),
        "work_dir": str(cwd),
        "log_file": str(log_path),
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
    }
