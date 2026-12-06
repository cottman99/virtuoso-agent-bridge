"""Decode SKILL SetupDB lists returned by ``maestro.reader._skill``."""

from __future__ import annotations

from typing import Any

from ....skill.codec import decode_skill_output, parse_skill_bool


def decode_maestro_status(raw: str) -> dict[str, Any]:
    """Decode SKILL ``list(nil 'session ... 'tests ... 'corners ...)`` output."""
    dec = decode_skill_output(raw)
    if not isinstance(dec, list) or not dec:
        return {}
    items = dec[1:] if dec[0] is None else dec
    out: dict[str, Any] = {}
    i = 0
    while i + 1 < len(items):
        key = str(items[i])
        val = items[i + 1]
        if key in {"modified", "found"}:
            out[key] = bool(parse_skill_bool(val))
        else:
            out[key] = val
        i += 2
    return out
