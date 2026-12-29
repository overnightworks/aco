"""Pure derivation and rendering for the read-only work board."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from . import board_priority, forge_records, items, protocol
from .advice import cut_command, quoted_prose
from .board_caller import EffectiveCaller, effective_callers
from .board_config import BoardConfig

# The body-block codec: parsed, validated, and rendered in `body.py`, one layer
# below this module. Every reader imports the names it needs from `body` directly;
# `workboard.py` itself imports only what its own board-builder code below calls.
from .body import (
    BodyReadState,
    Contract,
    ContractDefect,
    ExpectationProgress,
    ExpectationState,
    ItemKind,
    ParsedBody,
    Size,
    SliceRow,
    Storage,
    body_defect_text,
    malformed_parsed_body,
    missing_or_empty_sections,
    parse_body,
)
from .claim_names import claim_is_old, format_claim_age
from .container_verdict import (
    ChildlessContainerVerdict,
    CutVerdict,
    HeldVerdict,
    UnprintableRowVerdict,
    verdict_if_childless,
)
from .forge_records import (
    ChildItem,
    ChildList,
    ForeignChild,
    Issue,
    IssueDependency,
    IssueReference,
    PullRequest,
    dependency_freed_on,
    has_label,
    local_children,
    open_dependency_blockers,
)
from .item_attempt import OUTCOME_MISSING, AttemptStage
from .item_wait import active_wait_text, waits_on_operator
from .landing_grammar import (
    LandingRow,
    TrunkLandingItem,
    associated_issues,
    declared_work_item_merges,
    landing_rows,
    touched_without_closing,
)

# An item carrying the idea label is never proposed: it is pulled into work
# only after the operator takes the label off, so `next` lists it apart.
IDEA_REASON = "idea"
# An unclaimed item whose attempt ended is only closed, never proposed as work.
ATTEMPT_ENDED_REASON = "attempt ended; close it"
# Typed markers, labels so both storages carry them: an item waiting on the operator's ruling,
# which no agent pulls and `next` names apart, and a fleet plan, an item binding other repositories.
NEEDS_OPERATOR_LABEL = "needs-operator"
FLEET_PLAN_LABEL = "fleet-plan"
WAITING_ON_OPERATOR = "waiting on operator"
RULING_OLD_AFTER_LANDINGS = 10
STALE_IDLE_DAYS = 7
RECOVERY_STEP = "close it if its work is done; to keep it open, close and reopen it"


@dataclass(frozen=True)
class ContainerProgress:
    closed: int
    total: int
    open_children: tuple[ChildItem, ...]
    foreign_children: tuple[IssueReference, ...] = ()

    @property
    def open_count(self) -> int:
        return len(self.open_children) + len(self.foreign_children)


def open_blocker_label(
    reference: IssueReference, repository: str, storage: Storage = Storage.GITHUB
) -> str:
    """How one entry of `BoardItem.open_blockers` (or `ChildItem.blocked_by`) is named against
    the board's own `repository`: a same-repository blocker prints `items.item_label`'s own id under
    `storage` -- unchanged `#n` under the default `Storage.GITHUB`; a foreign one is always the
    qualified `owner/repo#n` (`IssueReference.__str__`), since a foreign reference is never local
    to this repository's own storage pin."""
    if reference.repository != repository:
        return str(reference)
    return items.item_label(reference.number, storage)


class Stage(StrEnum):
    TEXT_ONLY = "text-only"
    CODE_LANDED = "code-landed"
    IN_FLIGHT = "in-flight"


@dataclass(frozen=True)
class BoardItem:
    number: int
    title: str
    labels: tuple[str, ...]
    kind: ItemKind | None
    priority_level: board_priority.Level
    priority_category: int
    priority_bucket: str
    priority_order: int
    container: ContainerProgress | None
    container_parent: int | None
    # The block's own top-level `scope = [...]`, exactly
    # `ParsedBody.scope`'s canonical tuple -- `None` when the item names no
    # scope of its own, the case `next`'s `Run:` line and `parallel_set`'s
    # overlap walk both have to name rather than guess through.
    scope: tuple[str, ...] | None
    # The block's own top-level `whole` reason, exactly
    # `ParsedBody.whole`: the reason `claim`/`start` read for a wide scope,
    # so `next`'s `Run:` line asks for `--whole` only where the body has none.
    whole: str | None
    contract: Contract
    next_step: str | None
    contract_complete: bool
    idea: bool
    expectation_state: ExpectationState
    expectation_progress: ExpectationProgress
    ruling_landings: int | None
    ruling_old: bool | None
    wait: str | None
    open_blockers: tuple[IssueReference, ...]
    freed_on: datetime | None
    freed_days: int | None
    stage: Stage
    age_days: int
    idle_days: int
    active_claim: str | None
    claim_age: str | None
    claim_old: bool
    unblocks_count: int
    score: int
    actionable: bool
    actionable_reason: str | None
    # Whether only the operator's ruling frees this item, decided once by
    # `_waits_on_operator`: `next` names it under `waiting on operator:`, never cuts it.
    waits_on_operator: bool
    # Whether `next` lists this item under `close:` because its attempt ended, decided once by
    # `_closes_ended_attempt`.
    closes_ended_attempt: bool
    # `actionable_reason` as `next`'s text prints it under `SKIPPED`:
    # through `protocol.terminal_text`. The prose itself, a cut slice's title
    # quoted by `quoted_prose` included, is one reason
    # text and `--json` share; JSON and the HTML board escape on their own.
    terminal_actionable_reason: str | None
    read_state: BodyReadState
    # What this container is up for once it holds no open child,
    # decided once here by `childless_container_verdict` so `next`'s action
    # and its `SKIPPED` reason read one answer; `None` for every other item.
    childless_verdict: ChildlessContainerVerdict | None
    # This item's own top-level `size`, exactly `ParsedBody.size`.
    size: Size | None
    # Whether the body still carries any `[[slice]]` row:
    # `scope is None` alone cannot tell a truly unscoped item apart from one
    # that names no top-level scope yet but still cuts one from a row, so
    # `highest_scored_actionable` reads both rather than `scope` alone.
    has_slices: bool
    # The kind of caller this item serves and the item whose block holds it (BOARD-70).
    caller: EffectiveCaller | None

    @property
    def is_waiting(self) -> bool:
        """Whether a `wait` still holds this item, an operator's one included."""
        return self.wait is not None


@dataclass(frozen=True)
class Board:
    """`items`, and therefore `ready_now`, are ordered by `board_rank`: the item's level
    (`board_priority`), then inside it critical (a critical label or a Bug), blocker, a
    container's completing last child, and the rest -- tie-broken by score, critical label
    index, container, and number.

    `ready_now`, `stale`, and `recovery` are filters over `items` that never
    reorder, so `ready_now[0]` is `items`' first actionable row, the one `next`
    and a human reading `board` both see first. `recovery` holds the items a
    merged pull request declared as its work item while they stayed open; the
    idea label alone decides an idea's list.

    `landings` is the Landungen view, `landing_rows`' projection over the trunk
    walk (plus, under `github`, pull requests), independent of `items`.
    """

    items: tuple[BoardItem, ...]
    ready_now: tuple[BoardItem, ...]
    stale: tuple[BoardItem, ...]
    recovery: tuple[BoardItem, ...]
    landings: tuple[LandingRow, ...]
    uncut: tuple[UncutSlices, ...]
    repository: str
    requests: int

    def document(self) -> dict[str, Any]:
        """The board as nested plain values, every record turned into a dict."""
        return asdict(self)


@dataclass(frozen=True)
class UncutSlices:
    """One item's still-undispatched slices, as `board` reports them."""

    item: int
    rows: tuple[SliceRow, ...]


def _uncut_slices(issue_number: int, slices: tuple[SliceRow, ...]) -> UncutSlices | None:
    return UncutSlices(issue_number, slices) if slices else None


def _is_recovery(
    item: BoardItem,
    declared_merges: Mapping[int, datetime | None],
    reopened_at: Mapping[int, datetime | None],
) -> bool:
    """Whether `item` is landed but open: declared by a merged pull request and
    not reopened after the last such merge (LAND-81), unless a sub-issue in another
    repository is still open (BOARD-60)."""
    if item.idea or item.number not in declared_merges:
        return False
    if item.container is not None and item.container.foreign_children:
        return False
    merged, reopened = declared_merges[item.number], reopened_at.get(item.number)
    return merged is None or reopened is None or reopened <= merged


def landings_since(trunk_landings: tuple[datetime, ...], ruling: date) -> int:
    start = datetime(ruling.year, ruling.month, ruling.day, tzinfo=UTC) + timedelta(days=1)
    return sum(1 for moment in trunk_landings if moment >= start)


def _ruling_freshness_from(
    ruling_date: date | None, trunk_landings: tuple[datetime, ...]
) -> tuple[int | None, bool | None]:
    """`ruling_landings`/`ruling_old` from an already-resolved ruling date --
    the one place `_board_item` reads freshness, for either mode, since
    `ParsedBody.ruling_date` is already `None` except when `RULED`."""
    if ruling_date is None:
        return None, None
    count = landings_since(trunk_landings, ruling_date)
    return count, count >= RULING_OLD_AFTER_LANDINGS


def oldest_created_at(issues: tuple[Issue, ...]) -> datetime | None:
    return min((forge_records.board_timestamp(issue.created_at) for issue in issues), default=None)


def _single_concrete_next(value: str | None) -> bool:
    if value is None:
        return False
    lines = tuple(line.strip(" -\t") for line in value.splitlines() if line.strip())
    return len(lines) == 1 and lines[0].casefold() not in {"tbd", "todo", "unknown"}


def _claim_by_issue(
    claims: tuple[protocol.ScopedClaim, ...],
) -> dict[int, protocol.ScopedClaim]:
    return {
        claim.identity.issue: claim
        for claim in claims
        if isinstance(claim.identity, protocol.IssueIdentity)
    }


def precedence(item: BoardItem) -> tuple[int, int, int, int]:
    """The parts of `board_rank` that hold a priority: level, category, score and the critical
    label's place (NEXT-85..87). `priority_order` only reorders inside the critical category."""
    return (
        board_priority.level_order(item.priority_level),
        item.priority_category,
        -item.score,
        item.priority_order,
    )


def board_rank(item: BoardItem) -> tuple[int, int, int, int, int, int]:
    """The one order `build_board` sorts `items` and `ready_now` by: `precedence`, then the
    container (`container_parent` or the item's own number) and the number, which only break
    ties. A caller asking whether one item outranks another reads `precedence` or this, never
    its own order."""
    return (
        *precedence(item),
        item.container_parent if item.container_parent is not None else item.number,
        item.number,
    )


@dataclass(frozen=True)
class _BoardBuildContext:
    """Per-run board state that every issue's `BoardItem` is derived against."""

    contracts: dict[int, Contract]
    parsed_bodies: dict[int, ParsedBody]
    blockers: dict[int, tuple[IssueReference, ...]]
    freed_on: dict[int, datetime | None]
    unblocks: dict[int, int]
    claims_by_issue: dict[int, protocol.ScopedClaim]
    claim_ages: Mapping[str, datetime]
    in_flight_references: frozenset[int]
    landed_references: frozenset[int]
    open_branches: frozenset[str]
    open_pull_requests_supported: bool
    trunk_landings: tuple[datetime, ...]
    container_progress: dict[int, ContainerProgress]
    child_container: dict[int, int]
    callers: dict[int, EffectiveCaller]
    levels: dict[int, board_priority.Level]
    repository: str
    unreadable_numbers: frozenset[int]
    today: date


def _board_stage(
    issue: Issue, claim: protocol.ScopedClaim | None, context: _BoardBuildContext
) -> Stage:
    # A board source that cannot list open pull requests at all (`state-ref`)
    # never populates `open_branches`, so a live claim can never
    # match it; its own honest in-flight signal is a live claim with a
    # branch, not a PR head this source structurally cannot see.
    in_flight = issue.number in context.in_flight_references or (
        claim is not None
        and bool(claim.branch)
        and (not context.open_pull_requests_supported or claim.branch in context.open_branches)
    )
    if in_flight:
        return Stage.IN_FLIGHT
    if issue.number in context.landed_references:
        return Stage.CODE_LANDED
    return Stage.TEXT_ONLY


def _claim_projection(
    claim: protocol.ScopedClaim | None,
    claim_ages: Mapping[str, datetime],
    observed_at: datetime,
) -> tuple[str | None, str | None, bool]:
    """The (active_claim, claim_age, claim_old) trio a `BoardItem` shows for
    `claim`. `opened_at` is the caller's own git-history read --
    never derived here, so this stays a pure function of its inputs.
    """
    if claim is None:
        return None, None, False
    opened_at = claim_ages[claim.claim_id]
    age = observed_at.astimezone(UTC) - opened_at.astimezone(UTC)
    return f"{claim.agent} ({claim.role})", format_claim_age(age), claim_is_old(age)


def _board_score(stage: Stage, unblocks_count: int, single_next: bool) -> int:
    score = 20 * unblocks_count
    score += {Stage.IN_FLIGHT: 30, Stage.CODE_LANDED: 20, Stage.TEXT_ONLY: -20}[stage]
    score += 10 if single_next else 0
    return score


def _container_progress(
    issue: Issue,
    children: Mapping[int, ChildList],
    blockers: dict[int, tuple[IssueReference, ...]],
) -> ContainerProgress | None:
    """`issue`'s own container progress, or `None` when it isn't a container
    the forge reports numbers for -- a container whose type support is
    absent (no `kind`, no counts) is treated as an ordinary item, never
    guessed at from a partial read.

    The counts and the open children come from the sub-issue list alone: the
    issue's own summary can lag behind its children, so it only says whether
    the container reports numbers at all.
    """
    if (
        issue.kind is not ItemKind.CONTAINER
        or issue.children_closed is None
        or issue.children_total is None
    ):
        return None
    listed = children.get(issue.number, ())
    open_listed = forge_records.open_children(listed)
    open_children = tuple(
        replace(item, blocked_by=blockers.get(item.number, ()))
        for item in local_children(open_listed)
    )
    foreign = tuple(child.reference for child in open_listed if isinstance(child, ForeignChild))
    return ContainerProgress(len(listed) - len(open_listed), len(listed), open_children, foreign)


def _completes_container(issue_number: int, context: _BoardBuildContext) -> bool:
    """Whether `issue_number` is the one open child left in its container,
    once at least one sibling has already closed (the completion boost)."""
    container_number = context.child_container.get(issue_number)
    if container_number is None:
        return False
    progress = context.container_progress[container_number]
    return progress.closed >= 1 and progress.open_count == 1


def _item_rank(issue: Issue, context: _BoardBuildContext) -> board_priority.PriorityRank:
    return board_priority.priority_rank(
        issue.labels,
        context.unblocks[issue.number],
        kind=issue.kind,
        completes_container=_completes_container(issue.number, context),
    )


def _child_containers(container_progress: Mapping[int, ContainerProgress]) -> dict[int, int]:
    """Each open child's number mapped to the number of its open container."""
    return {
        child.number: container_number
        for container_number, progress in container_progress.items()
        for child in progress.open_children
    }


def _local_blocker_numbers(
    blockers: Mapping[int, tuple[IssueReference, ...]], repository: str
) -> dict[int, tuple[int, ...]]:
    """Each item's blockers that live in `repository`, by number; a foreign one lifts nothing."""
    return {
        number: tuple(
            reference.number for reference in references if reference.repository == repository
        )
        for number, references in blockers.items()
    }


def _board_item(
    issue: Issue, context: _BoardBuildContext, config: BoardConfig, observed_at: datetime
) -> BoardItem:
    contract = context.contracts[issue.number]
    parsed = context.parsed_bodies[issue.number]
    freed_at = context.freed_on[issue.number]
    ruling_landings, ruling_old = _ruling_freshness_from(parsed.ruling_date, context.trunk_landings)
    claim = context.claims_by_issue.get(issue.number)
    stage = _board_stage(issue, claim, context)
    idea = has_label(issue.labels, config.idea_label)
    unblocks_count = context.unblocks[issue.number]
    rank = _item_rank(issue, context)
    level = context.levels[issue.number]
    active_claim, claim_age, claim_old = _claim_projection(claim, context.claim_ages, observed_at)
    open_blockers = context.blockers[issue.number]
    container_progress = context.container_progress.get(issue.number)
    childless_verdict = verdict_if_childless(
        parsed, None if container_progress is None else container_progress.open_count
    )
    actionability = _ActionabilityFacts(
        kind=issue.kind,
        wait=active_wait_text(parsed.wait, context.today),
        active_claim=active_claim,
        open_blockers=open_blockers,
        repository=context.repository,
        storage=config.storage,
        contract=contract,
        contract_complete=parsed.contract_complete,
        idea=idea,
        operator_wait=waits_on_operator(parsed.wait) or parsed.cards_wait_on_operator,
        read_state=parsed.read_state,
        attempt=parsed.attempt,
        malformed_defect=(
            contract.defects[0] if parsed.read_state is BodyReadState.MALFORMED else None
        ),
        childless_container_reason=_childless_container_reason(
            issue.number, childless_verdict, config.storage
        ),
        childless_verdict=childless_verdict,
        held_container_reason=_held_children_reason(
            container_progress, context.unreadable_numbers, config.storage
        ),
    )
    actionable_reason = _actionable_reason(actionability)
    return BoardItem(
        number=issue.number,
        title=issue.title,
        labels=issue.labels,
        kind=issue.kind,
        priority_level=level,
        priority_category=rank.category,
        priority_bucket=rank.bucket,
        priority_order=rank.order,
        container=container_progress,
        container_parent=context.child_container.get(issue.number),
        scope=parsed.scope,
        whole=parsed.whole,
        contract=contract,
        next_step=contract.next,
        contract_complete=parsed.contract_complete,
        idea=idea,
        expectation_state=parsed.expectation_state,
        expectation_progress=parsed.expectation_progress,
        ruling_landings=ruling_landings,
        ruling_old=ruling_old,
        wait=actionability.wait,
        open_blockers=open_blockers,
        freed_on=freed_at,
        freed_days=(None if freed_at is None else max(0, (observed_at - freed_at).days)),
        stage=stage,
        age_days=max(0, (observed_at - forge_records.board_timestamp(issue.created_at)).days),
        idle_days=max(0, (observed_at - forge_records.board_timestamp(issue.updated_at)).days),
        active_claim=active_claim,
        claim_age=claim_age,
        claim_old=claim_old,
        unblocks_count=unblocks_count,
        score=_board_score(stage, unblocks_count, _single_concrete_next(contract.next)),
        actionable=actionable_reason is None,
        actionable_reason=actionable_reason,
        waits_on_operator=_waits_on_operator(actionability),
        closes_ended_attempt=_closes_ended_attempt(actionability),
        terminal_actionable_reason=(
            None if actionable_reason is None else protocol.terminal_text(actionable_reason)
        ),
        read_state=parsed.read_state,
        childless_verdict=childless_verdict,
        size=parsed.size,
        has_slices=bool(parsed.slices),
        caller=context.callers.get(issue.number),
    )


@dataclass(frozen=True)
class BoardBuildInputs:
    issues: tuple[Issue, ...]
    open_pull_requests: tuple[PullRequest, ...]
    recent_merged_pull_requests: tuple[PullRequest, ...]
    claims: tuple[protocol.ScopedClaim, ...]
    config: BoardConfig
    repository: str
    now: datetime
    today: date
    trunk_landings: tuple[datetime, ...] = ()
    # Every item a trunk commit's trailer names as landed, `sha` and all: the one
    # source of `landing_rows` and of the items trunk already lands, while
    # `trunk_landings` carries only timestamps, for ruling-freshness.
    trunk_landing_items: tuple[TrunkLandingItem, ...] = ()
    children: Mapping[int, ChildList] = field(default_factory=dict[int, ChildList])
    dependencies: Mapping[int, tuple[IssueDependency, ...]] = field(
        default_factory=dict[int, tuple[IssueDependency, ...]]
    )
    requests: int = 0
    # Each declared open item's last reopen, `None` when never reopened.
    reopened_at: Mapping[int, datetime | None] = field(default_factory=dict[int, datetime | None])
    # Each live claim's age, a committer date the caller read from the store's
    # git history because this build stays pure. Keyed by claim_id.
    claim_ages: Mapping[str, datetime] = field(default_factory=dict[str, datetime])
    # The board source's own fact (`BoardSource.lists_pull_requests`), never the storage
    # pin: a source that cannot list pull requests at all (as `state-ref`
    # cannot) still has an in-flight signal (a live
    # claim with a branch) but no landed one, so the two stay independent
    # booleans instead of one storage-shaped flag.
    open_pull_requests_supported: bool = True


def parsed_issue_body(issue: Issue, *, storage: Storage) -> ParsedBody:
    """`issue`'s body as read: malformed with the store's own defect where the store set the
    item aside."""
    if issue.unreadable is not None:
        return malformed_parsed_body((issue.unreadable,))
    return parse_body(issue.body, storage=storage)


def _parsed_bodies(issues: Sequence[Issue], config: BoardConfig) -> dict[int, ParsedBody]:
    return {issue.number: parsed_issue_body(issue, storage=config.storage) for issue in issues}


def build_board(inputs: BoardBuildInputs) -> Board:
    issues = inputs.issues
    recent_merged_pull_requests = inputs.recent_merged_pull_requests
    config = inputs.config
    repository = inputs.repository
    observed_at = inputs.now.astimezone(UTC)
    parsed_bodies = _parsed_bodies(issues, config)
    blockers: dict[int, tuple[IssueReference, ...]] = {
        issue.number: open_dependency_blockers(
            inputs.dependencies.get(issue.number, ()), repository
        )
        for issue in issues
    }
    unblocks = {issue.number: issue.open_dependents for issue in issues}
    container_progress = {
        issue.number: progress
        for issue in issues
        if (progress := _container_progress(issue, inputs.children, blockers)) is not None
    }
    child_container = _child_containers(container_progress)
    callers = effective_callers(issues, parsed_bodies, child_container)
    context = _BoardBuildContext(
        contracts={number: parsed.contract for number, parsed in parsed_bodies.items()},
        today=inputs.today,
        parsed_bodies=parsed_bodies,
        blockers=blockers,
        freed_on={
            issue.number: dependency_freed_on(inputs.dependencies.get(issue.number, ()), repository)
            for issue in issues
        },
        unblocks=unblocks,
        claims_by_issue=_claim_by_issue(inputs.claims),
        claim_ages=inputs.claim_ages,
        in_flight_references=associated_issues(inputs.open_pull_requests, repository)
        | touched_without_closing(inputs.open_pull_requests),
        landed_references=associated_issues(recent_merged_pull_requests, repository)
        | touched_without_closing(recent_merged_pull_requests)
        | frozenset(entry.item for entry in inputs.trunk_landing_items),
        open_branches=frozenset(pr.head_ref_name for pr in inputs.open_pull_requests),
        open_pull_requests_supported=inputs.open_pull_requests_supported,
        trunk_landings=inputs.trunk_landings,
        container_progress=container_progress,
        child_container=child_container,
        callers=callers,
        levels=board_priority.item_levels(
            issues,
            parsed_bodies,
            child_container,
            _local_blocker_numbers(blockers, repository),
        ),
        repository=repository,
        unreadable_numbers=frozenset(
            issue.number for issue in issues if issue.unreadable is not None
        ),
    )
    declared_merges = declared_work_item_merges(recent_merged_pull_requests, repository)
    ordered = tuple(
        sorted(
            (_board_item(issue, context, config, observed_at) for issue in issues),
            key=board_rank,
        )
    )
    per_issue_slices = (
        _uncut_slices(issue.number, parsed_bodies[issue.number].slices) for issue in issues
    )
    uncut = tuple(
        sorted(
            (finding for finding in per_issue_slices if finding is not None),
            key=lambda finding: finding.item,
        )
    )
    return Board(
        items=ordered,
        ready_now=tuple(item for item in ordered if item.actionable),
        stale=tuple(
            item
            for item in ordered
            if item.idle_days > STALE_IDLE_DAYS and item.stage is Stage.TEXT_ONLY
        ),
        recovery=tuple(
            item for item in ordered if _is_recovery(item, declared_merges, inputs.reopened_at)
        ),
        landings=landing_rows(
            inputs.trunk_landing_items, recent_merged_pull_requests, repository, config.storage
        ),
        uncut=uncut,
        repository=repository,
        requests=inputs.requests,
    )


@dataclass(frozen=True)
class _ActionabilityFacts:
    """Everything `_actionable_reason` decides on -- one owner for why an
    item cannot be claimed right now, bundled so the container rule sits
    beside every other reason instead of a special case at each call site."""

    kind: ItemKind | None
    wait: str | None
    active_claim: str | None
    open_blockers: tuple[IssueReference, ...]
    repository: str
    storage: Storage
    contract: Contract
    contract_complete: bool
    idea: bool
    operator_wait: bool
    read_state: BodyReadState = BodyReadState.VALID
    malformed_defect: ContractDefect | None = None
    childless_container_reason: str | None = None
    childless_verdict: ChildlessContainerVerdict | None = None
    held_container_reason: str | None = None
    attempt: AttemptStage | None = None


def _childless_container_reason(
    number: int,
    verdict: ChildlessContainerVerdict | None,
    storage: Storage,
) -> str | None:
    """What container `number`, with no open child, is up for when `SKIPPED`
    names it -- for a cuttable one not `next`'s first action,
    its `cut` -- or `None` for a closable one, which `close:`
    names."""
    match verdict:
        case CutVerdict(title=title):
            return _cut_slice_reason(number, storage, title)
        case UnprintableRowVerdict(row=row, key=key):
            return (
                f"slice row {row} {key} holds a line break or control character; "
                "make it one printable line"
            )
        case HeldVerdict(hold=hold):
            return hold.skipped_reason
        case _:
            return None


def _cut_slice_reason(number: int, storage: Storage, title: str) -> str:
    """The `SKIPPED` reason of a cuttable container `number` that is not
    `next`'s first action: its first uncut row `title`, quoted
    by `quoted_prose`, and the `cut` that row takes."""
    return f"cut slice {quoted_prose(title)}; run {cut_command(number, storage)}"


def _claim_or_completeness_reason(facts: _ActionabilityFacts) -> str | None:
    if facts.wait is not None:
        return f"waiting: {facts.wait}"
    if facts.active_claim is not None:
        return "claimed"
    if facts.open_blockers:
        return "blocked by " + ", ".join(
            open_blocker_label(reference, facts.repository, facts.storage)
            for reference in facts.open_blockers
        )
    if not facts.contract_complete:
        missing = ", ".join(missing_or_empty_sections(facts.contract))
        return f"body incomplete: {missing}"
    return None


def _waits_on_operator(facts: _ActionabilityFacts) -> bool:
    """Whether only the operator's ruling frees this item: its `wait` names the
    operator, or it has open option lines of which none went back to its head.
    That holds on a readable container, which `next` then never cuts, and on any
    other readable item while unclaimed. The label `NEEDS_OPERATOR_LABEL` is only
    a view and decides nothing. An idea waits on no ruling: `next` lists it apart."""
    if facts.idea or facts.read_state is BodyReadState.MALFORMED:
        return False
    if facts.kind is ItemKind.CONTAINER:
        return facts.operator_wait
    return facts.operator_wait and facts.active_claim is None


def _closes_ended_attempt(facts: _ActionabilityFacts) -> bool:
    """Whether `next` lists this item under `close:`: an unclaimed item that is no container,
    idea or operator wait, reads valid and whose attempt ended."""
    return (
        facts.kind is not ItemKind.CONTAINER
        and not facts.idea
        and facts.read_state is BodyReadState.VALID
        and facts.attempt is AttemptStage.ENDED
        and facts.active_claim is None
        and not _waits_on_operator(facts)
    )


def _attempt_reason(facts: _ActionabilityFacts) -> str | None:
    """Why a non-container is no work although nothing else holds it: its attempt ended and
    waits to be closed, or runs unclaimed without its outcome."""
    if _closes_ended_attempt(facts):
        return ATTEMPT_ENDED_REASON
    if facts.attempt is AttemptStage.RUNNING and facts.active_claim is None:
        return OUTCOME_MISSING
    return None


def _actionable_reason(facts: _ActionabilityFacts) -> str | None:
    if facts.idea:
        return IDEA_REASON
    # A malformed body is refused before the container rule, so it is never
    # offered as "claim a child".
    if facts.read_state is BodyReadState.MALFORMED and facts.malformed_defect is not None:
        return body_defect_text(facts.malformed_defect)
    if _waits_on_operator(facts):
        return WAITING_ON_OPERATOR
    if facts.kind is ItemKind.CONTAINER:
        held = facts.open_blockers and isinstance(facts.childless_verdict, CutVerdict)
        if facts.wait is not None or held:
            return _claim_or_completeness_reason(facts)
        return (
            facts.childless_container_reason
            or facts.held_container_reason
            or "container; claim a child"
        )
    return _attempt_reason(facts) or _claim_or_completeness_reason(facts)


def _held_children_reason(
    progress: ContainerProgress | None, unreadable_numbers: frozenset[int], storage: Storage
) -> str | None:
    """What holds a container whose open children do not read (ITEM-54) or live elsewhere."""
    numbers = [child.number for child in progress.open_children] if progress else []
    if progress is None or not unreadable_numbers.issuperset(numbers):
        return None
    foreign = ", ".join(map(str, progress.foreign_children))
    labels = ", ".join(items.item_label(number, storage) for number in numbers)
    held = (
        f"its open children do not read: {labels}" if numbers else "",
        f"waiting on {foreign}" if foreign else "",
    )
    return "; ".join(("container", *filter(None, held))) if any(held) else None


def merged_pull_request_floor(issues: tuple[Issue, ...], now: datetime) -> datetime:
    """The earliest merge that could still matter to a currently open issue.

    A pull request can only touch or close an issue that already exists, so
    nothing merged before the oldest still-open issue was filed can ever
    change any open item's stage. Anchoring the query here — instead of an
    arbitrary fixed window — is what lets a slice's "Refs #N"/"Part of #N"
    landing keep crediting its still-open epic for as long as the epic stays
    open, rather than for a fixed number of days after which the credit
    silently reverts.
    """
    return oldest_created_at(issues) or now
