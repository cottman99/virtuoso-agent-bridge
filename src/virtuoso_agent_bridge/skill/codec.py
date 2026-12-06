"""Clean S-expression decoder for Cadence SKILL ``%L`` output and response normalization.

Adapted from ``virtuoso_bridge.virtuoso.skill_output`` and ``virtuoso_bridge.virtuoso.response``
in ``Arcadia-1/virtuoso-bridge-lite`` (MIT License; see THIRD_PARTY_NOTICES.md).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}


def _is_escaped(text: str, index: int) -> bool:
    slash_count = 0
    i = index - 1
    while i >= 0 and text[i] == "\\":
        slash_count += 1
        i -= 1
    return slash_count % 2 == 1


def _scan_string(text: str, start: int) -> int:
    i = start + 1
    n = len(text)
    while i < n:
        if text[i] == '"' and not _is_escaped(text, i):
            return i + 1
        i += 1
    return n


def _scan_group(text: str, start: int) -> int:
    depth = 1
    i = start + 1
    n = len(text)
    in_str = False
    while i < n and depth > 0:
        ch = text[i]
        if in_str:
            if ch == '"' and not _is_escaped(text, i):
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        i += 1
    return i


def _unescape_skill_string(value: str) -> str:
    chars: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        ch = value[i]
        if ch == "\\" and i + 1 < n:
            nxt = value[i + 1]
            chars.append(_ESCAPES.get(nxt, "\\" + nxt))
            i += 2
            continue
        chars.append(ch)
        i += 1
    return "".join(chars)


def tokenize_top_level(
    body: str,
    *,
    include_groups: bool = True,
    include_strings: bool = False,
    include_atoms: bool = False,
    max_tokens: int | None = None,
) -> list[str]:
    """Split ``body`` into top-level SKILL tokens while respecting strings and parens."""
    tokens: list[str] = []
    i, n = 0, len(body)
    while i < n and (max_tokens is None or len(tokens) < max_tokens):
        ch = body[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '"':
            j = _scan_string(body, i)
            if include_strings:
                tokens.append(body[i:j])
            i = j
            continue
        if ch == "(":
            j = _scan_group(body, i)
            if include_groups:
                tokens.append(body[i:j])
            i = j
            continue
        j = i
        while j < n and not body[j].isspace() and body[j] not in '()"':
            j += 1
        if include_atoms:
            tokens.append(body[i:j])
        i = j
    return tokens


def scan_top_groups(body: str) -> list[str]:
    """Split top-level parenthesized groups: ``(..) (..)`` -> list of group strings."""
    return tokenize_top_level(
        body,
        include_groups=True,
        include_strings=False,
        include_atoms=False,
    )


def parse_sexpr(tok: str) -> Any:
    """Parse one SKILL ``%L`` atom or list into Python values."""
    text = (tok or "").strip()
    if not text or text == "nil":
        return None
    if text == "t":
        return True
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        return _unescape_skill_string(text[1:-1])
    if text.startswith("(") and text.endswith(")"):
        inner = text[1:-1]
        return [
            parse_sexpr(token)
            for token in tokenize_top_level(
                inner,
                include_groups=True,
                include_strings=True,
                include_atoms=True,
            )
        ]
    return text


def is_single_complete_skill_list(raw: str) -> bool:
    """Return True if ``raw`` is exactly one balanced top-level SKILL list."""
    text = (raw or "").strip()
    if not text.startswith("("):
        return False

    depth = 0
    in_string = False
    escaped = False
    for index, character in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth < 0 or (depth == 0 and index != len(text) - 1):
                return False
    return depth == 0 and not in_string


def _collect_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            out.extend(_collect_strings(item))
        return out
    return []


def parse_skill_str_list(raw: str) -> list[str]:
    """Parse SKILL string values from a list or bare top-level quoted strings."""
    text = (raw or "").strip()
    if not text or text == "nil":
        return []
    values: list[str] = []
    for token in tokenize_top_level(
        text,
        include_groups=True,
        include_strings=True,
        include_atoms=False,
    ):
        values.extend(_collect_strings(parse_sexpr(token)))
    return values


def decode_skill_output(raw: str) -> Any:
    """Decode raw SKILL ``%L`` output (single form or sequence of top-level forms)."""
    text = (raw or "").strip()
    if not text or text == "nil":
        return None
    tokens = tokenize_top_level(
        text,
        include_groups=True,
        include_strings=True,
        include_atoms=True,
    )
    if not tokens:
        return None
    if len(tokens) == 1:
        return parse_sexpr(tokens[0])
    return [parse_sexpr(tok) for tok in tokens]


def parse_dpl(raw: str) -> dict[str, Any]:
    """Decode a SKILL disembodied property list ``(nil k1 v1 k2 v2 ...)`` into a dict."""
    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list) or not parsed:
        return {}
    items = parsed[1:] if parsed[0] is None else parsed
    out: dict[str, Any] = {}
    i = 0
    while i + 1 < len(items):
        key = str(items[i])
        out[key] = items[i + 1]
        i += 2
    return out


def parse_skill_bool(value: Any) -> bool | None:
    """Convert a SKILL boolean atom (``t``/``nil``) or Python bool into ``bool | None``."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = str(value).strip().lower()
    if text in {"t", "true", "1"}:
        return True
    if text in {"nil", "false", "0", ""}:
        return False
    return None


def parse_skill_int(value: Any) -> int | None:
    """Convert a SKILL integer/float atom string into ``int | None``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def parse_skill_float(value: Any) -> float | None:
    """Convert a SKILL numeric atom string into ``float | None``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _error_messages(errors: Any) -> list[str]:
    if errors is None or errors == "":
        return []
    if isinstance(errors, str):
        return [errors]
    if isinstance(errors, Iterable):
        return [str(error) for error in errors]
    return [str(errors)]


def _output_text(output: Any) -> str:
    if output is None:
        return ""
    if isinstance(output, str):
        return output
    return str(output)


def response_fields(response: Any) -> tuple[list[str], Any, str]:
    """Return ``(errors, status, output_text)`` from object or dict SKILL responses."""
    if isinstance(response, dict):
        result = response.get("result") if isinstance(response.get("result"), dict) else {}
        errors = response.get("errors") or result.get("errors")
        status = response.get("status") or result.get("status")
        output = response.get("output")
        if output is None:
            output = response.get("value")
        if output is None:
            output = result.get("output", "")
        if response.get("ok") is False and not errors:
            errors = [response.get("error") or result.get("error") or "request failed"]
        return _error_messages(errors), status, _output_text(output)

    return (
        _error_messages(getattr(response, "errors", None)),
        getattr(response, "status", None),
        _output_text(getattr(response, "output", getattr(response, "value", ""))),
    )
