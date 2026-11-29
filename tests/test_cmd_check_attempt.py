"""`aco check -` on a body whose block carries an `attempt` table
(`specs/body-block.spec.md`, E-BODY-23). The table's cases are `tests/test_item_attempt.py`."""

import pytest
from attempt_tables import ENDED_TABLE, hand_written
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli

pytestmark = pytest.mark.usefixtures("clone")


@pytest.mark.parametrize(
    ("raw_body", "status", "stdout", "stderr"),
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), 0, "body ok\n", "", id="no-table"),
        pytest.param(hand_written(ENDED_TABLE), 0, "body ok\n", "", id="ended"),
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
