"""`aco check -` on a body whose block carries an `attempt` table
(`specs/body-block.spec.md`, E-BODY-23)."""

from datetime import date

import pytest
from attempt_tables import ENDED_TABLE, ENDING_KEYS, OPEN_TABLE, hand_written
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli
from mcp_echoes import without

pytestmark = pytest.mark.usefixtures("clone")

WRONG_OUTCOME = (
    "body malformed: attempt.outcome: attempt.outcome must be taken_back, dropped, or replaced\n"
)


@pytest.mark.parametrize(
    ("raw_body", "status", "stdout", "stderr"),
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), 0, "body ok\n", "", id="no-table"),
        pytest.param(hand_written(OPEN_TABLE), 0, "body ok\n", "", id="open"),
        pytest.param(hand_written(ENDED_TABLE), 0, "body ok\n", "", id="ended"),
        pytest.param(
            hand_written({**ENDED_TABLE, "ended_on": date(2999, 1, 1)}),
            0,
            "body ok\n",
            "",
            id="ended-in-the-future",
        ),
        pytest.param(
            hand_written(without(OPEN_TABLE, "before")),
            2,
            "",
            "body malformed: attempt.before: attempt.before must be a non-empty one-line string\n",
            id="open-without-before",
        ),
        pytest.param(
            hand_written({**ENDED_TABLE, "outcome": "kept"}), 2, "", WRONG_OUTCOME, id="kept"
        ),
        pytest.param(
            hand_written(without(ENDED_TABLE, ENDING_KEYS[2])),
            2,
            "",
            "body malformed: attempt: attempt lacks why: the ending keys outcome, ended_on, why, "
            "evidence, and reopens_when come all together or none\n",
            id="partial",
        ),
        pytest.param(
            hand_written({**OPEN_TABLE, "shown": 1}),
            2,
            "",
            "body malformed: attempt.shown: unknown key attempt.shown\n",
            id="shown",
        ),
        pytest.param(
            block_body(MINIMAL_BLOCK_TOML + "attempt = 1\n"),
            2,
            "",
            "body malformed: attempt: attempt must be a table\n",
            id="not-a-table",
        ),
    ],
)
def test_check_prints_the_verdict_on_an_attempt_table(
    capsys: pytest.CaptureFixture[str], raw_body: str, status: int, stdout: str, stderr: str
) -> None:
    """Spec: BODY-129, BODY-130, BODY-131, BODY-132, BODY-133, BODY-134. Example: E-BODY-23."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)
