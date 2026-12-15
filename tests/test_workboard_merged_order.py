"""The merged pull requests the board reads arrive in the order the forge lists them;
`workboard.build_board` gives the same board for any order."""

from datetime import UTC, datetime

import pytest
from board_fixtures import board_issue, complete_contract, projected_board

from aco import forge_records, workboard
from aco.board_config import BoardConfig

NOW = datetime(2026, 8, 21, tzinfo=UTC)
LANDED_TWICE = 70
REOPENED = 71
TOUCHED = 72
REPEATED = 73


def _merged(number: int, body: str, merged_at: str) -> forge_records.PullRequest:
    return forge_records.PullRequest(number, f"Change {number}", body, "branch", merged_at)


MERGED_ROWS = (
    _merged(201, f"Work-Item: #{LANDED_TWICE}\n\nCloses #{LANDED_TWICE}", "2026-08-10T00:00:00Z"),
    _merged(202, f"Work-Item: #{LANDED_TWICE}\n\nCloses #{LANDED_TWICE}", "2026-08-12T00:00:00Z"),
    _merged(203, f"Work-Item: #{REOPENED}\n\nCloses #{REOPENED}", "2026-08-11T00:00:00Z"),
    _merged(
        204, f"Ships a slice of #{TOUCHED}'s plan.\n\nRefs #{TOUCHED}.", "2026-08-13T00:00:00Z"
    ),
    _merged(205, f"Work-Item: #{REPEATED}\n\nCloses #{REPEATED}", "2026-08-14T00:00:00Z"),
    _merged(205, f"Work-Item: #{REPEATED}\n\nCloses #{REPEATED}", "2026-08-14T00:00:00Z"),
)


def _board(merged: tuple[forge_records.PullRequest, ...]) -> workboard.Board:
    issues = tuple(
        board_issue(number, f"Item {number}", complete_contract(f"Claim #{number}."))
        for number in (LANDED_TWICE, REOPENED, TOUCHED, REPEATED)
    )
    reopened_at = {REOPENED: datetime(2026, 8, 15, tzinfo=UTC)}
    return projected_board(issues, (), merged, (), BoardConfig(), now=NOW, reopened_at=reopened_at)


def _facts(board: workboard.Board) -> tuple[object, ...]:
    return (
        tuple((item.number, item.stage) for item in board.items),
        tuple(item.number for item in board.recovery),
        tuple(item.number for item in board.ready_now),
        board.landings,
    )


@pytest.mark.parametrize(
    "merged",
    [
        pytest.param(MERGED_ROWS, id="as-listed"),
        pytest.param(tuple(reversed(MERGED_ROWS)), id="reversed"),
    ],
)
def test_the_board_is_the_same_for_merged_rows_in_any_order(
    merged: tuple[forge_records.PullRequest, ...],
) -> None:
    board = _board(merged)

    assert _facts(board) == _facts(_board(MERGED_ROWS))
    assert [item.number for item in board.recovery] == [LANDED_TWICE, REPEATED]
