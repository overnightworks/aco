"""`aco check <pr>` and a parent whose `[attempt]` runs: its last child may land without closing it,
and no landing closes it (LAND-96, LAND-97)."""

from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import REPOSITORY, complete_contract, slice_entries
from check_pull_request_fixtures import (
    PARENT,
    PARENT_ISSUE,
    WORK_ITEM,
    Flags,
    ParentWorld,
    PullRequestCase,
    PullRequestCheck,
    PullRequestWorld,
    declares,
    refused,
    rendered,
)
from cli_fixtures import run_cli
from github_fixtures import FakeForge, landed_world
from landing_refusals import RefusalLength, refusal_observations
from option_cards import open_option_entry

from aco import workboard
from aco.body import ItemKind

LAST_CHILD = "Work-Item: #72\n\nCloses #72"
CLOSES_ITEM_AND_PARENT = f"Work-Item: #72\n\nCloses #72\nCloses #{PARENT_ISSUE}"
RUNNING_PARENT = (
    f"closes parent {PARENT} although it is an attempt without its outcome: record it with "
    "aco outcome once it ended; while it runs, its work goes on a child or another item"
)


def accepted_with_parent(body: str, parent: ParentWorld) -> PullRequestCase:
    return declares(body, f"Work-Item: {WORK_ITEM}", 5, PullRequestWorld(parent=parent))


def refused_with_parent(body: str, message: str, parent: ParentWorld) -> PullRequestCase:
    return refused(body, message, 5, PullRequestWorld(parent=parent))


ACCEPTANCES = {
    "last-child-leaves-a-running-parent-open": accepted_with_parent(
        LAST_CHILD, ParentWorld(complete_contract("keiner", attempt=OPEN_TABLE))
    ),
    "closing-an-ended-parent-with-its-last-child": accepted_with_parent(
        CLOSES_ITEM_AND_PARENT, ParentWorld(complete_contract("keiner", attempt=ENDED_TABLE))
    ),
    "last-child-of-a-running-parent-with-an-uncut-row-leaves-it-open": accepted_with_parent(
        LAST_CHILD,
        ParentWorld(
            complete_contract("keiner", attempt=OPEN_TABLE, slice=slice_entries("Scheibe 1"))
        ),
    ),
    "a-running-parent-keeping-another-child-stays-open": accepted_with_parent(
        LAST_CHILD,
        ParentWorld(
            complete_contract("Dispatch slice 4.", attempt=OPEN_TABLE), other_open_children=1
        ),
    ),
    "a-running-parent-of-another-repository-sets-no-requirement": declares(
        LAST_CHILD,
        f"Work-Item: {WORK_ITEM}",
        4,
        PullRequestWorld(
            parent=ParentWorld(
                complete_contract("keiner", attempt=OPEN_TABLE), repository="other/repo"
            )
        ),
    ),
}

REFUSALS = {
    "closing-a-running-parent-with-its-last-child": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        RUNNING_PARENT,
        ParentWorld(complete_contract("keiner", attempt=OPEN_TABLE)),
    ),
    "closing-a-running-parent-that-keeps-another-child": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        RUNNING_PARENT,
        ParentWorld(
            complete_contract("Dispatch slice 4.", attempt=OPEN_TABLE), other_open_children=1
        ),
    ),
    "leaving-an-ended-parent-open-with-its-last-child": refused_with_parent(
        LAST_CHILD,
        f"closes the last open child of parent {PARENT}; close the parent too",
        ParentWorld(complete_contract("keiner", attempt=ENDED_TABLE)),
    ),
    "an-open-card-is-named-before-the-running-attempt": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        f"closes parent {PARENT} although it still holds an open option line or an operator "
        "wait; rule the line or answer the step first",
        ParentWorld(
            complete_contract("keiner", attempt=OPEN_TABLE, expectation=[open_option_entry()])
        ),
    ),
    "an-uncut-row-is-named-before-the-running-attempt": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        f"closes parent {PARENT} although its body still holds an uncut slice row; "
        "cut it or delete the row first",
        ParentWorld(
            complete_contract("keiner", attempt=OPEN_TABLE, slice=slice_entries("Scheibe 1"))
        ),
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(ACCEPTANCES))
def test_a_landing_leaves_a_parent_whose_attempt_runs_open(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-21, LAND-22, LAND-28, LAND-96, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(REFUSALS))
def test_a_landing_that_closes_a_parent_whose_attempt_runs_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-21, LAND-79, LAND-93, LAND-97, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(
    "open_children",
    [
        pytest.param((72,), id="its-last-child"),
        pytest.param((72, 80), id="another-open-child-beside-it"),
    ],
)
def test_land_refuses_to_close_a_running_parent_before_the_merge_and_the_claim_stays(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    open_children: tuple[int, ...],
) -> None:
    """Spec: LANDCMD-09, LAND-97 -- exit 2 with the refusal line cut to 200 characters, nothing
    merged, closed or released."""
    parent = workboard.ParentIssue(
        workboard.IssueReference(REPOSITORY, PARENT_ISSUE),
        complete_contract("Dispatch slice 4.", attempt=OPEN_TABLE),
        ItemKind.CONTAINER,
    )

    def arrange(client: FakeForge, _head: str) -> None:
        client.parents[72] = parent
        client.children[PARENT_ISSUE] = tuple(
            workboard.ChildItem(number, workboard.ChildState.OPEN, "Child")
            for number in open_children
        )

    world = landed_world(
        github_clone, bare_remote, monkeypatch, body=CLOSES_ITEM_AND_PARENT, extra_arrange=arrange
    )
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", world.landing.head], capsys)

    sentence = (
        f"pull request #12 closes parent {PARENT} although it is an attempt without its "
        "outcome: record it with aco outcome once it ended; while it runs, its work goes on "
        "a child or…"
    )
    observed, expected = refusal_observations(
        world.landing, result, sentence, length=RefusalLength.EXACTLY_LIMIT
    )
    assert observed == expected
