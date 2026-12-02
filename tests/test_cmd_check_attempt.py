"""`aco check -` on a body whose block carries an `attempt` table
(`specs/body-block.spec.md`, E-BODY-23). The table's cases are `tests/test_item_attempt.py`."""

from pathlib import Path

import pytest
from attempt_tables import (
    ENDED_TABLE,
    OPEN_TABLE,
    attempt_beside_lines,
    ended_attempt_toml,
    hand_written,
    missing_outcome_sentence,
    state_ref_attempt_file,
)
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli, track_board_config
from option_cards import ruled_card
from said_twice_tables import words_of

pytestmark = pytest.mark.usefixtures("clone")

_SHOWN_ONE = "{ line = 1 }"
_BOARD_CARD = ruled_card()
_WEEKLY = words_of("Try it weekly, and drop it if nobody reads it.")
_MONTHLY = "Try it monthly, and drop it if nobody reads it."


@pytest.mark.parametrize(
    ("raw_body", "status", "stdout", "stderr"),
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), 0, "body ok\n", "", id="no-table"),
        pytest.param(hand_written(ENDED_TABLE), 0, "body ok\n", "", id="ended"),
        pytest.param(hand_written(OPEN_TABLE), 0, "body ok\n", "", id="running"),
        pytest.param(
            hand_written({**ENDED_TABLE, "outcome": "finished"}),
            2,
            "",
            "body malformed: attempt.outcome: "
            "attempt.outcome must be kept, taken_back, dropped, or replaced\n",
            id="unknown-word",
        ),
        pytest.param(
            attempt_beside_lines(ended_attempt_toml("kept", _SHOWN_ONE), _BOARD_CARD),
            0,
            "body ok\n",
            "",
            id="kept-on-a-board-line",
        ),
        pytest.param(
            attempt_beside_lines(
                ended_attempt_toml("kept", _SHOWN_ONE),
                ruled_card(('via = "board"', 'via = "chat"')),
            ),
            2,
            "",
            "body malformed: attempt.shown.line: "
            "attempt.shown.line 1 names no line of this item ruled on the board\n",
            id="kept-on-a-chat-line",
        ),
        pytest.param(
            attempt_beside_lines(ended_attempt_toml("kept"), _BOARD_CARD),
            2,
            "",
            "body malformed: attempt.shown: attempt.shown is required beside outcome kept\n",
            id="kept-without-shown",
        ),
        pytest.param(
            attempt_beside_lines(ended_attempt_toml("dropped", _SHOWN_ONE), _BOARD_CARD),
            2,
            "",
            "body malformed: attempt.shown: attempt.shown belongs only to outcome kept\n",
            id="shown-beside-dropped",
        ),
        pytest.param(
            hand_written({**ENDED_TABLE, "words": [_WEEKLY]}), 0, "body ok\n", "", id="words-intact"
        ),
        pytest.param(
            hand_written({**ENDED_TABLE, "words": [{**_WEEKLY, "text": _MONTHLY}]}),
            2,
            "",
            "body malformed: attempt.words[0].hash: attempt.words[0] was edited after it was "
            "recorded; a corrected quote is recorded anew\n",
            id="words-edited",
        ),
    ],
)
def test_check_prints_the_verdict_on_an_attempt_table(
    capsys: pytest.CaptureFixture[str], raw_body: str, status: int, stdout: str, stderr: str
) -> None:
    """Spec: BODY-129, BODY-133, BODY-170..BODY-172, BODY-174, BODY-177, BODY-178.
    Example: E-BODY-23, E-BODY-31, E-BODY-32."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)


@pytest.mark.parametrize(
    ("table", "closed", "status", "stdout", "stderr"),
    [
        pytest.param(
            OPEN_TABLE,
            True,
            2,
            "",
            f"body malformed: attempt: {missing_outcome_sentence('a closed item')}\n",
            id="closed-running",
        ),
        pytest.param(ENDED_TABLE, True, 0, "body ok\n", "", id="closed-ended"),
        pytest.param(OPEN_TABLE, False, 0, "body ok\n", "", id="open-running"),
    ],
)
def test_check_judges_a_state_ref_record_beside_its_attempt(
    clone: Path,
    capsys: pytest.CaptureFixture[str],
    table: dict[str, object],
    closed: bool,
    status: int,
    stdout: str,
    stderr: str,
) -> None:
    """Spec: BODY-160, BODY-161. Example: E-BODY-29."""
    track_board_config(clone, 'storage = "state-ref"\n')
    raw_body = state_ref_attempt_file(table, closed=closed).decode()

    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)
