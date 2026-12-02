"""The block's one typed `said_twice` table (`specs/body-block.spec.md`): which tables the
codec reads and how each wrong one is refused. The words table's own rules are
`tests/test_item_quote.py`."""

import tomllib
from datetime import date, datetime

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from mcp_echoes import without
from said_twice_tables import FENCE_TEXT, RECORD, WORDS, hand_written, words_of

from aco import body, item_quote, item_said_twice

EDITED_WORDS = [
    (
        "said_twice.words.hash",
        "said_twice.words was edited after it was recorded; a corrected quote is recorded anew",
    )
]
ONE_LINE = "must be a non-empty one-line string"
CAUSE_REASON = "must be not_written, not_found, or not_followed"
ROLE_REASON = "must be one unpadded non-empty line of at most 512 characters"


def _defects(raw_body: str) -> list[tuple[str, str]]:
    return [(defect.field, defect.message) for defect in body.parse_body(raw_body).contract.defects]


def _refused(field: str, reason: str) -> list[tuple[str, str]]:
    return [(f"said_twice.{field}", f"said_twice.{field} {reason}")]


def _with(**changes: object) -> dict[str, object]:
    return {**RECORD, **changes}


@pytest.mark.parametrize(
    "table",
    [
        pytest.param(RECORD, id="complete"),
        pytest.param(without(RECORD, "recorded_by"), id="without-recorded-by"),
        pytest.param(_with(cause="not_written"), id="not-written"),
        pytest.param(_with(cause="not_followed"), id="not-followed"),
        pytest.param(_with(said_on=date(2999, 1, 1)), id="said-in-the-future"),
        pytest.param(_with(recorded_by="r" * 512), id="role-at-the-limit"),
        pytest.param(_with(words=words_of(" both\n sides ")), id="padded-multiline-text"),
    ],
)
def test_a_complete_said_twice_table_is_valid(table: dict[str, object]) -> None:
    """Spec: BODY-147, BODY-152, BODY-169"""
    parsed = body.parse_body(hand_written(table))

    assert parsed.read_state is body.BodyReadState.VALID


def test_a_block_without_a_said_twice_table_is_valid() -> None:
    """Spec: BODY-146"""
    parsed = body.parse_body(block_body(MINIMAL_BLOCK_TOML))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        pytest.param(without(RECORD, "cause"), _refused("cause", CAUSE_REASON), id="cause-missing"),
        pytest.param(
            _with(cause="not_asked"), _refused("cause", CAUSE_REASON), id="cause-a-fourth-one"
        ),
        pytest.param(_with(cause=3), _refused("cause", CAUSE_REASON), id="cause-no-string"),
        pytest.param(
            without(RECORD, "concerns"), _refused("concerns", ONE_LINE), id="concerns-missing"
        ),
        pytest.param(_with(concerns=" "), _refused("concerns", ONE_LINE), id="concerns-blank"),
        pytest.param(
            _with(concerns="a\nb"), _refused("concerns", ONE_LINE), id="concerns-two-lines"
        ),
        pytest.param(
            without(RECORD, "said_on"),
            _refused("said_on", "must be a TOML local date"),
            id="said-on-missing",
        ),
        pytest.param(
            _with(said_on="2026-11-20"),
            _refused("said_on", "must be a TOML local date"),
            id="said-on-a-string",
        ),
        pytest.param(
            _with(said_on=datetime(2026, 11, 20, 9, 30)),
            _refused("said_on", "must be a TOML local date"),
            id="said-on-a-datetime",
        ),
        pytest.param(
            _with(recorded_by=" chief"), _refused("recorded_by", ROLE_REASON), id="role-padded"
        ),
        pytest.param(
            _with(recorded_by="a\nb"), _refused("recorded_by", ROLE_REASON), id="role-two-lines"
        ),
        pytest.param(
            _with(recorded_by="r" * 513), _refused("recorded_by", ROLE_REASON), id="role-too-long"
        ),
        pytest.param(
            without(RECORD, "words"),
            [("said_twice.words", "said_twice.words must be a table")],
            id="words-missing",
        ),
        pytest.param(
            _with(words=1),
            [("said_twice.words", "said_twice.words must be a table")],
            id="words-no-table",
        ),
        pytest.param(
            _with(words={**WORDS, "text": " "}),
            [("said_twice.words.text", "said_twice.words.text must be a non-empty string")],
            id="words-text-blank",
        ),
        pytest.param(
            _with(words={**WORDS, "hash": "sha256:" + "f" * 64}),
            EDITED_WORDS,
            id="hash-of-other-words",
        ),
        pytest.param(
            _with(words={**WORDS, "text": " both\n sides "}),
            EDITED_WORDS,
            id="padded-multiline-text-under-the-hash-of-other-words",
        ),
        pytest.param(
            _with(topic="x"),
            [("said_twice.topic", "unknown key said_twice.topic")],
            id="unknown-key",
        ),
    ],
)
def test_a_wrong_said_twice_table_is_refused_by_its_key(
    table: dict[str, object], expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-148, BODY-149, BODY-150, BODY-151, BODY-152, BODY-153, BODY-154, BODY-177,
    BODY-181"""
    assert _defects(hand_written(table)) == expected


def test_a_said_twice_that_is_no_table_is_refused() -> None:
    """Spec: BODY-148"""
    raw_body = block_body(MINIMAL_BLOCK_TOML + "said_twice = 1\n")

    assert _defects(raw_body) == [("said_twice", "said_twice must be a table")]


def test_the_defects_come_in_the_order_of_the_table_then_the_unknown_keys_sorted() -> None:
    """Spec: BODY-148"""
    table = {
        "zebra": 1,
        "apple": 1,
        "recorded_by": " ",
        "cause": "x",
        "words": {"hash": "x", "source": "a\nb", "text": " ", "other": 1},
    }

    fields = [field for field, _ in _defects(hand_written(table))]

    assert fields == [
        "said_twice.cause",
        "said_twice.concerns",
        "said_twice.said_on",
        "said_twice.recorded_by",
        "said_twice.words.text",
        "said_twice.words.source",
        "said_twice.words.hash",
        "said_twice.words.other",
        "said_twice.apple",
        "said_twice.zebra",
    ]


@pytest.mark.parametrize(
    ("table", "keys"),
    [
        pytest.param(RECORD, ["cause", "concerns", "said_on", "recorded_by"], id="with-role"),
        pytest.param(
            without(RECORD, "recorded_by"), ["cause", "concerns", "said_on"], id="without-role"
        ),
    ],
)
def test_the_render_writes_the_keys_in_order_and_the_words_table_after_them(
    table: dict[str, object], keys: list[str]
) -> None:
    """Spec: BODY-157"""
    lines = item_said_twice.render_said_twice({"said_twice": table})

    header_at = lines.index("[said_twice.words]")
    assert [line.split(" = ")[0] for line in lines[2 : header_at - 1]] == keys
    assert lines[:2] == ["", "[said_twice]"]
    assert lines[header_at - 1] == ""


def test_the_render_reads_back_value_for_value_with_the_text_unstripped() -> None:
    """Spec: BODY-157"""
    table = _with(words={**WORDS, "text": FENCE_TEXT})
    lines = item_said_twice.render_said_twice({"said_twice": table})

    assert tomllib.loads("\n".join(lines))["said_twice"] == table


def test_a_block_without_the_table_renders_no_line() -> None:
    """Spec: BODY-146"""
    assert item_said_twice.render_said_twice({}) == []


@pytest.mark.parametrize(
    ("recorded_by", "keys"),
    [
        pytest.param("chief", ["cause", "concerns", "said_on", "recorded_by", "words"], id="role"),
        pytest.param(None, ["cause", "concerns", "said_on", "words"], id="no-role"),
    ],
)
def test_the_built_table_passes_the_grammar_and_names_the_role_only_when_given(
    recorded_by: str | None, keys: list[str]
) -> None:
    """Spec: BODY-147, BODY-150, BODY-169"""
    told = item_said_twice.SaidTwice(
        "Explained the release steps again",
        "not_found",
        "example/repo#12, line 1",
        FENCE_TEXT,
        "chat with the head",
        None,
    )

    table = item_said_twice.said_twice_table(told, date(2026, 11, 20), recorded_by)

    assert item_said_twice.said_twice_defects({"said_twice": table}) == []
    assert list(table) == keys
    assert table["words"] == item_quote.quote_table(FENCE_TEXT, "chat with the head")
