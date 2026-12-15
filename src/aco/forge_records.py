"""The forge's issue and pull request records, and the blocker facts read off them."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from . import protocol
from .body import ContractDefect, ItemKind


@dataclass(frozen=True)
class Issue:
    number: int
    title: str
    labels: tuple[str, ...]
    body: str
    created_at: str
    updated_at: str
    kind: ItemKind | None = None
    children_closed: int | None = None
    children_total: int | None = None
    blocked_by_count: int = 0
    # Open items in any repository that name this one as a blocker, filled by each store.
    open_dependents: int = 0
    # Whether a writer of the repository wrote it; a store that does not say counts as no member's.
    author_is_member: bool = False
    # Why the store could not read this item at all: the board names this defect instead of
    # parsing `body`, and the item's other fields are only what could still be read.
    unreadable: ContractDefect | None = None
    parent: IssueReference | None = None
    is_open: bool = True

    @property
    def has_open_child(self) -> bool:
        """Whether the forge's own child summary counts an open child."""
        return self.children_total is not None and self.children_closed != self.children_total


class BlockerState(StrEnum):
    """The state of one `blocked_by` dependency GitHub returns for an item."""

    OPEN = "open"
    CLOSED = "closed"


class ChildState(StrEnum):
    """The two states a sub-issue can be in.

    Its own enum, not the dependency relation's `BlockerState`: the two are
    separate port operations with separate response shapes, and the adapter
    fails loud on any state string it does not recognize -- which is exactly
    what the parent's open-children reading has always required, since an
    unrecognized state must never make a parent look childless.
    """

    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True)
class ChildItem:
    """One sub-issue, as the port returns it and as the board shows it.

    `blocked_by` is empty at the port boundary -- the adapter cannot know it -- and `build_board`
    fills it for open children from the dependencies it already read, with no extra request.
    """

    number: int
    state: ChildState
    title: str
    blocked_by: tuple[IssueReference, ...] = ()


@dataclass(frozen=True)
class ForeignChild:
    """One sub-issue recorded in another repository: it counts toward its container's
    progress and keeps it open, but this repository can neither list, rank nor claim it."""

    reference: IssueReference
    state: ChildState


ChildList = tuple[ChildItem | ForeignChild, ...]


def local_children(children: ChildList) -> tuple[ChildItem, ...]:
    return tuple(child for child in children if isinstance(child, ChildItem))


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    body: str
    head_ref_name: str
    merged_at: str | None = None


@dataclass(frozen=True)
class IssueReference:
    """One issue, always qualified: a same-repository `#n` is resolved at parse time."""

    repository: str
    number: int

    def __str__(self) -> str:
        return f"{self.repository}#{self.number}"


@dataclass(frozen=True)
class IssueDependency:
    """One `blocked_by` relation GitHub itself records for an issue -- same- or foreign-repository,
    open or closed. The board reads these, not a `Blocked by:` section."""

    reference: IssueReference
    state: BlockerState
    closed_at: datetime | None = None


def _blocker_sort_key(reference: IssueReference, repository: str) -> tuple[int, str, int]:
    """Local references first, ascending by number; foreign references after them, ascending
    by `(repository, number)` -- read off the typed reference, never re-parsed from a label."""
    return (0 if reference.repository == repository else 1, reference.repository, reference.number)


@dataclass(frozen=True)
class ParentIssue:
    """The issue GitHub records as an item's parent through its sub-issue relation."""

    reference: IssueReference
    body: str
    kind: ItemKind | None = None

    def sits_in(self, repository: str) -> bool:
        """Whether the parent lives in `repository`; another repository closes it itself."""
        return self.reference.repository == repository


def open_dependency_blockers(
    dependencies: tuple[IssueDependency, ...], repository: str
) -> tuple[IssueReference, ...]:
    """An item's `open_blockers`: every open `blocked_by`
    dependency GitHub records for it, same- or foreign-repository, issue or
    pull request alike."""
    references = (
        dependency.reference for dependency in dependencies if dependency.state is BlockerState.OPEN
    )
    return tuple(sorted(references, key=lambda reference: _blocker_sort_key(reference, repository)))


def dependency_freed_on(
    dependencies: tuple[IssueDependency, ...], repository: str
) -> datetime | None:
    """An item's `freed_on`: only same-repository dependencies can free an item -- a foreign one,
    open or closed, is dropped here and never blocks it on its own repository being unreachable."""
    local = tuple(
        dependency for dependency in dependencies if dependency.reference.repository == repository
    )
    if not local or any(dependency.state is not BlockerState.CLOSED for dependency in local):
        return None
    return max(
        (dependency.closed_at for dependency in local if dependency.closed_at is not None),
        default=None,
    )


def has_label(labels: tuple[str, ...], label: str) -> bool:
    return any(item.casefold() == label.casefold() for item in labels)


def open_children(children: ChildList) -> ChildList:
    return tuple(child for child in children if child.state is ChildState.OPEN)


def board_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise protocol.ClaimError("GitHub returned a malformed board timestamp") from error
    if parsed.tzinfo is None:
        raise protocol.ClaimError("GitHub returned a malformed board timestamp")
    return parsed.astimezone(UTC)


def freed_item_numbers(
    dependencies: Mapping[int, tuple[IssueDependency, ...]],
    landed: IssueReference,
) -> tuple[int, ...]:
    """Open items whose last open blocker was `landed`: every
    local `blocked_by` dependency of the item is now closed, `landed` was
    one of them, and nothing else -- local or foreign -- still blocks it.
    Reuses `open_dependency_blockers`/`dependency_freed_on`,
    the same per-item blocker facts `cmd_check._issue_check`'s own refusal already
    reads, rather than re-deriving them from `Board`'s aggregate fields:
    those only ever describe the *currently* open issues, so a landed
    item's own `blocked_by` reference disappears from them the moment it
    closes -- exactly the fact this needs to name who it freed. `dependencies`
    comes from `claim_release._release_landing`'s one relations read, shared with
    `board_read.build_board`, rather than a second one over the same candidates.
    """
    repository = landed.repository
    freed: list[int] = []
    for number, local in dependencies.items():
        if dependency_freed_on(local, repository) is None:
            continue
        if open_dependency_blockers(local, repository):
            continue
        if landed in {dependency.reference for dependency in local}:
            freed.append(number)
    return tuple(sorted(freed))
