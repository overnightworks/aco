"""The words table of a record that quotes the operator (`specs/body-block.spec.md`): its
rules, and a render that reads back equal."""

import tomllib

import pytest
from mcp_echoes import without
from said_twice_tables import FENCE_TEXT, HASH, WORDS

from aco import item_quote

PATH = "quote.words"
PARENT_KEY = "words"
TEXT_REASON = "must be a non-empty string"
SOURCE_REASON = "must be a non-empty one-line string"
HASH_REASON = "must be sha256: followed by 64 lowercase hex digits"


def _defects(table: object) -> list[tuple[str, str]]:
    return item_quote.quote_defects({PARENT_KEY: table}, PARENT_KEY, PATH)


def _refused(key: str, reason: str) -> list[tuple[str, str]]:
    return [(f"{PATH}.{key}", f"{PATH}.{key} {reason}")]


@pytest.mark.parametrize(
    "table",
    [
        pytest.param(WORDS, id="complete"),
        pytest.param({**WORDS, "text": "a\n\n  b \n"}, id="lines-and-padding"),
        pytest.param({**WORDS, "hash": "sha256:" + "a" * 64}, id="hash-of-other-words"),
    ],
)
def test_a_complete_words_table_has_no_defect(table: dict[str, object]) -> None:
    """Spec: BODY-154, BODY-156"""
    assert _defects(table) == []


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        pytest.param(without(WORDS, "text"), _refused("text", TEXT_REASON), id="text-missing"),
        pytest.param({**WORDS, "text": " \n "}, _refused("text", TEXT_REASON), id="text-blank"),
        pytest.param({**WORDS, "text": 3}, _refused("text", TEXT_REASON), id="text-no-string"),
        pytest.param(
            without(WORDS, "source"), _refused("source", SOURCE_REASON), id="source-missing"
        ),
        pytest.param(
            {**WORDS, "source": "a\nb"}, _refused("source", SOURCE_REASON), id="source-two-lines"
        ),
        pytest.param(without(WORDS, "hash"), _refused("hash", HASH_REASON), id="hash-missing"),
        pytest.param({**WORDS, "hash": "abc"}, _refused("hash", HASH_REASON), id="hash-short"),
        pytest.param(
            {**WORDS, "hash": HASH.upper()}, _refused("hash", HASH_REASON), id="hash-uppercase"
        ),
        pytest.param(
            {**WORDS, "hash": HASH[len("sha256:") :]}, _refused("hash", HASH_REASON), id="no-prefix"
        ),
        pytest.param(
            {**WORDS, "speaker": "x"},
            [(f"{PATH}.speaker", f"unknown key {PATH}.speaker")],
            id="a-fourth-key",
        ),
    ],
)
def test_a_wrong_words_table_is_refused_by_its_key(
    table: dict[str, object], expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-154, BODY-155"""
    assert _defects(table) == expected


@pytest.mark.parametrize(
    "value", [pytest.param(None, id="missing"), pytest.param(1, id="no-table")]
)
def test_a_words_value_that_is_no_table_is_refused(value: object) -> None:
    """Spec: BODY-153"""
    parent = {} if value is None else {PARENT_KEY: value}

    defects = item_quote.quote_defects(parent, PARENT_KEY, PATH)

    assert defects == [(PATH, f"{PATH} must be a table")]


def test_the_defects_come_in_the_order_text_source_hash_then_the_unknown_keys_sorted() -> None:
    """Spec: BODY-154"""
    table = {"zebra": 1, "hash": "x", "apple": 1, "source": " ", "text": " "}

    fields = [field for field, _ in _defects(table)]

    assert fields == [f"{PATH}.{key}" for key in ("text", "source", "hash", "apple", "zebra")]


@pytest.mark.parametrize(
    ("text", "is_multiline"),
    [
        pytest.param("one line", False, id="one-line"),
        pytest.param(" one line with a trailing space ", False, id="padded-one-line"),
        pytest.param(FENCE_TEXT, True, id="fence-and-tilde-lines-and-a-trailing-space"),
        pytest.param('a "quoted" \\ line\nend"', True, id="quotes-and-backslash"),
        pytest.param("line one\r\nline two\n", True, id="crlf"),
    ],
)
def test_the_render_picks_the_string_form_reads_back_equal_and_no_line_can_close_a_fence(
    text: str, is_multiline: bool
) -> None:
    """Spec: BODY-154, BODY-157"""
    table = {**WORDS, "text": text}

    rendered = "\n".join(item_quote.render_quote(table, PATH))

    assert tomllib.loads(rendered)["quote"]["words"] == table
    assert not [line for line in rendered.splitlines() if line.lstrip().startswith(("```", "~~~"))]
    text_line = rendered.splitlines()[2]
    assert text_line.startswith('text = """') == is_multiline


def test_the_words_table_hashes_text_and_source_as_compact_key_sorted_json() -> None:
    """Spec: BODY-158"""
    # sha256 of {"source":"chat of 2026-11-30","text":"Das sagte ich schon, schön."} in UTF-8.
    by_hand = "sha256:b983a79ea31b15bfcf736cb75710bb3ab3e42593222b6bb3d495c0f1234a8a13"

    table = item_quote.quote_table("Das sagte ich schon, schön.", "chat of 2026-11-30")

    assert table["hash"] == by_hand


def test_the_words_table_keeps_the_text_as_given_and_passes_its_own_rules() -> None:
    """Spec: BODY-158, BODY-154"""
    table = item_quote.quote_table(FENCE_TEXT, "chat with the head")

    assert table["text"] == FENCE_TEXT
    assert _defects(table) == []
