"""Who each item of a board serves: the kind of its own `caller` table, else the nearest open
container's, found by one walk up the container chain. A table a non-member wrote and a body
that does not read give no kind and pass none down."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from .body import BodyReadState, ParsedBody
from .item_caller import CallerKind


@dataclass(frozen=True)
class EffectiveCaller:
    """A kind of caller and the number of the item whose block holds it."""

    kind: CallerKind
    item: int


class CallerSource(Protocol):
    """An item whose own table may name a kind."""

    @property
    def number(self) -> int: ...

    @property
    def author_is_member(self) -> bool: ...


def nearest_on_chain[Setting](
    start: int,
    own: Callable[[int], Setting | None],
    parsed_bodies: Mapping[int, ParsedBody],
    container_of: Mapping[int, int],
) -> Setting | None:
    """What `own` gives for the nearest item on `start`'s container chain that gives one.
    The walk ends at a body that does not read and at a cycle, giving nothing."""
    passed: set[int] = set()
    number: int | None = start
    while number is not None and number not in passed:
        passed.add(number)
        if parsed_bodies[number].read_state is BodyReadState.MALFORMED:
            return None
        setting = own(number)
        if setting is not None:
            return setting
        number = container_of.get(number)
    return None


def effective_callers(
    items: Sequence[CallerSource],
    parsed_bodies: Mapping[int, ParsedBody],
    container_of: Mapping[int, int],
) -> dict[int, EffectiveCaller]:
    """The caller of every item of `items` that has one; `container_of` maps an item to its
    open container. An item whose walk ends without a member's kind has no entry."""
    members = frozenset(item.number for item in items if item.author_is_member)

    def member_caller(number: int) -> EffectiveCaller | None:
        kind = parsed_bodies[number].caller
        return EffectiveCaller(kind, number) if kind is not None and number in members else None

    walks = {
        item.number: nearest_on_chain(item.number, member_caller, parsed_bodies, container_of)
        for item in items
    }
    return {number: caller for number, caller in walks.items() if caller is not None}
