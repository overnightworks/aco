"""Next planning: the action `next` recommends and the sets it projects from the board."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace

from . import board_priority, forge_records, items, protocol
from .advice import WHOLE_PLACEHOLDER, AdviceOption, pull_command
from .body import BodyReadState, ItemKind, SliceRow, Storage, parse_body
from .claim_names import claim_holder_key
from .container_verdict import (
    CloseVerdict,
    CutVerdict,
    childless_container_verdict,
)
from .forge_records import ChildList, ParentIssue
from .workboard import Board, BoardItem, ContainerProgress, UncutSlices


def _buildable(item: BoardItem) -> bool:
    """Whether `item` names a path `claim`/`start` could actually claim right
    now: actionable, and naming either a top-level `scope` or at
    least one `[[slice]]` row to cut one from. `next`'s own top action still
    picks a scopeless, sliceless item -- printed `scope unknown` rather than
    refused (NEXT-03) -- so this predicate is asked only by the claim/start
    precedence check (`highest_scored_actionable`), never folded into
    `actionable`/`ready_now` themselves."""
    return item.actionable and (item.scope is not None or item.has_slices)


def highest_scored_actionable(board: Board) -> BoardItem | None:
    """The highest-ranked buildable row `claim`/`start`'s precedence check (CLM-08) compares
    its target against: the first buildable element of `ready_now`, which `build_board` orders
    by `board_rank`. An actionable item naming neither `scope` nor a slice row is one `next`
    still recommends (`scope unknown`), but claiming past it costs no `--out-of-order`."""
    return next((item for item in board.ready_now if _buildable(item)), None)


@dataclass(frozen=True)
class WorkItemAction:
    """Claim `item` -- `next`'s target. `scope` is the paths that
    claim occupies: the item's own top-level `scope`, else its one
    `[[slice]]` row's, else `None`, unknown."""

    item: BoardItem
    scope: tuple[str, ...] | None


@dataclass(frozen=True)
class CutSliceAction:
    """`container` has no open child and a still-undispatched `[[slice]]`
    row: that row is the typed statement that there is something to cut, and
    is the only thing this action ever fires on. `cut_title` is the first uncut
    row's title, the entry `cut` without `--row` links and names the child after,
    and the title the action line prints. A container with no uncut row is never
    a `CutSliceAction`, however much prose its `Next` line carries."""

    container: BoardItem
    container_progress: ContainerProgress
    cut_title: str


@dataclass(frozen=True)
class CloseContainerAction:
    """`container` has no open child and no uncut slice row: whatever its
    `Next` line or an open blocker says, nothing is left to cut, and no
    command is ever proposed for it."""

    container: BoardItem
    container_progress: ContainerProgress


NextAction = WorkItemAction | CutSliceAction | CloseContainerAction


def _uncut_by_container(board: Board) -> dict[int, UncutSlices]:
    return {finding.item: finding for finding in board.uncut}


def _work_item_scope(
    own_scope: tuple[str, ...] | None, rows: tuple[SliceRow, ...]
) -> tuple[str, ...] | None:
    """The paths a claim on a work item occupies: its own
    top-level `scope`, else its one `[[slice]]` row's, else `None`, unknown."""
    if own_scope is not None:
        return own_scope
    return rows[0].scope if len(rows) == 1 else None


@dataclass(frozen=True)
class PullScope:
    """What pulling a work item claims: its own
    top-level `scope`, which `claim` and `start` derive themselves; the
    `occupied` paths `_work_item_scope` names; its own `whole` reason,
    which both read from the body when the scope is wide; and whether the
    width gate `claim` and `start` apply calls `occupied` wide, as the
    caller measured it against the tree it stands in."""

    own: tuple[str, ...] | None
    occupied: tuple[str, ...] | None
    whole: str | None
    wide: bool

    def advised_paths(self) -> tuple[str, ...] | None:
        """No paths when the item names its own `scope`, else `occupied`."""
        return () if self.own is not None else self.occupied

    def placeholders(self) -> tuple[str, ...]:
        """`WHOLE_PLACEHOLDER` when the width gate would refuse the occupied
        paths for want of a reason, else none."""
        return (WHOLE_PLACEHOLDER,) if self.wide and self.whole is None else ()


def work_item_start_command(number: int, storage: Storage, slug: str, pull: PullScope) -> str:
    """The `start` advice for work item `number` (NEXT-03), scoped by `pull`,
    naming `slug` so the worktree and branch it builds are the ones the
    advice shows."""
    arguments = ("start", items.item_argument(number, storage), AdviceOption("--slug", slug))
    return pull_command(arguments, pull.advised_paths(), pull.placeholders())


def _qualifying_actions(board: Board) -> Iterator[NextAction]:
    """Every row `next`'s family of readers can ever act on, in `board_rank`
    order -- not only the first: `next_action`, `parallel_set`,
    and `zero_cost_closes` all walk this one sequence instead of each
    re-deriving it, so the three stay in agreement by construction.

    Yields a row that is either an actionable non-container (`WorkItemAction`; a
    container is never actionable, so this branch never fires for one) or a container
    with no open child (`CutSliceAction` when its block still carries an undispatched
    `[[slice]]` row, else `CloseContainerAction`: an empty slice table is the typed
    statement that there is nothing to cut, whatever its `Next` line says).
    "No open child" here is read from the sub-issue list, the one source of a
    container's children, so it means every created child has closed. Every other
    row -- blocked, claimed, incomplete, or a container still holding an open child --
    is skipped, never blocking a later qualifying row.

    Whichever branch carries a command, it never carries `--row`: `cut` without
    `--row` accepts every container a `CutSliceAction` names here, linking its first
    undispatched slice. `CloseContainerAction` never carries a command at all.

    A `MALFORMED` container is skipped here exactly like one still
    holding an open child: its own finding already surfaces through
    `actionable_reason`/`SKIPPED`, and proposing to cut or close a body
    that could not be read would act on a guess this module never makes.
    """
    uncut_by_container = _uncut_by_container(board)
    for item in board.items:
        if item.actionable:
            uncut = uncut_by_container.get(item.number)
            rows = () if uncut is None else uncut.rows
            yield WorkItemAction(item, _work_item_scope(item.scope, rows))
            continue
        action = container_next_action(item)
        if action is not None:
            yield action


def next_action(board: Board) -> NextAction | None:
    """The one action `next` recommends: the board's own top qualifying row
    -- the first of `_qualifying_actions`, whose docstring names what
    qualifies and why, bar a waiting container: it stays under `close:`
    (`zero_cost_closes`) and is never named first."""
    for action in _qualifying_actions(board):
        if not (isinstance(action, CloseContainerAction) and action.container.is_waiting):
            return action
    return None


def _action_scope(
    action: NextAction, uncut_by_container: Mapping[int, UncutSlices]
) -> tuple[str, ...] | None:
    """The scope one `NextAction` occupies for `parallel_set`: a work item's own
    `scope` or a cut proposal's first uncut row scope; `()` for a close (a zero-cost
    action against no paths); `None` when the action names no scope of its own."""
    if isinstance(action, WorkItemAction):
        return action.scope
    if isinstance(action, CutSliceAction):
        return uncut_by_container[action.container.number].rows[0].scope
    return ()


@dataclass(frozen=True)
class ParallelOverlap:
    """A scope a placed candidate meets, at `paths` (CLAIM-33): `holder` is an
    item number or a lane claim's branch; `claim_id` names a live claim."""

    holder: int | str
    claim_id: str | None = None
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParallelCandidate:
    """One free item `parallel_set` placed beside the first action: its number,
    its scope and the overlaps that scope meets -- a note, never a hold-back."""

    number: int
    scope: tuple[str, ...]
    overlaps: tuple[ParallelOverlap, ...]


@dataclass(frozen=True)
class ParallelSet:
    """`next`'s own parallel-capacity projection: a walk of `_qualifying_actions`
    in board order placing every further candidate with a scope, noting its
    overlaps. `scope_unknown` names each candidate without one;
    `first_scope_unknown` replaces the whole walk when the first action has none."""

    candidates: tuple[ParallelCandidate, ...]
    scope_unknown: tuple[int, ...]
    first_scope_unknown: bool


def parallel_set(
    board: Board, live_claims: tuple[protocol.ScopedClaim, ...], action: NextAction | None
) -> ParallelSet:
    """Every further free item `next`'s first `action` can run alongside right
    now, none held back for an overlap. A close action and a `board.recovery` item
    (`zero_cost_closes`' own domain) are skipped outright."""
    if action is None:
        return ParallelSet((), (), False)
    uncut_by_container = _uncut_by_container(board)
    first_scope = _action_scope(action, uncut_by_container)
    if first_scope is None:
        return ParallelSet((), (), True)
    first_number = next_action_item(action).number
    occupied = [
        (claim.scope, ParallelOverlap(claim_holder_key(claim), claim.claim_id))
        for claim in live_claims
    ]
    occupied.append((first_scope, ParallelOverlap(first_number)))
    recovery_numbers = frozenset(item.number for item in board.recovery)
    candidates: list[ParallelCandidate] = []
    scope_unknown: list[int] = []
    for candidate in _qualifying_actions(board):
        if isinstance(candidate, CloseContainerAction):
            continue
        number = next_action_item(candidate).number
        if number == first_number or number in recovery_numbers:
            continue
        scope = _action_scope(candidate, uncut_by_container)
        if scope is None:
            scope_unknown.append(number)
            continue
        overlaps = tuple(
            replace(holder, paths=paths)
            for taken, holder in occupied
            if (paths := protocol.scope_overlap_paths(scope, taken))
        )
        candidates.append(ParallelCandidate(number, scope, overlaps))
        occupied.append((scope, ParallelOverlap(number)))
    return ParallelSet(tuple(candidates), tuple(scope_unknown), False)


def waiting_on_operator(board: Board) -> tuple[int, ...]:
    """The numbers of every item that waits on the operator, in board order, less those
    `zero_cost_closes` already names: `next` names these apart from `SKIPPED`, since the operator's
    ruling, not an agent's repair, is what frees them, while a landed item
    only waits to be closed."""
    closable = set(zero_cost_closes(board))
    return tuple(
        item.number
        for item in board.items
        if item.waits_on_operator and item.number not in closable
    )


def ideas(board: Board) -> tuple[int, ...]:
    """The numbers of every item carrying the idea label, in board order:
    `next` lists them apart, since none is ever proposed."""
    return tuple(item.number for item in board.items if item.idea)


def zero_cost_closes(board: Board) -> tuple[int, ...]:
    """Every item `next` can close for free right now, regardless of which
    row ranks first: every childless container with no undispatched `[[slice]]` row
    (`_qualifying_actions`'s `CloseContainerAction` rows, not only the top-ranked one)
    union every item whose attempt ended (`BoardItem.closes_ended_attempt`) union every
    landed-but-open item (`board.recovery`), in first-seen order. None needs a claim first."""
    closable_containers = (
        action.container.number
        for action in _qualifying_actions(board)
        if isinstance(action, CloseContainerAction)
    )
    ended_attempts = (item.number for item in board.items if item.closes_ended_attempt)
    recovery_numbers = (item.number for item in board.recovery)
    seen: set[int] = set()
    ordered: list[int] = []
    for number in (*closable_containers, *ended_attempts, *recovery_numbers):
        if number not in seen:
            seen.add(number)
            ordered.append(number)
    return tuple(ordered)


def closable_container_number(
    parent: ParentIssue, children: ChildList, storage: Storage
) -> int | None:
    """The container `release --merged`/`item close` names as freshly closable
    once a child landed, decided like `_qualifying_actions`'s `CloseContainerAction`:
    a non-container, a parent holding another open child, an uncut row, an option
    line, an operator wait or a running attempt is never named. Whether a parent
    relation exists is the caller's read; this only decides once one is given.
    """
    if parent.kind is not ItemKind.CONTAINER:
        return None
    if forge_records.open_children(children):
        return None
    parsed = parse_body(parent.body, storage=storage)
    if parsed.read_state is not BodyReadState.VALID:
        return None
    # Only a close is judged here, so this test needs no read of `parent`'s own parent.
    closable = isinstance(childless_container_verdict(parsed), CloseVerdict)
    return parent.reference.number if closable else None


def container_next_action(item: BoardItem) -> NextAction | None:
    """The action a container with no open child qualifies for, read off its one
    `childless_verdict`, or `None` to skip it: not a container, one still holding an open child, a
    non-`VALID` body (it names its own finding elsewhere), or a container waiting on the operator's
    cards (NEXT-70), a `wait` or an open blocker is only closed, never cut."""
    container = item.container
    if item.kind is not ItemKind.CONTAINER or container is None or container.open_count:
        return None
    if item.idea or item.read_state is not BodyReadState.VALID:
        return None
    held = item.is_waiting or item.waits_on_operator or bool(item.open_blockers)
    match item.childless_verdict:
        case CutVerdict(title=cut_title) if not held:
            return CutSliceAction(item, container, cut_title)
        case CloseVerdict():
            return CloseContainerAction(item, container)
        case _:
            return None


def item_headline(item: BoardItem, storage: Storage) -> str:
    """The line `next` and the landing's `next:` line print for `item`: its name, `first ` when
    its level is `first`, its score and its title."""
    first = "first " if item.priority_level is board_priority.Level.FIRST else ""
    return (
        f"{items.item_label(item.number, storage)} {first}score {item.score}: "
        f"{protocol.terminal_text(item.title)}"
    )


def next_action_item(action: NextAction) -> BoardItem:
    """The `BoardItem` `action` targets, whichever action kind it is -- a
    plain claim target for `WorkItemAction`, the container itself for
    `CutSliceAction`/`CloseContainerAction`."""
    return action.item if isinstance(action, WorkItemAction) else action.container
