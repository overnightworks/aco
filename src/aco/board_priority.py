"""What goes first on a board: each open item's level, its source, and the rank inside a level.

An item is `critical` by its own label or kind, `first` by a head's `priority:first` label on it
or its nearest open container, or by an effective caller `operator`, else `normal`. A blocker
takes the level of the open items it blocks. Pure: the forge and the state ref each fill the
labels, bodies and blockers this reads."""

from collections import deque
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .board_caller import EffectiveCaller, nearest_on_chain
from .body import ItemKind, ParsedBody
from .item_caller import CallerKind

CRITICAL_LABELS = ("security", "data", "ci")
FIRST_LABEL = "priority:first"

_CRITICAL_CATEGORY = 0
_BLOCKER_CATEGORY = 1
_COMPLETION_CATEGORY = 2
_UNLABELLED_CATEGORY = 3


class Level(StrEnum):
    CRITICAL = "critical"
    FIRST = "first"
    NORMAL = "normal"


class LevelSource(StrEnum):
    """Whose setting gave a `first` level."""

    HEAD = "head"
    CALLER = "caller"


@dataclass(frozen=True)
class ItemLevel:
    level: Level
    source: LevelSource | None

    @property
    def order(self) -> int:
        """0 for the level that goes first, rising to the one that goes last."""
        return _LEVELS_BEST_FIRST.index(self)


_CRITICAL = ItemLevel(Level.CRITICAL, None)
_FIRST_BY_HEAD = ItemLevel(Level.FIRST, LevelSource.HEAD)
_FIRST_BY_CALLER = ItemLevel(Level.FIRST, LevelSource.CALLER)
_NORMAL = ItemLevel(Level.NORMAL, None)
_LEVELS_BEST_FIRST = (_CRITICAL, _FIRST_BY_HEAD, _FIRST_BY_CALLER, _NORMAL)


class RankSource(Protocol):
    """An item the rank reads."""

    @property
    def number(self) -> int: ...

    @property
    def labels(self) -> tuple[str, ...]: ...

    @property
    def kind(self) -> ItemKind | None: ...


@dataclass(frozen=True)
class PriorityRank:
    """Where one item sits inside its level: its category, the bucket name `render` shows, and
    its order -- the critical label's place inside the critical category only, `0` elsewhere."""

    category: int
    bucket: str
    order: int


def level_order(level: Level, source: LevelSource | None) -> int:
    """`ItemLevel.order` of a level and source a `BoardItem` carries apart."""
    return ItemLevel(level, source).order


def _label_place(labels: tuple[str, ...], wanted: Sequence[str]) -> int | None:
    """The place in `wanted` of the first-placed of `labels`, matched in any case."""
    folded = [label.casefold() for label in wanted]
    matches = (folded.index(label) for label in map(str.casefold, labels) if label in folded)
    return min(matches, default=None)


def _critical_place(labels: tuple[str, ...], kind: ItemKind | None) -> int | None:
    """An item's place among the critical ones: its critical label's place, a Bug's the one
    after the last label; `None` when it is not critical."""
    place = _label_place(labels, CRITICAL_LABELS)
    if place is None and kind is ItemKind.BUG:
        return len(CRITICAL_LABELS)
    return place


def _lifted(
    own: Mapping[int, ItemLevel], local_blockers: Mapping[int, Collection[int]]
) -> dict[int, ItemLevel]:
    """`own`, each blocker raised to the best level among the items it blocks, by passes from
    the best level down; only a strict raise is queued, so a cycle ends."""
    levels = dict(own)
    for source_level in _LEVELS_BEST_FIRST[:-1]:
        queue = deque(number for number, level in levels.items() if level == source_level)
        while queue:
            for blocker in local_blockers.get(queue.popleft(), ()):
                current = levels.get(blocker)
                if current is not None and current.order > source_level.order:
                    levels[blocker] = source_level
                    queue.append(blocker)
    return levels


def item_levels(
    items: Sequence[RankSource],
    parsed_bodies: Mapping[int, ParsedBody],
    container_of: Mapping[int, int],
    callers: Mapping[int, EffectiveCaller],
    local_blockers: Mapping[int, Collection[int]],
) -> dict[int, ItemLevel]:
    """The level of every item of `items`. `container_of` maps an item to its open container,
    `callers` is `board_caller.effective_callers`' answer and `local_blockers` maps an item to
    the numbers of the open items of this board that block it."""
    labels = {item.number: item.labels for item in items}

    def head_set(number: int) -> int | None:
        return number if _label_place(labels[number], (FIRST_LABEL,)) is not None else None

    own: dict[int, ItemLevel] = {}
    for item in items:
        caller = callers.get(item.number)
        if _critical_place(item.labels, item.kind) is not None:
            own[item.number] = _CRITICAL
        elif nearest_on_chain(item.number, head_set, parsed_bodies, container_of) is not None:
            own[item.number] = _FIRST_BY_HEAD
        elif caller is not None and caller.kind is CallerKind.OPERATOR:
            own[item.number] = _FIRST_BY_CALLER
        else:
            own[item.number] = _NORMAL
    return _lifted(own, local_blockers)


def priority_rank(
    labels: tuple[str, ...],
    unblocks_count: int,
    *,
    kind: ItemKind | None,
    completes_container: bool,
) -> PriorityRank:
    """Where an item sits inside its level: its critical label or a Bug's native kind
    (category 0, competing by score among themselves); a blocker (1); a container's last open
    child once a sibling has closed (2); the rest (3)."""
    place = _critical_place(labels, kind)
    if place is not None:
        bucket = CRITICAL_LABELS[place] if place < len(CRITICAL_LABELS) else "bug"
        return PriorityRank(_CRITICAL_CATEGORY, bucket, place)
    if unblocks_count:
        return PriorityRank(_BLOCKER_CATEGORY, "blocker", 0)
    if completes_container:
        return PriorityRank(_COMPLETION_CATEGORY, "last-child", 0)
    return PriorityRank(_UNLABELLED_CATEGORY, "unlabelled", 0)
