"""`aco board --json` gives the item whose attempt ended or runs the reason `aco next` reads,
and no key for the attempt (BOARD-67, BOARD-68)."""

import json
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import board_issue, complete_contract, container_with_children
from cli_fixtures import freeze_cli_now, run_cli
from github_fixtures import FakeForge, serve_forge

from aco.body import ItemKind

RUNNING_PHRASE = (
    "an attempt without its outcome: record it with aco outcome once it ended; "
    "while it runs, its work goes on a child or another item"
)


@pytest.fixture(autouse=True)
def _freeze_clock(monkeypatch: pytest.MonkeyPatch, github_world: Path) -> None:
    freeze_cli_now(monkeypatch)


def rows_by_number(capsys: pytest.CaptureFixture[str]) -> dict[int, dict[str, object]]:
    items = json.loads(run_cli(["board", "--json"], capsys).stdout)["items"]
    return {row["number"]: row for row in items}


def test_an_item_whose_attempt_ended_or_runs_reads_the_reason_next_gives(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-67, BOARD-68 -- an ended Task, a running Task and a running container."""
    container, children = container_with_children(
        7, closed=1, body=complete_contract("keiner", attempt=OPEN_TABLE)
    )
    tasks = tuple(
        board_issue(
            number,
            f"Task {number}",
            complete_contract("Ship it.", attempt=table),
            kind=ItemKind.TASK,
        )
        for number, table in ((73, ENDED_TABLE), (74, OPEN_TABLE))
    )
    serve_forge(monkeypatch, FakeForge(board_issues=(container, *tasks), children={7: children}))

    rows = rows_by_number(capsys)

    assert {
        number: (row["actionable"], row["actionable_reason"]) for number, row in rows.items()
    } == {
        7: (False, RUNNING_PHRASE),
        73: (False, "attempt ended; close it"),
        74: (False, RUNNING_PHRASE),
    }
    assert [
        key
        for row in rows.values()
        for key in row
        if "attempt" in key or key == "closes_ended_attempt"
    ] == []
