"""`aco board --json` gives every item the kind of caller it serves and the number whose block
holds it: its own, else its nearest open container's, never a non-member's or a defective
body's (`specs/board.spec.md` BOARD-69..BOARD-73). The forge is the only fake."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from board_fixtures import (
    board_issue,
    complete_contract,
    container_with_children,
)
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import items, workboard
from aco.body import ItemKind

OPERATOR = {"kind": "operator"}
LANDED_ITEM = 31
# A body whose block fails validation: the table it holds is never read.
MALFORMED_WHOLE = "x" * 513

ITEM_CALLERS = [
    pytest.param(30, ("operator", 30), id="container-with-its-own-kind"),
    pytest.param(31, ("operator", 30), id="child-without-a-table-takes-its-containers"),
    pytest.param(32, ("agent", 32), id="child-with-its-own-kind-keeps-it"),
    pytest.param(35, ("operator", 30), id="container-without-a-table-takes-its-containers"),
    pytest.param(36, ("operator", 30), id="child-walks-up-two-containers"),
    pytest.param(37, ("operator", 30), id="container-of-a-non-member-takes-its-containers"),
    pytest.param(38, ("operator", 30), id="child-of-a-non-members-container-skips-its-kind"),
    pytest.param(41, ("ruling", 41), id="container-inside-a-container-keeps-its-own-kind"),
    pytest.param(42, ("ruling", 41), id="child-takes-the-nearest-container-not-the-farthest"),
    pytest.param(33, (None, None), id="non-member-standalone-has-no-kind"),
    pytest.param(39, (None, None), id="malformed-container-has-no-kind"),
    pytest.param(40, (None, None), id="child-of-a-malformed-container-has-no-kind"),
    pytest.param(50, (None, None), id="containers-listing-each-other-have-no-kind"),
    pytest.param(51, (None, None), id="the-other-of-two-containers-listing-each-other"),
]


def _typed(contract_next: str, kind: str | None, *, malformed: bool = False) -> str:
    entries: dict[str, Any] = {} if kind is None else {"caller": {"kind": kind}}
    if malformed:
        entries["whole"] = MALFORMED_WHOLE
    return complete_contract(contract_next, **entries)


def _forge_of_every_case() -> FakeForge:
    """`#30` types `operator` over `#31` (untyped), `#32` (`agent`), `#35` (untyped, over `#36`),
    `#37` (a non-member's, `person`, over `#38`), `#39` (malformed, over `#40`) and `#41`
    (`ruling`, over `#42`, untyped); `#33` is a non-member's standalone `operator`; `#50` and
    `#51` list each other; `#31` is landed."""
    top, top_children = container_with_children(
        30, closed=0, open_children=(31, 32, 35, 37, 39, 41), body=_typed("Cut.", "operator")
    )
    untyped, untyped_children = container_with_children(
        35, closed=0, open_children=(36,), body=_typed("Cut.", None)
    )
    stranger, stranger_children = container_with_children(
        37, closed=0, open_children=(38,), body=_typed("Cut.", "person")
    )
    malformed, malformed_children = container_with_children(
        39, closed=0, open_children=(40,), body=_typed("Cut.", "agent", malformed=True)
    )
    nearer, nearer_children = container_with_children(
        41, closed=0, open_children=(42,), body=_typed("Cut.", "ruling")
    )
    first, first_children = container_with_children(
        50, closed=0, open_children=(51,), body=_typed("Cut.", None)
    )
    second, second_children = container_with_children(
        51, closed=0, open_children=(50,), body=_typed("Cut.", None)
    )
    members = (top, untyped, nearer, malformed, first, second)
    tasks = (
        board_issue(31, "Task 31", _typed("Ship 31.", None), kind=ItemKind.TASK),
        board_issue(32, "Task 32", _typed("Ship 32.", "agent"), kind=ItemKind.TASK),
        board_issue(33, "Task 33", _typed("Ship 33.", "operator"), author_is_member=False),
        board_issue(36, "Task 36", _typed("Ship 36.", None), kind=ItemKind.TASK),
        board_issue(38, "Task 38", _typed("Ship 38.", None), kind=ItemKind.TASK),
        board_issue(40, "Task 40", _typed("Ship 40.", None), kind=ItemKind.TASK),
        board_issue(42, "Task 42", _typed("Ship 42.", None), kind=ItemKind.TASK),
    )
    landing = workboard.PullRequest(
        900,
        "Lands it",
        f"Work-Item: #{LANDED_ITEM}\n\nCloses #{LANDED_ITEM}",
        "branch",
        "2026-08-21T00:00:00Z",
    )
    return FakeForge(
        board_issues=(
            *(replace(issue, author_is_member=True) for issue in members),
            stranger,
            *tasks,
        ),
        children={
            30: top_children,
            35: untyped_children,
            37: stranger_children,
            39: malformed_children,
            41: nearer_children,
            50: first_children,
            51: second_children,
        },
        board_merged_pull_requests=(landing,),
    )


def _board(capsys: pytest.CaptureFixture[str]) -> dict[str, list[dict[str, object]]]:
    return json.loads(run_cli(["board", "--json"], capsys).stdout)


def _callers(rows: list[dict[str, object]]) -> dict[object, tuple[object, object]]:
    return {row["number"]: (row["caller"], row["caller_item"]) for row in rows}


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(("number", "expected"), ITEM_CALLERS)
def test_an_item_reads_the_kind_of_its_own_table_or_its_nearest_containers(
    number: int,
    expected: tuple[str | None, int | None],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: BOARD-69, BOARD-70, BOARD-71, BOARD-72"""
    serve_forge(monkeypatch, _forge_of_every_case())

    callers = _callers(_board(capsys)["items"])

    assert callers[number] == expected


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("group", ["items", "ready_now", "stale", "recovery"])
def test_every_row_of_every_group_carries_both_keys(
    group: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-69 -- the group is not empty, and each row reads as its item does."""
    serve_forge(monkeypatch, _forge_of_every_case())
    expected = {param.values[0]: param.values[1] for param in ITEM_CALLERS}

    callers = _callers(_board(capsys)[group])

    assert callers
    assert callers == {number: expected[number] for number in callers}


@pytest.mark.usefixtures("github_world")
def test_a_kind_changes_neither_the_order_nor_the_actionability_of_the_board(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-73 -- two unlabelled items, the higher number typed `operator`."""
    serve_forge(
        monkeypatch,
        FakeForge(
            board_issues=(
                board_issue(41, "Task 41", _typed("Ship 41.", None)),
                board_issue(42, "Task 42", _typed("Ship 42.", "operator")),
            )
        ),
    )

    board = _board(capsys)
    picked = json.loads(run_cli(["next", "--json"], capsys).stdout)["number"]

    assert [row["number"] for row in board["items"]] == [41, 42]
    assert [row["number"] for row in board["ready_now"]] == [41, 42]
    assert [(row["actionable"], row["actionable_reason"]) for row in board["items"]] == [
        (True, None),
        (True, None),
    ]
    assert picked == 41


def test_a_state_ref_child_takes_the_kind_of_the_container_item_new_typed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: BOARD-69, BOARD-70 -- under the state-ref storage."""
    set_git_identity(monkeypatch)
    seeded = {"aco-000001.md": state_ref_body("Seeded.").encode()}
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, seeded)
    projection = ["--now", "Ready.", "--next", "Build it.", "--done-when", "Merged."]
    container = (
        run_cli(
            [
                "item",
                "new",
                "--title",
                "Epic",
                "--kind",
                "container",
                "--caller",
                "operator",
                *projection,
            ],
            capsys,
        )
        .expect_success()
        .strip()
    )
    child = (
        run_cli(["item", "new", "--title", "Child", "--parent", container, *projection], capsys)
        .expect_success()
        .strip()
    )

    callers = _callers(_board(capsys)["items"])

    container_number = items.item_number(container)
    assert callers == {
        1: (None, None),
        container_number: ("operator", container_number),
        items.item_number(child): ("operator", container_number),
    }
