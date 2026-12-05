"""The parent hint `release --merged` and `item close` share (NEXT-07)."""

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import REPOSITORY, complete_contract
from github_fixtures import WORK_ITEM_ISSUE, FakeForge

from aco import board_read, body, workboard

pytestmark = pytest.mark.integration


PHASE = 79
TOP_EPIC = 1


def test_a_grandchilds_landing_names_its_phase_and_never_the_top_epic() -> None:
    """NEXT-07: the phase lost its last open child; the epic above it still has the phase open."""
    contract = complete_contract("keiner")
    client = FakeForge(
        parents={
            WORK_ITEM_ISSUE: workboard.ParentIssue(
                workboard.IssueReference(REPOSITORY, PHASE), contract, body.ItemKind.CONTAINER
            ),
            PHASE: workboard.ParentIssue(
                workboard.IssueReference(REPOSITORY, TOP_EPIC), contract, body.ItemKind.CONTAINER
            ),
        },
        children={
            PHASE: (workboard.ChildItem(WORK_ITEM_ISSUE, workboard.ChildState.CLOSED, "Child"),),
            TOP_EPIC: (workboard.ChildItem(PHASE, workboard.ChildState.OPEN, "Phase"),),
        },
        closed_issues={WORK_ITEM_ISSUE},
    )

    named = board_read.parent_closable_number(client, WORK_ITEM_ISSUE, body.Storage.GITHUB)

    assert (named, TOP_EPIC in client.closed_issues) == (PHASE, False)


def test_a_parent_in_another_repository_names_no_parent_to_close() -> None:
    """Spec: REL-75 -- the parent's own repository closes it, so none is named here."""
    contract = complete_contract("keiner")
    client = FakeForge(
        parents={
            WORK_ITEM_ISSUE: workboard.ParentIssue(
                workboard.IssueReference("example/elsewhere", PHASE),
                contract,
                body.ItemKind.CONTAINER,
            ),
        },
        closed_issues={WORK_ITEM_ISSUE},
    )

    named = board_read.parent_closable_number(client, WORK_ITEM_ISSUE, body.Storage.GITHUB)

    assert named is None


@pytest.mark.parametrize(
    ("table", "named"),
    [
        pytest.param(OPEN_TABLE, None, id="a-running-parent-is-not-named"),
        pytest.param(ENDED_TABLE, PHASE, id="an-ended-parent-is-named"),
    ],
)
def test_a_parent_whose_attempt_runs_is_never_named_closable(
    table: dict[str, object], named: int | None
) -> None:
    """Spec: NEXT-07, NEXT-76"""
    client = FakeForge(
        parents={
            WORK_ITEM_ISSUE: workboard.ParentIssue(
                workboard.IssueReference(REPOSITORY, PHASE),
                complete_contract("keiner", attempt=table),
                body.ItemKind.CONTAINER,
            ),
        },
        children={
            PHASE: (workboard.ChildItem(WORK_ITEM_ISSUE, workboard.ChildState.CLOSED, "Child"),),
        },
        closed_issues={WORK_ITEM_ISSUE},
    )

    result = board_read.parent_closable_number(client, WORK_ITEM_ISSUE, body.Storage.GITHUB)

    assert result == named
