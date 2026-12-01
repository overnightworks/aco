"""`aco check -` on a body whose block carries an `attempt` table
(`specs/body-block.spec.md`, E-BODY-23). The table's cases are `tests/test_item_attempt.py`."""

from pathlib import Path

import pytest
from attempt_tables import (
    ENDED_TABLE,
    OPEN_TABLE,
    hand_written,
    missing_outcome_sentence,
    state_ref_attempt_file,
)
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli, track_board_config

pytestmark = pytest.mark.usefixtures("clone")


@pytest.mark.parametrize(
    ("raw_body", "status", "stdout", "stderr"),
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), 0, "body ok\n", "", id="no-table"),
        pytest.param(hand_written(ENDED_TABLE), 0, "body ok\n", "", id="ended"),
        pytest.param(hand_written(OPEN_TABLE), 0, "body ok\n", "", id="running"),
        pytest.param(
            hand_written({**ENDED_TABLE, "outcome": "kept"}),
            2,
            "",
            "body malformed: attempt.outcome: "
            "attempt.outcome must be taken_back, dropped, or replaced\n",
            id="kept",
        ),
    ],
)
def test_check_prints_the_verdict_on_an_attempt_table(
    capsys: pytest.CaptureFixture[str], raw_body: str, status: int, stdout: str, stderr: str
) -> None:
    """Spec: BODY-129, BODY-133. Example: E-BODY-23."""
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
