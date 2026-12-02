"""`aco board --json` gives every item a level and its source, and orders by it
(`specs/next.spec.md` NEXT-78..81, `specs/board.spec.md` BOARD-73..75). The forge is the only
fake."""

import json
from dataclasses import dataclass, replace

import pytest
from board_fixtures import (
    block_dependency,
    board_issue,
    typed_body,
    typed_container,
)
from cli_fixtures import run_cli
from github_fixtures import FakeForge, serve_forge

from aco import workboard

FIRST_LABEL = "priority:first"

Row = tuple[int, str, str | None, int]


@dataclass(frozen=True)
class _World:
    """A forge and the board it gives, as `(number, priority_level, priority_source,
    priority_category)` in `items`' order."""

    forge: FakeForge
    expected: list[Row]


def _task(
    number: int,
    kind: str | None = None,
    *,
    labels: tuple[str, ...] = (),
    member: bool = True,
    blocked_by_count: int = 0,
    open_dependents: int = 0,
) -> workboard.Issue:
    return board_issue(
        number,
        f"Task {number}",
        typed_body(f"Ship {number}.", kind),
        labels=labels,
        author_is_member=member,
        blocked_by_count=blocked_by_count,
        open_dependents=open_dependents,
    )


def _container(
    number: int,
    open_children: tuple[int, ...],
    kind: str | None,
    *,
    labels: tuple[str, ...] = (),
    member: bool = True,
    malformed: bool = False,
) -> tuple[workboard.Issue, workboard.ChildList]:
    container, children = typed_container(number, open_children, kind, malformed=malformed)
    return replace(container, labels=labels, author_is_member=member), children


def _blocked_by(number: int, blocker: int) -> dict[int, tuple[workboard.IssueDependency, ...]]:
    return {number: (block_dependency(blocker),)}


def _wish_beside_a_blocker() -> _World:
    """`#10` blocks `#11`; `#12` is a wish."""
    return _World(
        FakeForge(
            board_issues=(
                _task(10, open_dependents=1),
                _task(11, blocked_by_count=1),
                _task(12, "operator"),
            ),
            board_dependencies=_blocked_by(11, 10),
        ),
        [(12, "first", "caller", 3), (10, "normal", None, 1), (11, "normal", None, 3)],
    )


def _wish_container() -> _World:
    container, children = _container(30, (31,), "operator")
    return _World(
        FakeForge(board_issues=(container, _task(31), _task(32)), children={30: children}),
        [(30, "first", "caller", 3), (31, "first", "caller", 3), (32, "normal", None, 3)],
    )


def _labelled_container() -> _World:
    container, children = _container(40, (41,), None, labels=(FIRST_LABEL,))
    return _World(
        FakeForge(board_issues=(container, _task(41), _task(42)), children={40: children}),
        [(40, "first", "head", 3), (41, "first", "head", 3), (42, "normal", None, 3)],
    )


def _wish_beside_a_label() -> _World:
    return _World(
        FakeForge(board_issues=(_task(70, "operator"), _task(71, labels=(FIRST_LABEL,)))),
        [(71, "first", "head", 3), (70, "first", "caller", 3)],
    )


def _blocker_of_a_blocked_wish() -> _World:
    """`#80` blocks the wish `#81`; `#82` is a free wish."""
    return _World(
        FakeForge(
            board_issues=(
                _task(80, open_dependents=1),
                _task(81, "operator", blocked_by_count=1),
                _task(82, "operator"),
            ),
            board_dependencies=_blocked_by(81, 80),
        ),
        [(80, "first", "caller", 1), (81, "first", "caller", 3), (82, "first", "caller", 3)],
    )


def _blocker_of_a_critical_item() -> _World:
    """`#91` blocks the security item `#90`; `#92` blocks `#93`, neither critical."""
    return _World(
        FakeForge(
            board_issues=(
                _task(90, labels=("security",), blocked_by_count=1),
                _task(91, open_dependents=1),
                _task(92, open_dependents=1),
                _task(93, blocked_by_count=1),
            ),
            board_dependencies=_blocked_by(90, 91) | _blocked_by(93, 92),
        ),
        [
            (90, "critical", None, 0),
            (91, "critical", None, 1),
            (92, "normal", None, 1),
            (93, "normal", None, 3),
        ],
    )


def _board_nobody_typed() -> _World:
    """`#101` blocks `#102`; `#100` is plain."""
    return _World(
        FakeForge(
            board_issues=(
                _task(100),
                _task(101, open_dependents=1),
                _task(102, blocked_by_count=1),
            ),
            board_dependencies=_blocked_by(102, 101),
        ),
        [(101, "normal", None, 1), (100, "normal", None, 3), (102, "normal", None, 3)],
    )


def _blocked_wish(blocker: workboard.IssueDependency) -> _World:
    return _World(
        FakeForge(
            board_issues=(_task(130, "operator", blocked_by_count=1),),
            board_dependencies={130: (blocker,)},
        ),
        [(130, "first", "caller", 3)],
    )


def _stranger_container() -> _World:
    container, children = _container(120, (121,), "operator", member=False)
    return _World(
        FakeForge(board_issues=(container, _task(121)), children={120: children}),
        [(120, "normal", None, 3), (121, "normal", None, 3)],
    )


def _malformed_container() -> _World:
    container, children = _container(60, (61,), "operator", malformed=True)
    return _World(
        FakeForge(board_issues=(container, _task(61)), children={60: children}),
        [(61, "normal", None, 3), (60, "normal", None, 3)],
    )


WORLDS = {
    "wish-outranks-a-higher-scoring-untyped-blocker": _wish_beside_a_blocker(),
    "child-of-an-operator-container-is-first": _wish_container(),
    "container-label-reaches-its-child": _labelled_container(),
    "label-on-a-non-members-issue-counts": _World(
        FakeForge(board_issues=(_task(50, labels=(FIRST_LABEL,), member=False), _task(51))),
        [(50, "first", "head", 3), (51, "normal", None, 3)],
    ),
    "child-of-a-malformed-operator-container-is-normal": _malformed_container(),
    "label-outranks-an-operator-wish": _wish_beside_a_label(),
    "blocker-of-a-blocked-wish-ranks-above-a-free-wish": _blocker_of_a_blocked_wish(),
    "blocker-of-a-critical-item-ranks-after-it-and-above-other-blockers": (
        _blocker_of_a_critical_item()
    ),
    "untyped-board-keeps-its-order": _board_nobody_typed(),
    "non-members-own-operator-table-ranks-normal": _World(
        FakeForge(board_issues=(_task(110, "operator", member=False), _task(111))),
        [(110, "normal", None, 3), (111, "normal", None, 3)],
    ),
    "child-of-a-non-members-operator-container-ranks-normal": _stranger_container(),
    "pull-request-blocker-lifts-nothing": _blocked_wish(
        block_dependency(900, is_pull_request=True)
    ),
    "foreign-blocker-lifts-nothing": _blocked_wish(
        block_dependency(5, repository="example/elsewhere")
    ),
}


def _board(capsys: pytest.CaptureFixture[str]) -> dict[str, list[dict[str, object]]]:
    return json.loads(run_cli(["board", "--json"], capsys).stdout)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("world", WORLDS.values(), ids=WORLDS.keys())
def test_the_board_orders_by_level_and_names_each_items_source(
    world: _World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-78, NEXT-79, NEXT-80, NEXT-81, BOARD-71."""
    serve_forge(monkeypatch, world.forge)

    items = _board(capsys)["items"]

    assert [
        (row["number"], row["priority_level"], row["priority_source"], row["priority_category"])
        for row in items
    ] == world.expected


@pytest.mark.usefixtures("github_world")
def test_the_level_keys_stand_before_the_category_in_every_row(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-74, BOARD-75."""
    serve_forge(monkeypatch, WORLDS["label-outranks-an-operator-wish"].forge)

    board = _board(capsys)

    names = [list(row)[list(row).index("priority_level") :][:3] for row in board["ready_now"]]
    assert names == [["priority_level", "priority_source", "priority_category"]] * 2


@pytest.mark.usefixtures("github_world")
def test_a_wish_goes_first_on_the_board_and_in_next_and_stays_as_actionable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-73, NEXT-78 -- two unlabelled items, the higher number typed `operator`."""
    serve_forge(monkeypatch, FakeForge(board_issues=(_task(41), _task(42, "operator"))))

    board = _board(capsys)
    picked = json.loads(run_cli(["next", "--json"], capsys).stdout)["number"]

    assert [row["number"] for row in board["items"]] == [42, 41]
    assert {
        row["number"]: (row["actionable"], row["actionable_reason"]) for row in board["items"]
    } == {41: (True, None), 42: (True, None)}
    assert picked == 42
