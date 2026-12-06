"""Unit tests for the SKILL S-expression decoder."""

from __future__ import annotations

from virtuoso_agent_bridge.skill_output import (
    decode_skill_output,
    is_single_complete_skill_list,
    parse_dpl,
    parse_sexpr,
    parse_skill_str_list,
    scan_top_groups,
    tokenize_top_level,
)


def test_parse_skill_str_list_handles_escaped_string_values() -> None:
    assert parse_skill_str_list('("A\\"\\\\B" "Y")') == ['A"\\B', "Y"]


def test_parse_skill_str_list_handles_bare_quoted_tokens() -> None:
    assert parse_skill_str_list('"test"') == ["test"]
    assert parse_skill_str_list('"dc" "tran"') == ["dc", "tran"]
    assert parse_skill_str_list("nil") == []


def test_tokenize_top_level_handles_nested_groups_and_escaped_strings() -> None:
    assert tokenize_top_level(
        r'("a b" (nested "c\"d") nil) "tail" atom',
        include_groups=True,
        include_strings=True,
        include_atoms=True,
    ) == [r'("a b" (nested "c\"d") nil)', '"tail"', "atom"]


def test_scan_top_groups_extracts_adjacent_lists() -> None:
    assert scan_top_groups('(1 "a") (2 (3 4)) atom "str"') == ['(1 "a")', "(2 (3 4))"]


def test_parse_sexpr_decodes_primitives_escapes_and_nested_lists() -> None:
    assert parse_sexpr("nil") is None
    assert parse_sexpr("t") is True
    assert parse_sexpr("()") == []
    assert parse_sexpr("db:0x2800ccbe") == "db:0x2800ccbe"
    assert parse_sexpr(r'("label" "foo\tbar\nbaz\"\\end" nil t 42)') == [
        "label",
        'foo\tbar\nbaz"\\end',
        None,
        True,
        "42",
    ]


def test_parse_sexpr_preserves_literal_timeout_error_strings() -> None:
    assert parse_sexpr('"TimeoutError"') == "TimeoutError"
    assert decode_skill_output('("TimeoutError" "normal value")') == [
        "TimeoutError",
        "normal value",
    ]


def test_is_single_complete_skill_list_validates_balance() -> None:
    assert is_single_complete_skill_list('(a ")((" (b c))') is True
    assert is_single_complete_skill_list("(a b) (c d)") is False
    assert is_single_complete_skill_list('(a "unterminated)') is False
    assert is_single_complete_skill_list("atom") is False


def test_decode_skill_output_and_parse_dpl() -> None:
    assert decode_skill_output('("M1" "nch") ("M2" "pch")') == [
        ["M1", "nch"],
        ["M2", "pch"],
    ]
    assert parse_dpl('(nil libName "demoLib" cellName "amp" modified t)') == {
        "libName": "demoLib",
        "cellName": "amp",
        "modified": True,
    }
