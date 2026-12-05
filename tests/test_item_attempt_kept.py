"""The `shown` key of an ended `[attempt]` (`docs/specs/body-block.spec.md`, BODY-170..BODY-176):
a kept attempt names a line of the same item that he ruled on the board."""

import pytest
from attempt_tables import attempt_beside_lines, ended_attempt_toml
from block_tables import body_defects
from option_cards import (
    YES_NO_LINE,
    card,
    other_card,
    returned_card,
    ruled_card,
)

from aco import body, item_attempt

pytestmark = pytest.mark.imports_adapter


WITHDRAWN_LINE = '[[expectation]]\ntext = "Alt"\nwithdrawn_on = 2026-10-01\n'
BOARD_LETTER = ruled_card()
BOARD_OTHER = other_card(('via = "chat"', 'via = "board"'))
BY_CHAT = ruled_card(('via = "board"', 'via = "chat"'))
BY_DEFAULT = ruled_card(('via = "board"', 'via = "default"'))
SHOWN_LINE_ONE = "{ line = 1 }"
SHOWN_REQUIRED = [("attempt.shown", "attempt.shown is required beside outcome kept")]
SHOWN_ONLY_BESIDE_KEPT = [("attempt.shown", "attempt.shown belongs only to outcome kept")]
SHOWN_NOT_A_LINE_TABLE = [
    (
        "attempt.shown",
        "attempt.shown must be a table whose one key line is a positive integer",
    )
]


def _kept(shown: str | None, *lines: str) -> str:
    return attempt_beside_lines(ended_attempt_toml("kept", shown), *lines)


@pytest.mark.parametrize(
    ("lines", "line"),
    [
        pytest.param((BOARD_LETTER,), 1, id="a-letter-ruled-on-the-board"),
        pytest.param((BOARD_OTHER,), 1, id="other-ruled-on-the-board"),
        pytest.param((YES_NO_LINE, BOARD_LETTER), 2, id="the-second-line-counts-from-one"),
    ],
)
def test_a_kept_attempt_naming_a_line_ruled_on_the_board_is_valid(
    lines: tuple[str, ...], line: int
) -> None:
    """Spec: BODY-170, BODY-174"""
    parsed = body.parse_body(_kept(f"{{ line = {line} }}", *lines))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize("shown", ["{ line = 2 }", "{line=2}"])
def test_shown_is_rendered_inline_as_the_tables_last_key_and_stays_byte_stable(
    shown: str,
) -> None:
    """Spec: BODY-170 -- a rewrite writes `shown = { line = 2 }` after the ending keys."""
    held = _kept(shown, YES_NO_LINE, BOARD_LETTER)
    located = body.locate_block(held)

    first = body.replace_block(held, located, located.data)
    again = body.locate_block(first)
    second = body.replace_block(first, again, again.data)

    attempt_lines = first.partition("[attempt]\n")[2].partition("\n\n")[0].splitlines()
    assert (attempt_lines[-1], second) == ("shown = { line = 2 }", first)


def test_a_kept_attempt_without_shown_is_refused() -> None:
    """Spec: BODY-171. Example: E-BODY-31."""
    assert body_defects(_kept(None, BOARD_LETTER)) == SHOWN_REQUIRED


@pytest.mark.parametrize("outcome", item_attempt.UNSHOWN_OUTCOMES)
def test_shown_beside_another_outcome_is_refused(outcome: str) -> None:
    """Spec: BODY-172. Example: E-BODY-31."""
    held = attempt_beside_lines(ended_attempt_toml(outcome, SHOWN_LINE_ONE), BOARD_LETTER)

    assert body_defects(held) == SHOWN_ONLY_BESIDE_KEPT


def test_shown_in_a_running_attempt_is_refused() -> None:
    """Spec: BODY-172"""
    held = attempt_beside_lines(
        f'tried = "A top role."\nbefore = "none"\nshown = {SHOWN_LINE_ONE}\n', BOARD_LETTER
    )

    assert body_defects(held) == SHOWN_ONLY_BESIDE_KEPT


@pytest.mark.parametrize(
    "shown",
    [
        pytest.param("1", id="a-number"),
        pytest.param("{}", id="an-empty-table"),
        pytest.param("{ line = 0 }", id="zero"),
        pytest.param("{ line = -1 }", id="negative"),
        pytest.param('{ line = "1" }', id="a-string"),
        pytest.param("{ line = true }", id="a-boolean"),
        pytest.param("{ line = 1, extra = 1 }", id="another-key"),
    ],
)
def test_a_shown_that_is_no_table_of_one_positive_line_is_refused(shown: str) -> None:
    """Spec: BODY-173"""
    assert body_defects(_kept(shown, BOARD_LETTER)) == SHOWN_NOT_A_LINE_TABLE


@pytest.mark.parametrize(
    ("lines", "line"),
    [
        pytest.param((BOARD_LETTER,), 2, id="past-the-end"),
        pytest.param((YES_NO_LINE,), 1, id="a-yes-no-line"),
        pytest.param((WITHDRAWN_LINE,), 1, id="a-withdrawn-line"),
        pytest.param((card(),), 1, id="an-open-line"),
        pytest.param((returned_card(),), 1, id="a-returned-line"),
        pytest.param((BY_CHAT,), 1, id="ruled-by-chat"),
        pytest.param((BY_DEFAULT,), 1, id="ruled-by-default"),
        pytest.param((BOARD_LETTER, BY_CHAT), 2, id="the-board-line-is-another"),
        pytest.param((), 1, id="no-lines-at-all"),
    ],
)
def test_a_line_not_ruled_on_the_board_is_refused(lines: tuple[str, ...], line: int) -> None:
    """Spec: BODY-174, BODY-175, BODY-176. Example: E-BODY-31."""
    held = _kept(f"{{ line = {line} }}", *lines)

    assert body_defects(held) == [
        (
            "attempt.shown.line",
            f"attempt.shown.line {line} names no line of this item ruled on the board",
        )
    ]
