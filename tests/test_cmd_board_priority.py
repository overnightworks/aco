"""`aco board --json` gives every item a level and orders by it, and an item's caller gives no
level (`docs/specs/next.spec.md` NEXT-78..87, `docs/specs/board.spec.md` BOARD-73, BOARD-74). The
forge is the only fake."""

from dataclasses import dataclass, replace

import pytest
from board_fixtures import (
    block_dependency,
    board_issue,
    typed_body,
    typed_container,
)
from board_json import board_json
from github_fixtures import FakeForge, serve_forge

from aco import forge_records

pytestmark = pytest.mark.integration


FIRST_LABEL = "priority:first"

Row = tuple[int, str, int]


@dataclass(frozen=True)
class _World:
    """A forge and the board it gives, as `(number, priority_level, priority_category)` in
    `items`' order."""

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
) -> forge_records.Issue:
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
) -> tuple[forge_records.Issue, forge_records.ChildList]:
    container, children = typed_container(number, open_children, kind)
    return replace(container, labels=labels), children


def _blocked_by(number: int, blocker: int) -> dict[int, tuple[forge_records.IssueDependency, ...]]:
    return {number: (block_dependency(blocker),)}


def _operator_item_beside_a_blocker() -> _World:
    """`#10` blocks `#11`; `#12`'s caller is `operator`."""
    return _World(
        FakeForge(
            board_issues=(
                _task(10, open_dependents=1),
                _task(11, blocked_by_count=1),
                _task(12, "operator"),
            ),
            board_dependencies=_blocked_by(11, 10),
        ),
        [(10, "normal", 1), (11, "normal", 3), (12, "normal", 3)],
    )


def _operator_container() -> _World:
    """Untyped `#29` beside container `#30`, whose caller is `operator`, and its child `#31`."""
    container, children = _container(30, (31,), "operator")
    return _World(
        FakeForge(board_issues=(_task(29), container, _task(31)), children={30: children}),
        [(29, "normal", 3), (30, "normal", 3), (31, "normal", 3)],
    )


def _labelled_container() -> _World:
    container, children = _container(40, (41,), None, labels=(FIRST_LABEL,))
    return _World(
        FakeForge(board_issues=(container, _task(41), _task(42)), children={40: children}),
        [(40, "first", 3), (41, "first", 3), (42, "normal", 3)],
    )


def _operator_item_beside_a_label() -> _World:
    return _World(
        FakeForge(board_issues=(_task(70, "operator"), _task(71, labels=(FIRST_LABEL,)))),
        [(71, "first", 3), (70, "normal", 3)],
    )


def _blocker_of_a_blocked_labelled_item() -> _World:
    """`#80` blocks the labelled `#81`; `#82` is a free labelled item."""
    return _World(
        FakeForge(
            board_issues=(
                _task(80, open_dependents=1),
                _task(81, labels=(FIRST_LABEL,), blocked_by_count=1),
                _task(82, labels=(FIRST_LABEL,)),
            ),
            board_dependencies=_blocked_by(81, 80),
        ),
        [(80, "first", 1), (81, "first", 3), (82, "first", 3)],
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
        [(90, "critical", 0), (91, "critical", 1), (92, "normal", 1), (93, "normal", 3)],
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
        [(101, "normal", 1), (100, "normal", 3), (102, "normal", 3)],
    )


def _foreign_blocker_beside_a_local_item() -> _World:
    """`#130` is labelled and blocked by `example/elsewhere#5`; a local `#5` blocks nothing."""
    return _World(
        FakeForge(
            board_issues=(_task(130, labels=(FIRST_LABEL,), blocked_by_count=1), _task(5)),
            board_dependencies={130: (block_dependency(5, repository="example/elsewhere"),)},
        ),
        [(130, "first", 3), (5, "normal", 3)],
    )


WORLDS = {
    "operator-item-ranks-behind-an-untyped-blocker": _operator_item_beside_a_blocker(),
    "operator-container-lifts-nothing": _operator_container(),
    "container-label-reaches-its-child": _labelled_container(),
    "label-on-a-non-members-issue-counts": _World(
        FakeForge(board_issues=(_task(50, labels=(FIRST_LABEL,), member=False), _task(51))),
        [(50, "first", 3), (51, "normal", 3)],
    ),
    "label-outranks-an-operator-item": _operator_item_beside_a_label(),
    "blocker-of-a-blocked-labelled-item-ranks-above-a-free-labelled-item": (
        _blocker_of_a_blocked_labelled_item()
    ),
    "blocker-of-a-critical-item-ranks-after-it-and-above-other-blockers": (
        _blocker_of_a_critical_item()
    ),
    "untyped-board-keeps-its-order": _board_nobody_typed(),
    "foreign-blocker-does-not-lift-a-local-item-of-its-number": (
        _foreign_blocker_beside_a_local_item()
    ),
}


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("world", WORLDS.values(), ids=WORLDS.keys())
def test_the_board_gives_each_item_its_level_and_orders_by_it(
    world: _World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-79, NEXT-80, NEXT-81, NEXT-82, NEXT-83, NEXT-84, NEXT-85, BOARD-73."""
    serve_forge(monkeypatch, world.forge)

    items = board_json(capsys)["items"]

    assert [
        (row["number"], row["priority_level"], row["priority_category"]) for row in items
    ] == world.expected


@pytest.mark.usefixtures("github_world")
def test_the_level_key_stands_before_the_category_in_every_row(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-74."""
    serve_forge(monkeypatch, WORLDS["label-outranks-an-operator-item"].forge)

    board = board_json(capsys)

    names = [list(row)[list(row).index("priority_level") :][:3] for row in board["ready_now"]]
    assert names == [["priority_level", "priority_category", "priority_bucket"]] * 2
