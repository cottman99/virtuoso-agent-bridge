"""Compatibility shim preserving ``virtuoso_agent_bridge.skill_output`` imports.

All S-expression decoding logic now lives in :mod:`virtuoso_agent_bridge.skill.codec`.
"""

from __future__ import annotations

from .skill.codec import (
    decode_skill_output,
    is_single_complete_skill_list,
    parse_dpl,
    parse_sexpr,
    parse_skill_bool,
    parse_skill_float,
    parse_skill_int,
    parse_skill_str_list,
    response_fields,
    scan_top_groups,
    tokenize_top_level,
)

__all__ = [
    "decode_skill_output",
    "is_single_complete_skill_list",
    "parse_dpl",
    "parse_sexpr",
    "parse_skill_bool",
    "parse_skill_float",
    "parse_skill_int",
    "parse_skill_str_list",
    "response_fields",
    "scan_top_groups",
    "tokenize_top_level",
]
