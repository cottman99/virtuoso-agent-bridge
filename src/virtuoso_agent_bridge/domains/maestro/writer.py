"""Maestro SetupDB write helpers (vars, corners, params; explicit opt-in save).

Adapted from ``virtuoso_bridge.maestro.writer`` in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License).
"""

from __future__ import annotations

from typing import Any

from ...skill.codec import decode_skill_output
from ...skill.ops import q
from .._exec import eval_skill_or_raise


def set_global_variable(
    executor: Any,
    session_name: str,
    var_name: str,
    value: Any,
    *,
    save: bool = False,
) -> dict[str, Any]:
    """Create or update one Maestro global variable without implicit disk save."""
    save_expr = "axlSaveSetup(sdb)" if save else "nil"
    skill = (
        "let((sdb vh) "
        f"sdb = axlGetMainSetupDB({q(session_name)}) "
        'unless(sdb error("SetupDB not found")) '
        f"vh = axlPutVar(sdb {q(var_name)} {q(str(value))}) "
        f"{save_expr} "
        "list(nil 'ok (if vh t nil) 'modified maeIsSetupModified(?session "
        f"{q(session_name)})))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return {
        "session": session_name,
        "variable": var_name,
        "value": str(value),
        "saved": save,
        "raw": dec,
    }


def set_test_variable(
    executor: Any,
    session_name: str,
    test_name: str,
    var_name: str,
    value: Any,
    *,
    save: bool = False,
) -> dict[str, Any]:
    """Create or update a test-scoped design variable in Maestro SetupDB."""
    save_expr = "axlSaveSetup(sdb)" if save else "nil"
    skill = (
        "let((sdb ts vh) "
        f"sdb = axlGetMainSetupDB({q(session_name)}) "
        'unless(sdb error("SetupDB not found")) '
        f"ts = axlGetTest(sdb {q(test_name)}) "
        'unless(ts error("Test not found")) '
        f"vh = axlPutVar(ts {q(var_name)} {q(str(value))}) "
        f"{save_expr} "
        "list(nil 'ok (if vh t nil)))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return {
        "session": session_name,
        "test": test_name,
        "variable": var_name,
        "value": str(value),
        "saved": save,
        "raw": dec,
    }


def set_parameter_value(
    executor: Any,
    session_name: str,
    param_name: str,
    value: Any,
    *,
    save: bool = False,
) -> dict[str, Any]:
    """Update a Maestro parameterized design variable in SetupDB."""
    save_expr = "axlSaveSetup(sdb)" if save else "nil"
    skill = (
        "let((sdb ph) "
        f"sdb = axlGetMainSetupDB({q(session_name)}) "
        'unless(sdb error("SetupDB not found")) '
        f"ph = axlGetParameter(sdb {q(param_name)}) "
        "when(ph axlPutParameterValue(ph "
        f"{q(str(value))})) "
        f"{save_expr} "
        "list(nil 'ok (if ph t nil)))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return {
        "session": session_name,
        "parameter": param_name,
        "value": str(value),
        "saved": save,
        "raw": dec,
    }


def set_corner_enabled(
    executor: Any,
    session_name: str,
    corner_name: str,
    enabled: bool = True,
    *,
    save: bool = False,
) -> dict[str, Any]:
    """Enable or disable a Maestro corner handle cleanly."""
    save_expr = "axlSaveSetup(sdb)" if save else "nil"
    en_lit = "t" if enabled else "nil"
    skill = (
        "let((sdb ch ok) "
        f"sdb = axlGetMainSetupDB({q(session_name)}) "
        'unless(sdb error("SetupDB not found")) '
        f"ch = axlGetCorner(sdb {q(corner_name)}) "
        'unless(ch error("Corner not found")) '
        f"ok = axlSetEnabled(ch {en_lit}) "
        f"{save_expr} "
        "list(nil 'ok (if ok t nil)))"
    )
    dec = decode_skill_output(eval_skill_or_raise(executor, skill))
    return {
        "session": session_name,
        "corner": corner_name,
        "enabled": enabled,
        "saved": save,
        "raw": dec,
    }
