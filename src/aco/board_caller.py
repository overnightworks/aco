"""Who each item of a board serves: the kind of its own `caller` table, else the nearest open
container's, found by one walk up the container chain. A table a non-member wrote and a body
that does not read give no kind and pass none down."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from .body import BodyReadState, ParsedBody


@dataclass(frozen=True)
class EffectiveCaller:
    """A kind of caller and the number of the item whose block holds it."""

    kind: str
    item: int


class CallerSource(Protocol):
    """An item whose own table may name a kind."""

    @property
    def number(self) -> int: ...

    @property
    def author_is_member(self) -> bool: ...


def _walk(
    start: int,
    parsed_bodies: Mapping[int, ParsedBody],
    members: frozenset[int],
    container_of: Mapping[int, int],
) -> EffectiveCaller | None:
    passed: set[int] = set()
    number: int | None = start
    while number is not None and number not in passed:
        passed.add(number)
        parsed = parsed_bodies[number]
        if parsed.read_state is BodyReadState.MALFORMED:
            return None
        if parsed.caller is not None and number in members:
            return EffectiveCaller(parsed.caller, number)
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
    walks = {
        item.number: _walk(item.number, parsed_bodies, members, container_of) for item in items
    }
    return {number: caller for number, caller in walks.items() if caller is not None}
