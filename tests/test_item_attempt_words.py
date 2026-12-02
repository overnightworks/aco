"""The `[[attempt.words]]` entries of the block's `attempt` table (`specs/body-block.spec.md`):
which arrays the codec reads, how each wrong one is refused and how a rewrite keeps them."""

import tomllib

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, body_defects, hand_written
from said_twice_tables import FENCE_TEXT, words_of

from aco import body, item_attempt

PATH = "attempt.words"
EDITED = "was edited after it was recorded; a corrected quote is recorded anew"


@pytest.mark.parametrize(
    "table",
    [
        pytest.param({**OPEN_TABLE, "words": [words_of("One.")]}, id="running-one-entry"),
        pytest.param(
            {**OPEN_TABLE, "words": [words_of("One."), words_of(FENCE_TEXT)]},
            id="running-two-entries",
        ),
        pytest.param({**ENDED_TABLE, "words": [words_of("One.")]}, id="ended-one-entry"),
        pytest.param(
            {**ENDED_TABLE, "words": [words_of(" padded\n"), words_of("Two.")]},
            id="ended-two-entries",
        ),
    ],
)
def test_an_attempt_with_quoted_words_is_valid(table: dict[str, object]) -> None:
    """Spec: BODY-178"""
    parsed = body.parse_body(hand_written(table))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        pytest.param(
            "a string",
            [(PATH, f"{PATH} must be an array of one or more tables")],
            id="a-string",
        ),
        pytest.param([], [(PATH, f"{PATH} must be an array of one or more tables")], id="empty"),
        pytest.param(
            ["a string"],
            [(f"{PATH}[0]", f"{PATH}[0] must be a table")],
            id="an-entry-that-is-no-table",
        ),
    ],
)
def test_words_that_are_no_array_of_tables_are_refused(
    words: object, expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-179"""
    defects = body_defects(hand_written({**OPEN_TABLE, "words": words}))

    assert defects == expected


def test_an_edited_entry_is_named_by_its_index() -> None:
    """Spec: BODY-177, BODY-181"""
    edited = {**words_of("Two."), "text": "Three."}

    defects = body_defects(hand_written({**OPEN_TABLE, "words": [words_of("One."), edited]}))

    assert defects == [(f"{PATH}[1].hash", f"{PATH}[1] {EDITED}")]


def test_a_rewrite_keeps_each_entry_after_the_shown_line_and_changes_no_byte() -> None:
    """Spec: BODY-180"""
    words = [words_of(FENCE_TEXT), words_of(" padded\nlines "), words_of("One line.")]
    table = {**ENDED_TABLE, "shown": {"line": 1}, "words": words}

    lines = item_attempt.render_attempt({item_attempt.ATTEMPT_KEY: table})

    rendered = "\n".join(lines)
    assert tomllib.loads(rendered)[item_attempt.ATTEMPT_KEY] == table
    assert rendered.index("shown = ") < rendered.index("[[attempt.words]]")
    assert rendered.count("[[attempt.words]]") == len(words)
