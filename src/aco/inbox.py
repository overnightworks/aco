"""The decisions waiting on the operator.

The per-repository read: the rows `aco rulings` prints, on the items a member
of the repository wrote and no other. In a public repository a stranger can
open an item that carries a card, and a card reaches the operator's decision
surface only from a writer of the repository.

The steps only the operator can take come from the same items: those a member
wrote whose block's `wait` names the operator, each with that wait's text. The
fleet-wide plans are those a member wrote that carry the `fleet-plan` label. The records that
the operator had to explain something again are those a member wrote whose valid block holds
a `said_twice` table, open or labelled `said-twice`.

The unread items are those a member wrote whose body aco cannot read, so what they would
hold for the operator is missing from the rows and the steps; an idea without a block is none.

The read across repositories: of those rows, the option lines still waiting on
the operator, the steps, the plans and the unread items, for every repository discovery found.
"""

import os
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import cast

from . import (
    board_read,
    body,
    expectations,
    forge,
    forge_records,
    item_said_twice,
    item_step,
    item_wait,
    lane_measure,
    lane_record,
    next_actions,
    progress,
    protocol,
    recurring_audit,
    repositories,
    rulings,
    session,
    store,
    trunk_history,
    workboard,
)
from .progress import Progress, ProgressUnavailable


def rows(
    issues: Iterable[forge_records.Issue], *, storage: body.Storage
) -> tuple[rulings.Row, ...]:
    """`rulings.rows` over the members' items among `issues`."""
    members = (issue for issue in issues if issue.author_is_member)
    return rulings.rows(members, storage=storage)


def _readable_members(issues: Iterable[forge_records.Issue]) -> Iterator[forge_records.Issue]:
    """The items among `issues` a member wrote that the store could read."""
    return (issue for issue in issues if issue.author_is_member and issue.unreadable is None)


def waiting_rows(rows_read: Iterable[rulings.Row]) -> tuple[rulings.Row, ...]:
    """Of `rows_read`, each item that still has a line waiting on the operator,
    reduced to those lines: an option line neither ruled, nor returned to its
    head, nor withdrawn. A returned line is with its head."""
    waiting: list[rulings.Row] = []
    for row in rows_read:
        lines = tuple(
            line for line in row.lines if expectations.is_open(line) and line.returned is None
        )
        if lines:
            waiting.append(replace(row, lines=lines))
    return tuple(waiting)


@dataclass(frozen=True)
class Step:
    number: int
    title: str
    wait_text: str
    """The text of the item's operator `wait`."""
    since: date
    """The day the operator `wait` began."""
    card: item_step.StepCard
    """The block's `step` table."""
    url: str | None = None
    """The item's page, set by the listing; derived, so no part of the step's fingerprint."""

    @property
    def paste_kind(self) -> item_step.PasteKind:
        """What the paste is: a link to open only where the tool would accept it."""
        return item_step.openable_paste_kind(self.card.paste)


def step_in(number: int, title: str, item_body: str, *, storage: body.Storage) -> Step | None:
    """The step an item's body asks the operator for: `None` unless its `wait` names
    the operator and its block holds a `step` table with a `paste`. The one reader of a
    step, for the listing and for the board's answer to it, whose fingerprints must match."""
    wait = body.parse_body(item_body, storage=storage).wait
    if not item_wait.waits_on_operator(wait):
        return None
    card = item_step.parse_step(body.locate_block(item_body).data)
    if not isinstance(card, item_step.StepCard):
        return None
    return Step(number, title, wait.step, wait.since, card)


def item_url(repository: forge.RepositoryId, number: int, *, storage: body.Storage) -> str | None:
    """The page of item `number`; `None` under `storage = "state-ref"`, whose items are no
    forge pages."""
    if storage is body.Storage.STATE_REF:
        return None
    return f"https://{repository.host}/{repository.path}/issues/{number}"


def steps(
    issues: Iterable[forge_records.Issue], *, repository: forge.RepositoryId, storage: body.Storage
) -> tuple[Step, ...]:
    """The members' readable items among `issues` whose `wait` names the
    operator and whose `step` table holds a `paste`, newest `since` first, then by descending
    number."""
    found = [
        replace(step, url=item_url(repository, issue.number, storage=storage))
        for issue in _readable_members(issues)
        if (step := step_in(issue.number, issue.title, issue.body, storage=storage)) is not None
    ]
    return tuple(sorted(found, key=lambda step: (-step.since.toordinal(), -step.number)))


@dataclass(frozen=True)
class UnreadItem:
    number: int
    title: str
    reason: str
    """The sentence of the body's first defect, the one `aco check` prints."""


def _unread_defect(
    issue: forge_records.Issue, *, storage: body.Storage, idea_label: str
) -> body.ContractDefect | None:
    """Why `issue`'s body cannot be read, `None` when it reads or is an idea without a block,
    which holds no card by design."""
    if issue.unreadable is not None:
        return issue.unreadable
    parsed = body.parse_body(issue.body, storage=storage)
    if parsed.read_state is body.BodyReadState.VALID or (
        forge_records.has_label(issue.labels, idea_label) and not body.carries_block(issue.body)
    ):
        return None
    return parsed.contract.defects[0]


def unread_items(
    issues: Iterable[forge_records.Issue], *, storage: body.Storage, idea_label: str
) -> tuple[UnreadItem, ...]:
    """The members' items among `issues` whose body cannot be read, by ascending number."""
    found = [
        UnreadItem(issue.number, issue.title, body.body_defect_text(defect))
        for issue in issues
        if issue.author_is_member
        and (defect := _unread_defect(issue, storage=storage, idea_label=idea_label)) is not None
    ]
    return tuple(sorted(found, key=lambda item: item.number))


@dataclass(frozen=True)
class Plan:
    number: int
    title: str
    url: str | None
    """The item's page; `None` under `storage = "state-ref"`, whose items are no
    forge pages."""
    updated_on: str
    """The day the item last changed, `YYYY-MM-DD`."""


_DAY_LENGTH = len("YYYY-MM-DD")


def plans(
    issues: Iterable[forge_records.Issue], *, repository: forge.RepositoryId, storage: body.Storage
) -> tuple[Plan, ...]:
    """The members' readable items among `issues` that carry the `fleet-plan`
    label, by ascending number."""
    found = [
        Plan(
            issue.number,
            issue.title,
            item_url(repository, issue.number, storage=storage),
            issue.updated_at[:_DAY_LENGTH],
        )
        for issue in _readable_members(issues)
        if forge_records.has_label(issue.labels, workboard.FLEET_PLAN_LABEL)
    ]
    return tuple(sorted(found, key=lambda plan: plan.number))


@dataclass(frozen=True)
class SaidTwiceRecord:
    """A member's item that records the operator explaining something again."""

    number: int
    title: str
    is_open: bool
    table: Mapping[str, object]
    """The item's `said_twice` table."""


def valid_block_data(
    issue: forge_records.Issue, *, storage: body.Storage
) -> Mapping[str, object] | None:
    """The block data of `issue`, `None` unless its body reads as valid."""
    if body.parse_body(issue.body, storage=storage).read_state is not body.BodyReadState.VALID:
        return None
    return body.locate_block(issue.body).data


def _said_twice_table_of(
    issue: forge_records.Issue, *, storage: body.Storage
) -> Mapping[str, object] | None:
    """The `said_twice` table of `issue`, `None` unless its body reads as valid and holds one."""
    data = valid_block_data(issue, storage=storage)
    if data is None:
        return None
    return cast("Mapping[str, object] | None", data.get(item_said_twice.SAID_TWICE_KEY))


@dataclass(frozen=True)
class ListedIssue:
    """A member's readable item of a repository's board, open or closed."""

    issue: forge_records.Issue
    is_open: bool


def listed_members(
    open_issues: Iterable[forge_records.Issue], closed_issues: Iterable[forge_records.Issue]
) -> tuple[ListedIssue, ...]:
    """The members' readable items among `open_issues` and `closed_issues`, by ascending
    number; an issue of both lists is the one of `open_issues`."""
    listed = {issue.number: issue for issue in (*closed_issues, *open_issues)}
    return tuple(
        ListedIssue(issue, issue.is_open)
        for issue in sorted(_readable_members(listed.values()), key=lambda issue: issue.number)
    )


def labelled_or_open(context: session.RunContext, label: str) -> tuple[ListedIssue, ...]:
    """`listed_members` of the open items and the newest issues labelled `label`."""
    return listed_members(
        context.forge.list_open_board_issues(), context.forge.newest_labelled_issues(label)
    )


def said_twice_records(context: session.RunContext) -> tuple[SaidTwiceRecord, ...]:
    """The members' readable items that hold a `said_twice` table, among the open items and
    the newest issues labelled `said-twice`, by ascending number."""
    storage = context.config.storage
    return tuple(
        SaidTwiceRecord(listed.issue.number, listed.issue.title, listed.is_open, table)
        for listed in labelled_or_open(context, item_said_twice.SAID_TWICE_LABEL)
        if (table := _said_twice_table_of(listed.issue, storage=storage)) is not None
    )


@dataclass(frozen=True)
class Reading:
    """What one listing of a repository's open items holds for the operator."""

    rows: tuple[rulings.Row, ...]
    steps: tuple[Step, ...]
    plans: tuple[Plan, ...] = ()
    progress: Progress | ProgressUnavailable | None = None
    """The repository's progress view; `None` unless the read asked for it."""
    unread: tuple[UnreadItem, ...] = ()


def read_issues(
    issues: Iterable[forge_records.Issue],
    *,
    repository: forge.RepositoryId,
    storage: body.Storage,
    plans: tuple[Plan, ...] = (),
    unread: tuple[UnreadItem, ...] = (),
) -> Reading:
    """The rows and the steps among `issues`, which are listed once, with `plans` and
    `unread`."""
    listed = tuple(issues)
    return Reading(
        rows(listed, storage=storage),
        steps(listed, repository=repository, storage=storage),
        plans,
        unread=unread,
    )


def read_context(context: session.RunContext, *, with_progress: bool = False) -> Reading:
    """The rows, the steps, the plans and the unread items of the checkout `context` is bound to,
    from one listing of its open items; with `with_progress`, also the progress
    view, which reads each top-level container's sub-issues, the trunk's trailers and the
    state ref's lane records."""
    listed = tuple(context.forge.list_open_board_issues())
    storage = context.config.storage
    repository = context.forge.repository
    reading = read_issues(
        listed,
        repository=repository,
        storage=storage,
        plans=plans(listed, repository=repository, storage=storage),
        unread=unread_items(listed, storage=storage, idea_label=context.config.idea_label),
    )
    if not with_progress:
        return reading
    return replace(reading, progress=_progress(context, listed, reading.steps))


def _progress(
    context: session.RunContext,
    listed: tuple[forge_records.Issue, ...],
    operator_steps: tuple[Step, ...],
) -> Progress | ProgressUnavailable:
    """The progress view of `listed`, whose landed items the trunk's trailers
    name; a failed trunk read leaves it unknown."""
    try:
        landings = trunk_history.trunk_landings(
            context.trunk_ref, board_read.TRUNK_LANDING_DEPTH, directory=context.toplevel
        )
    except protocol.ClaimError as error:
        return ProgressUnavailable(str(error))
    lanes = _recorded_lanes(context)
    return progress.of(
        listed,
        storage=context.config.storage,
        marks=progress.Marks(
            frozenset(step.number for step in operator_steps),
            frozenset(item.item for item in board_read.trunk_landing_items(landings)),
            None if lanes is None else lane_measure.lane_prices(lanes),
            None if lanes is None else lane_measure.item_actuals(lanes),
        ),
        relations_of=context.forge.board_relations,
    )


def _recorded_lanes(context: session.RunContext) -> tuple[lane_record.RecordedLane, ...] | None:
    """The lane records on the state ref's tip; `None` when the ref cannot be read, which
    leaves only the work-left ranges and the closed children's actuals unknown."""
    try:
        observed = store.peek_state(
            worktree=context.toplevel, remote=context.configured_canonical_remote
        )
        return lane_record.recorded_lanes(context.toplevel, observed.tip)
    except protocol.ClaimError:
        return None


def context_of(repository: repositories.Repository) -> session.RunContext:
    """The run context in the checkout `repository` names."""
    # Looked up on the module at every call, so a replaced `run_context` (the
    # board's test forge) reaches every read.
    return session.run_context(None).for_directory(repository.directory)


def read_repository(repository: repositories.Repository) -> Reading:
    """`read_context` of the checkout `repository` names."""
    return read_context(context_of(repository))


type IssueReader = Callable[[repositories.Repository], Reading]
"""One repository's `Reading`; raises `protocol.ClaimError` or `OSError` when
that repository cannot be read."""


@dataclass(frozen=True)
class Waiting:
    repository: str
    rows: tuple[rulings.Row, ...]
    steps: tuple[Step, ...]
    plans: tuple[Plan, ...]
    unread: tuple[UnreadItem, ...]


@dataclass(frozen=True)
class Unavailable:
    repository: str
    reason: str


@dataclass(frozen=True)
class Inbox:
    root: Path
    entries: tuple[Waiting | Unavailable, ...]
    """One per discovered repository, in discovery's order."""
    unreadable: tuple[repositories.UnavailableCheckout, ...]


def no_repository_read(root: Path, reasons: Iterable[str]) -> str:
    """The refusal sentence for a root none of whose repositories could be read."""
    return f"no repository could be read under {root} ({'; '.join(reasons)})"


def discovered() -> repositories.Discovery:
    """One fresh scan of the configured root; refused, naming the file or the
    root, when there is no repository to read."""
    root = repositories.configured_root(repositories.config_path(os.environ, Path.home()))
    discovery = repositories.discover(root)
    if not discovery.repositories:
        raise protocol.ClaimError(
            no_repository_read(
                root, (f"{entry.directory}: {entry.reason}" for entry in discovery.unavailable)
            )
        )
    return discovery


class RepositoryNotFoundError(protocol.ClaimError):
    """No repository the scan found carries the label."""

    def __init__(self, label: str) -> None:
        super().__init__(f"no repository {label} found")


class UnreadableRepositoryError(protocol.ClaimError):
    """The checkout of the repository exists but could not be read."""

    def __init__(self, label: str, checkout: repositories.UnavailableCheckout) -> None:
        super().__init__(
            f"repository {label} is unreadable: {checkout.directory}: {checkout.reason}"
        )


def repository_labelled(discovery: repositories.Discovery, label: str) -> repositories.Repository:
    """The repository `label` of `discovery`; refused when `discovery` has none of
    that label, naming the checkout and its defect when one that could not be read
    carries it."""
    for repository in discovery.repositories:
        if repository.label == label:
            return repository
    for unreadable in discovery.unavailable:
        if unreadable.label == label:
            raise UnreadableRepositoryError(label, unreadable)
    raise RepositoryNotFoundError(label)


def context_in_checkout_of(discovery: repositories.Discovery, label: str) -> session.RunContext:
    """The run context in the checkout of the repository `label` of `discovery`,
    with no `--repo` of its own, so the checkout's own remote is the target;
    refused as `repository_labelled` refuses."""
    directory = repository_labelled(discovery, label).directory
    return session.run_context(None).for_directory(directory)


@dataclass(frozen=True)
class Answered[Value]:
    """What reading one repository gave."""

    repository: str
    result: Value


def read_each[Value](
    discovery: repositories.Discovery, read_one: Callable[[repositories.Repository], Value]
) -> tuple[Answered[Value] | Unavailable, ...]:
    """What `read_one` gives for every repository of `discovery`, in discovery's
    order, the repositories read concurrently; one whose read raises
    `protocol.ClaimError` or `OSError` is listed as unavailable and the others
    are still read."""

    def guarded(repository: repositories.Repository) -> Answered[Value] | Unavailable:
        try:
            return Answered(repository.label, read_one(repository))
        except (protocol.ClaimError, OSError) as error:
            return Unavailable(repository.label, str(error))

    with ThreadPoolExecutor(max_workers=max(1, len(discovery.repositories))) as pool:
        return tuple(pool.map(guarded, discovery.repositories))


def read(discovery: repositories.Discovery, read_issues_of: IssueReader) -> Inbox:
    """What waits on the operator in every repository of `discovery`, the
    repositories read concurrently; one that cannot be read is listed as
    unavailable and the others are still read."""

    def waiting(repository: repositories.Repository) -> Waiting:
        reading = read_issues_of(repository)
        return Waiting(
            repository.label,
            waiting_rows(reading.rows),
            reading.steps,
            reading.plans,
            reading.unread,
        )

    entries = tuple(
        entry.result if isinstance(entry, Answered) else entry
        for entry in read_each(discovery, waiting)
    )
    return Inbox(discovery.root, entries, discovery.unavailable)


def step_json(step: Step) -> dict[str, object]:
    """The step as JSON, `since` as `YYYY-MM-DD`; `asked_by`, the role that asked, is a key
    only when the table stores one."""
    table = item_step.step_table(step.card)
    role = {item_step.ASKED_BY: table[item_step.ASKED_BY]} if item_step.ASKED_BY in table else {}
    return {
        "number": step.number,
        "title": step.title,
        "step": step.wait_text,
        "since": step.since.isoformat(),
        "url": step.url,
        item_step.PURPOSE_KEY: table[item_step.PURPOSE_KEY],
        item_step.PASTE_KEY: table[item_step.PASTE_KEY],
        "paste_kind": step.paste_kind,
        item_step.EXPECTED_KEY: table[item_step.EXPECTED_KEY],
        **role,
    }


def _entry_json(entry: Waiting | Unavailable, *, in_full: bool) -> dict[str, object]:
    """One repository of the inbox: its items and steps when `in_full`, else only
    the count of its waiting lines and steps, and its unread items either way; an
    unavailable one is its reason."""
    if isinstance(entry, Unavailable):
        return {"repository": entry.repository, "unavailable": entry.reason}
    unread = {"unread_items": [asdict(item) for item in entry.unread]}
    if not in_full:
        lines = sum(len(row.lines) for row in entry.rows)
        return {
            "repository": entry.repository,
            "count": {"lines": lines, "steps": len(entry.steps)},
            **unread,
        }
    return {
        "repository": entry.repository,
        "items": [rulings.row_json(row) for row in entry.rows],
        "steps": [step_json(step) for step in entry.steps],
        **unread,
    }


def inbox_json(inbox: Inbox, in_full: str | None = None) -> dict[str, object]:
    """The inbox as JSON: items and lines in the shapes `aco rulings --json`
    prints, and the steps, of the repository `in_full` names and as a count for
    every other; given None, every repository is in full."""
    return {
        "root": str(inbox.root),
        "repositories": [
            _entry_json(entry, in_full=in_full is None or entry.repository == in_full)
            for entry in inbox.entries
        ],
        "unreadable": unreadable_json(inbox.unreadable),
    }


def unreadable_json(
    unreadable: Iterable[repositories.UnavailableCheckout],
) -> list[dict[str, str | None]]:
    """The checkouts discovery could not read, as the `unreadable` entry of a read."""
    return [
        {
            "directory": str(checkout.directory),
            "reason": checkout.reason,
            "repository": checkout.label,
        }
        for checkout in unreadable
    ]


def startable_payload(
    board: workboard.Board, audits: Iterable[recurring_audit.Finding]
) -> dict[str, object]:
    """What can start on `board`, the embedded read `aco mcp` serves: every item of
    `ready_now` in rank order, every container `aco next` would cut, and the names of
    the due recurring `audits`."""
    cut_containers = {
        action.container.number
        for item in board.items
        if isinstance(
            action := next_actions.container_next_action(item), next_actions.CutSliceAction
        )
    }
    callers = {
        item.number: None if item.caller is None else item.caller.kind for item in board.items
    }
    return {
        "startable": [
            {
                "number": item.number,
                "title": item.title,
                "kind": item.kind,
                "size": item.size,
                "priority_bucket": item.priority_bucket,
                "next": item.contract.next,
                "caller": callers[item.number],
            }
            for item in board.ready_now
        ],
        "uncut": [
            {
                "item": uncut.item,
                "index": uncut.rows[0].index,
                "title": uncut.rows[0].title,
                "rows": len(uncut.rows),
                "caller": callers[uncut.item],
            }
            for uncut in board.uncut
            if uncut.item in cut_containers
        ],
        "audits_due": [finding.entry.name for finding in audits if finding.is_due],
    }


def peek_observation(context: session.RunContext) -> None:
    """Hold on `context` a write-free read of the state ref, so a read through it leaves no
    lineage stamp or lock in the checkout."""
    context.observation = store.peek_state(
        worktree=context.toplevel, remote=context.configured_canonical_remote
    )


def startable_reading(context: session.RunContext) -> dict[str, object]:
    """`startable_payload` of the board `context` is bound to; raises
    `protocol.ClaimError` when that board cannot be read. The state ref is peeked, so
    the read leaves no lineage stamp or lock in the checkout."""
    peek_observation(context)
    observed = board_read.observed_board(context)
    return startable_payload(
        observed.board, board_read.recurring_audit_reading(context, observed.trunk_landings)
    )
