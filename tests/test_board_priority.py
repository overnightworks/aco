"""The level of every open item and the rank inside it (`docs/specs/next.spec.md`, NEXT-78..87),
decided without a forge or a state ref."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest
from board_fixtures import complete_contract, typed_body

from aco import board_priority
from aco.board_caller import EffectiveCaller
from aco.body import ItemKind, ParsedBody, parse_body
from aco.item_caller import CallerKind

pytestmark = pytest.mark.imports_adapter


Outcome = tuple[str, str | None]
NORMAL: Outcome = ("normal", None)
CRITICAL: Outcome = ("critical", None)
FIRST_BY_HEAD: Outcome = ("first", "head")
FIRST_BY_CALLER: Outcome = ("first", "caller")


@dataclass(frozen=True)
class _Item:
    number: int
    labels: tuple[str, ...] = ()
    kind: ItemKind | None = None


@dataclass(frozen=True)
class _Board:
    """Items and what the board derives for them: each item's open container, its effective
    caller (the number is the item whose block holds it), its open blockers, and the items
    whose body does not read."""

    items: tuple[_Item, ...]
    container_of: Mapping[int, int] = field(default_factory=dict)
    caller_of: Mapping[int, CallerKind] = field(default_factory=dict)
    blockers_of: Mapping[int, tuple[int, ...]] = field(default_factory=dict)
    malformed: frozenset[int] = frozenset()

    def levels(self) -> dict[int, Outcome]:
        bodies: dict[int, ParsedBody] = {
            item.number: (
                parse_body(typed_body("Ship.", None, malformed=True))
                if item.number in self.malformed
                else parse_body(complete_contract("Ship."))
            )
            for item in self.items
        }
        callers = {number: EffectiveCaller(kind, number) for number, kind in self.caller_of.items()}
        levels = board_priority.item_levels(
            self.items, bodies, self.container_of, callers, self.blockers_of
        )
        return {number: (level.level, level.source) for number, level in levels.items()}


def _single(item: _Item, caller: CallerKind | None = None) -> _Board:
    return _Board((item,), caller_of={} if caller is None else {item.number: caller})


OWN_LEVELS = {
    "security-label-is-critical": (_single(_Item(1, ("security",))), {1: CRITICAL}),
    "uppercase-Data-is-critical": (_single(_Item(1, ("Data",))), {1: CRITICAL}),
    "bug-with-operator-caller-is-critical": (
        _single(_Item(1, kind=ItemKind.BUG), CallerKind.OPERATOR),
        {1: CRITICAL},
    ),
    "operator-caller-is-first-by-caller": (
        _single(_Item(1), CallerKind.OPERATOR),
        {1: FIRST_BY_CALLER},
    ),
    "inherited-operator-caller-is-first-by-caller": (
        _Board(
            (_Item(1, kind=ItemKind.CONTAINER), _Item(2)),
            container_of={2: 1},
            caller_of={1: CallerKind.OPERATOR, 2: CallerKind.OPERATOR},
        ),
        {1: FIRST_BY_CALLER, 2: FIRST_BY_CALLER},
    ),
    "own-label-is-first-by-head": (_single(_Item(1, ("priority:first",))), {1: FIRST_BY_HEAD}),
    "uppercase-Priority-First-label-is-first-by-head": (
        _single(_Item(1, ("Priority:First",))),
        {1: FIRST_BY_HEAD},
    ),
    "container-label-reaches-its-child": (
        _Board((_Item(1, ("priority:first",), ItemKind.CONTAINER), _Item(2)), container_of={2: 1}),
        {1: FIRST_BY_HEAD, 2: FIRST_BY_HEAD},
    ),
    "label-and-operator-caller-is-first-by-head": (
        _single(_Item(1, ("priority:first",)), CallerKind.OPERATOR),
        {1: FIRST_BY_HEAD},
    ),
    "critical-label-on-a-container-does-not-reach-its-child": (
        _Board((_Item(1, ("security",), ItemKind.CONTAINER), _Item(2)), container_of={2: 1}),
        {1: CRITICAL, 2: NORMAL},
    ),
    "label-on-a-malformed-container-passes-nothing": (
        _Board(
            (_Item(1, ("priority:first",), ItemKind.CONTAINER), _Item(2)),
            container_of={2: 1},
            malformed=frozenset({1}),
        ),
        {1: NORMAL, 2: NORMAL},
    ),
    "ruling-caller-is-normal": (_single(_Item(1), CallerKind.RULING), {1: NORMAL}),
    "agent-caller-is-normal": (_single(_Item(1), CallerKind.AGENT), {1: NORMAL}),
    "incident-caller-is-normal": (_single(_Item(1), CallerKind.INCIDENT), {1: NORMAL}),
    "person-caller-is-normal": (_single(_Item(1), CallerKind.PERSON), {1: NORMAL}),
    "no-caller-is-normal": (_single(_Item(1)), {1: NORMAL}),
}


def _wish_and_blocker(wish_level: _Item, caller: CallerKind | None = None) -> _Board:
    """Item 1 blocks `wish_level`, numbered 2."""
    return _Board(
        (_Item(1), wish_level),
        caller_of={} if caller is None else {2: caller},
        blockers_of={2: (1,)},
    )


LIFTS = {
    "blocker-of-a-wish-is-first-by-caller": (
        _wish_and_blocker(_Item(2), CallerKind.OPERATOR),
        {1: FIRST_BY_CALLER, 2: FIRST_BY_CALLER},
    ),
    "blocker-of-a-labelled-item-is-first-by-head": (
        _wish_and_blocker(_Item(2, ("priority:first",))),
        {1: FIRST_BY_HEAD, 2: FIRST_BY_HEAD},
    ),
    "chain-of-two-blockers-is-lifted": (
        _Board(
            (_Item(1), _Item(2), _Item(3, ("priority:first",))),
            blockers_of={3: (2,), 2: (1,)},
        ),
        {1: FIRST_BY_HEAD, 2: FIRST_BY_HEAD, 3: FIRST_BY_HEAD},
    ),
    "blocker-of-a-critical-item-is-critical": (
        _wish_and_blocker(_Item(2, ("ci",))),
        {1: CRITICAL, 2: CRITICAL},
    ),
    "blocker-of-a-wish-and-a-labelled-item-takes-the-head-source": (
        _Board(
            (_Item(1), _Item(2), _Item(3, ("priority:first",))),
            caller_of={2: CallerKind.OPERATOR},
            blockers_of={2: (1,), 3: (1,)},
        ),
        {1: FIRST_BY_HEAD, 2: FIRST_BY_CALLER, 3: FIRST_BY_HEAD},
    ),
    "a-blocker-keeps-a-better-level-of-its-own": (
        _Board((_Item(1, ("security",)), _Item(2, ("priority:first",))), blockers_of={2: (1,)}),
        {1: CRITICAL, 2: FIRST_BY_HEAD},
    ),
    "two-normal-items-blocking-each-other-stay-normal": (
        _Board((_Item(1), _Item(2)), blockers_of={1: (2,), 2: (1,)}),
        {1: NORMAL, 2: NORMAL},
    ),
    "a-cycle-with-a-wish-is-lifted-once": (
        _Board(
            (_Item(1), _Item(2)),
            caller_of={2: CallerKind.OPERATOR},
            blockers_of={1: (2,), 2: (1,)},
        ),
        {1: FIRST_BY_CALLER, 2: FIRST_BY_CALLER},
    ),
    "no-edge-no-lift": (
        _Board((_Item(1), _Item(2, ("priority:first",)))),
        {1: NORMAL, 2: FIRST_BY_HEAD},
    ),
    "a-blocker-that-is-not-an-open-item-lifts-nothing": (
        _Board((_Item(2, ("priority:first",)),), blockers_of={2: (900,)}),
        {2: FIRST_BY_HEAD},
    ),
}


LEVELS = OWN_LEVELS | LIFTS


@pytest.mark.parametrize(("board", "expected"), LEVELS.values(), ids=LEVELS.keys())
def test_an_items_level_is_its_own_or_the_highest_it_blocks(
    board: _Board, expected: dict[int, Outcome]
) -> None:
    """Spec: NEXT-78, NEXT-79, NEXT-80, NEXT-81, NEXT-82, NEXT-83, NEXT-84."""
    assert board.levels() == expected


SUB_ORDERS = {
    "security-label": (("security",), 0, None, False, (0, "security", 0)),
    "uppercase-Data-label": (("Data",), 0, None, False, (0, "data", 1)),
    "ci-label": (("ci",), 0, None, False, (0, "ci", 2)),
    "bug-after-the-critical-labels": ((), 0, ItemKind.BUG, False, (0, "bug", 3)),
    "critical-label-on-a-bug-keeps-the-labels-place": (
        ("data",),
        0,
        ItemKind.BUG,
        False,
        (0, "data", 1),
    ),
    "critical-label-before-a-blocker": (("ci",), 2, None, False, (0, "ci", 2)),
    "blocker": ((), 2, None, False, (1, "blocker", 0)),
    "blocker-before-a-last-child": ((), 1, None, True, (1, "blocker", 0)),
    "last-child": ((), 0, None, True, (2, "last-child", 0)),
    "label-that-is-no-critical-label": (("product",), 0, None, False, (3, "unlabelled", 0)),
    "nothing": ((), 0, None, False, (3, "unlabelled", 0)),
}


@pytest.mark.parametrize(
    ("labels", "unblocks_count", "kind", "completes_container", "expected"),
    SUB_ORDERS.values(),
    ids=SUB_ORDERS.keys(),
)
def test_inside_a_level_critical_goes_first_then_a_blocker_then_a_last_child_then_the_rest(
    labels: tuple[str, ...],
    unblocks_count: int,
    kind: ItemKind | None,
    completes_container: bool,
    expected: tuple[int, str, int],
) -> None:
    """Spec: NEXT-86, NEXT-87, BOARD-76."""
    rank = board_priority.priority_rank(
        labels, unblocks_count, kind=kind, completes_container=completes_container
    )
    ranked = (rank.category, rank.bucket, rank.order)

    assert ranked == expected


def test_levels_go_critical_then_first_by_head_then_first_by_caller_then_normal() -> None:
    """Spec: NEXT-85."""
    levels = (
        (board_priority.Level.NORMAL, None),
        (board_priority.Level.FIRST, board_priority.LevelSource.CALLER),
        (board_priority.Level.CRITICAL, None),
        (board_priority.Level.FIRST, board_priority.LevelSource.HEAD),
    )

    ordered = sorted(levels, key=lambda level: board_priority.level_order(*level))

    assert ordered == [
        (board_priority.Level.CRITICAL, None),
        (board_priority.Level.FIRST, board_priority.LevelSource.HEAD),
        (board_priority.Level.FIRST, board_priority.LevelSource.CALLER),
        (board_priority.Level.NORMAL, None),
    ]
