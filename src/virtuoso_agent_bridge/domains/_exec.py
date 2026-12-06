"""Duck-typed SKILL execution adapter for extracted domain modules."""

from __future__ import annotations

from typing import Any

from ..skill.codec import response_fields


class DomainSkillError(RuntimeError):
    """Raised when a SKILL expression fails or returns an execution error."""

    def __init__(self, errors: list[str], output: str = "") -> None:
        self.errors = list(errors)
        self.output = output
        super().__init__("; ".join(errors) if errors else "SKILL execution failed")


def run_skill_expr(
    executor: Any,
    code: str,
    *,
    timeout_seconds: float = 30.0,
) -> tuple[bool, list[str], str]:
    """Execute one SKILL form via any ``SkillSocketClient``-like or callable executor."""
    if hasattr(executor, "eval_skill"):
        resp = executor.eval_skill(code, timeout_seconds=timeout_seconds)
    elif hasattr(executor, "execute_skill"):
        resp = executor.execute_skill(code, timeout_seconds=timeout_seconds)
    elif callable(executor):
        resp = executor(code)
    else:
        raise TypeError(f"Unsupported SKILL executor: {type(executor)!r}")

    errors, status, output = response_fields(resp)
    ok = not errors and status not in (False, "error", "err", "ERR")
    return ok, errors, output


def eval_skill_or_raise(
    executor: Any,
    code: str,
    *,
    timeout_seconds: float = 30.0,
) -> str:
    """Execute SKILL and return output string or raise :class:`DomainSkillError`."""
    ok, errors, output = run_skill_expr(executor, code, timeout_seconds=timeout_seconds)
    if not ok:
        raise DomainSkillError(errors or [output or "SKILL execution failed"], output=output)
    return output
