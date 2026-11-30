"""Shared board reads, builds, claim history, validation, post-write hints,
and live-body gates before item rewrites."""

import sys
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import (
    ahead_of_caller,
    body,
    checkout,
    forge,
    github,
    protocol,
    recurring_audit,
    state_history,
    workboard,
)
from .session import RunContext


def parent_closable_number(
    client: forge.ForgeReader, closed_child: int, storage: body.Storage
) -> int | None:
    """The container `closed_child`'s own landing may just have completed
    (the parent hint `release --merged`/`item close` share): its
    parent, read fresh, when every other child is already closed too and no
    undispatched `[[slice]]` row, open or returned option line or operator wait
    is left -- `workboard.closable_container_number` is the one owner for that
    decision, reused rather than re-derived board-wide for one relation.
    `None` covers every non-container parent, a parent of another repository
    (its own repository closes it), one still
    holding another open child, an already-closed parent (a second close
    would only refuse), or no parent at all. The container decision runs
    before the parent's own state read, so an unreadable parent
    (never a container by kind) is answered `None` rather than
    refusing a close that already stood."""
    parent = client.parent_issue(closed_child)
    if parent is None or parent.reference.repository != client.repository.path:
        return None
    children = client.list_children(parent.reference.number)
    closable = workboard.closable_container_number(parent, children, storage)
    if closable is None:
        return None
    parent_is_open = client.item_reference(closable).state is forge.ItemState.OPEN
    return closable if parent_is_open else None


# A stable invariant of the board's own ruling-freshness read,
# not something an operator tunes: `RULING_OLD_AFTER_LANDINGS` (10) is the
# most any ruling ever needs counted, so this bounds `git log`'s walk deep
# enough that no realistic ruling window is ever truncated. A recurring audit's
# landings entry may count up to this depth (`recurring_audit.MAX_LANDINGS`).
TRUNK_LANDING_DEPTH = recurring_audit.MAX_LANDINGS


def validated_dependencies(
    issues: tuple[workboard.Issue, ...], fetched: dict[int, tuple[workboard.IssueDependency, ...]]
) -> dict[int, tuple[workboard.IssueDependency, ...]]:
    """`fetched`, keyed by the given issues, each list checked against its own
    listing count: a length mismatch or a duplicated dependency is the same
    class of malformed forge response as a disagreeing container summary --
    named loud rather than guessed through."""
    validated: dict[int, tuple[workboard.IssueDependency, ...]] = {}
    for issue in issues:
        dependencies = fetched.get(issue.number, ())
        distinct = {dependency.reference for dependency in dependencies}
        length = len(dependencies)
        if length != issue.blocked_by_count or len(distinct) != length:
            raise forge.ForgeMalformedResponseError(
                f"GitHub returned a malformed board blocked-by list for #{issue.number}: "
                f"listing total_blocked_by={issue.blocked_by_count}, detail length={length}"
            )
        validated[issue.number] = dependencies
    return validated


def fetch_issue_reference(client: forge.ForgeReader, number: int) -> forge.ItemReference:
    """The live state, title, and body of issue `number` from `client`.

    Called only for a claim target that the already-fetched open board
    didn't resolve as OPEN — a closed or missing issue never appears in
    `list_open_board_issues`, so those two states need their own targeted
    lookup; this is that lookup, kept to one issue at a time rather than a
    repository-wide query.
    """
    return client.item_reference(number)


def board_read_after_write[BoardRead](read: Callable[[], BoardRead]) -> BoardRead | str:
    """`read`'s result, or the one hint that replaces it, for a board read a
    command runs once its own write already committed (`release --merged`,
    `item close`): a forge hiccup (LAND-38) or a
    board read refusal (LAND-65) can only downgrade that report, never undo
    or fail the write, so this is the one owner of which refusals become a
    hint and what it says."""
    try:
        return read()
    except forge.ForgeError as error:
        return _board_read_hint(error, "once the forge is reachable")
    except protocol.MalformedStateTreeError as error:
        return _board_read_hint(error, "once it is repaired")


def _board_read_hint(refusal: protocol.ClaimError, until: str) -> str:
    """The one wording every post-write command shares: it
    names the write rather than a landing, since `item close` lands
    nothing, and advises the one board read that runs as printed."""
    return (
        f"hint: could not read the board to report what this write freed ({refusal}); "
        f"run `aco board --json` {until}"
    )


def print_board_read_hint(hint: str, *, as_json: bool) -> None:
    """Print `board_read_after_write`'s hint on the channel both of its
    callers share: stderr under `--json`, so stdout stays one JSON document,
    and stdout in text mode, in place of the lines the read would have
    printed."""
    print(hint, file=sys.stderr if as_json else sys.stdout)


def missing_item_refusal(number: int, client: forge.ForgeReader, storage: body.Storage) -> str:
    """The refusal sentence for a missing item number -- every forge-backed
    command that checks `client.item_reference(number).state is
    forge.ItemState.MISSING` before acting shares this one sentence rather
    than typing it out again. The repository slot is the canonical remote's
    own path: `owner/repo` on a forge host, the bare remote's local path
    for a forge-less remote under `state-ref` (PIN-28)."""
    return f"{workboard.item_label(number, storage)} does not exist in {client.repository.path}"


# A container's children are their own `gh list_children` subprocess call;
# an unbounded pool would spawn one worker per container on a large board.
# This caps that fan-out -- a stable invariant of this executor, not
# something an operator tunes. `_fetch_children` gives it a dedicated
# executor sized to exactly this constant, so the cap holds regardless of
# whether the three base board reads below have already finished.
BOARD_CHILD_FETCH_CONCURRENCY = 4


def _fetch_children(
    client: forge.BoardSource, container_numbers: tuple[int, ...]
) -> dict[int, workboard.ChildList]:
    """Every container's children, at most `BOARD_CHILD_FETCH_CONCURRENCY`
    `gh` subprocesses at a time; excess containers queue behind it."""
    if not container_numbers:
        return {}
    workers = min(len(container_numbers), BOARD_CHILD_FETCH_CONCURRENCY)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            number: pool.submit(client.list_children, number) for number in container_numbers
        }
        return {number: future.result() for number, future in futures.items()}


def fetch_dependencies(
    client: forge.BoardSource, issue_numbers: tuple[int, ...]
) -> dict[int, tuple[workboard.IssueDependency, ...]]:
    """Every named issue's `blocked_by` dependencies, at most
    `BOARD_CHILD_FETCH_CONCURRENCY` `gh` subprocesses at a time -- run only
    after `build_board`'s base reads and children wave have already finished,
    so this wave never overlaps them."""
    if not issue_numbers:
        return {}
    workers = min(len(issue_numbers), BOARD_CHILD_FETCH_CONCURRENCY)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            number: pool.submit(client.list_board_dependencies, number) for number in issue_numbers
        }
        return {number: future.result() for number, future in futures.items()}


def fetch_validated_dependencies(
    client: forge.BoardSource, issues: tuple[workboard.Issue, ...]
) -> dict[int, tuple[workboard.IssueDependency, ...]]:
    """The validated `blocked_by` dependencies of every issue that reports a
    positive blocker count: the one place that picks the issues to fetch."""
    candidates = tuple(issue for issue in issues if issue.blocked_by_count > 0)
    fetched = fetch_dependencies(client, tuple(issue.number for issue in candidates))
    return validated_dependencies(candidates, fetched)


@dataclass(frozen=True)
class ClaimHistory:
    """The git-history reads one board build needs, bundled so `build_board` stays
    under the five-argument ceiling: `ages` is read from an already-fetched
    `ClaimState`, never from a second observation; `trunk_landings` is the trunk
    walk a caller that counts landings itself already made (`None`: the build walks)."""

    ages: Mapping[str, datetime] = field(default_factory=dict)
    trunk_landings: tuple[checkout.TrunkLanding, ...] | None = None


@dataclass(frozen=True)
class LandingReads:
    """What a merged release already read before its board report, bundled so
    `build_board` stays under the five-argument ceiling:
    the dependency wave `workboard.freed_item_numbers` needed for the same candidate
    set, and the trunk ref the release judged its landing on, which the
    board walks instead of the trunk as the last fetch left it."""

    dependencies: dict[int, tuple[workboard.IssueDependency, ...]]
    trunk_ref: str


@dataclass(frozen=True)
class OpenListings:
    """The open issue listing a board is built from and, when a caller already holds them,
    the open pull request rows (`None`: the build lists them), bundled so `build_board`
    stays under the five-argument ceiling and a watch compares the rows its board used."""

    issues: tuple[workboard.Issue, ...]
    pull_requests: tuple[workboard.PullRequest, ...] | None = None


def _open_pull_requests(
    pool: ThreadPoolExecutor, client: forge.BoardSource, listings: OpenListings
) -> Future[tuple[workboard.PullRequest, ...]]:
    """The open pull request rows: the listing on `pool`, or the rows `listings` holds."""
    held = listings.pull_requests
    if held is None:
        return pool.submit(client.list_open_board_pull_requests)
    return pool.submit(lambda: held)


def fetch_open_listings(client: forge.BoardSource) -> OpenListings:
    """The open issue and open pull request listings, read concurrently."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        issues = pool.submit(client.list_open_board_issues)
        pull_requests = pool.submit(client.list_open_board_pull_requests)
        return OpenListings(issues.result(), pull_requests.result())


def trunk_landing_items(
    trunk_landings: tuple[checkout.TrunkLanding, ...],
) -> tuple[workboard.TrunkLandingItem, ...]:
    """Sha and date of every item a trunk commit's trailer lands: the Landungen
    view and `Stage.CODE_LANDED` read these, while `trunk_landings` keeps the
    timestamps of commits that classify no work item too."""
    return tuple(
        workboard.TrunkLandingItem(number, landing.sha, landing.committed_at)
        for landing in trunk_landings
        if isinstance(landing.classification, workboard.TrunkWorkItemClassification)
        for number in landing.classification.numbers
    )


def _reopen_candidates(
    issues: tuple[workboard.Issue, ...],
    merged_pull_requests: tuple[workboard.PullRequest, ...],
    repository: str,
) -> tuple[int, ...]:
    """The open issues a merged pull request declares: the only ones whose reopen
    time the recovery reading asks for."""
    declared = workboard.declared_work_item_merges(merged_pull_requests, repository)
    return tuple(issue.number for issue in issues if issue.number in declared)


def build_board(
    context: RunContext,
    claims: tuple[protocol.ActiveClaim, ...],
    *,
    listings: OpenListings | None = None,
    history: ClaimHistory | None = None,
    landing: LandingReads | None = None,
) -> workboard.Board:
    history = history or ClaimHistory()
    now = datetime.now(UTC)
    client = context.forge
    config = context.config
    listings = listings or OpenListings(client.list_open_board_issues())
    issues = listings.issues
    since = workboard.merged_pull_request_floor(issues, now)
    # The summary only hints whether a sub-issue list is worth fetching: one
    # saying 0 (or absent, `children_total is None`) skips the request.
    container_numbers = tuple(
        issue.number
        for issue in issues
        if issue.kind is body.ItemKind.CONTAINER and issue.children_total
    )
    # Open and recently-merged pull requests and each container's children are independent reads
    # once `since` is known, so fetching them on separate threads instead of one after another
    # overlaps their `gh` subprocess wait time. Children get their own executor
    # (`_fetch_children`) so their concurrency stays capped at `BOARD_CHILD_FETCH_CONCURRENCY`
    # even once these two base reads finish and free their own pool's workers. The dependency
    # wave runs afterward instead (below), so it never overlaps them.
    with ThreadPoolExecutor(max_workers=2) as pool:
        open_pull_requests = _open_pull_requests(pool, client, listings)
        merged_pull_requests = pool.submit(client.list_recent_merged_board_pull_requests, since)
        children = _fetch_children(client, container_numbers)
        open_pull_request_rows = open_pull_requests.result()
        merged_pull_request_rows = merged_pull_requests.result()
    if landing is None:
        dependencies = fetch_validated_dependencies(client, issues)
        trunk_ref = context.trunk_ref
    else:
        # A merged release already fetched and validated this candidate set
        # (`cmd_release._release_landing`) and judged its landing on its own trunk ref.
        dependencies, trunk_ref = landing.dependencies, landing.trunk_ref
    trunk_landings = history.trunk_landings
    if trunk_landings is None:
        trunk_landings = checkout.trunk_landings(
            trunk_ref, TRUNK_LANDING_DEPTH, directory=context.toplevel
        )
    reopened_at = client.reopened_at(
        _reopen_candidates(issues, merged_pull_request_rows, client.repository.path)
    )
    return workboard.build_board(
        workboard.BoardBuildInputs(
            issues=issues,
            open_pull_requests=open_pull_request_rows,
            recent_merged_pull_requests=merged_pull_request_rows,
            claims=claims,
            config=config,
            repository=client.repository.path,
            now=now,
            today=context.today(),
            trunk_landings=tuple(landing.committed_at for landing in trunk_landings),
            trunk_landing_items=trunk_landing_items(trunk_landings),
            children=children,
            dependencies=dependencies,
            requests=client.requests,
            reopened_at=reopened_at,
            claim_ages=history.ages,
            open_pull_requests_supported=client.lists_pull_requests,
        )
    )


def claim_ages(worktree: Path, state: protocol.ClaimState) -> dict[str, datetime]:
    """Each live claim's age in an already-fetched state -- one batched read
    of `state.tip`'s history (`state_history.claim_ages`), never a git
    call per claim.
    """
    if state.tip is None:
        return {}
    return state_history.claim_ages(worktree=worktree, tip=state.tip, claims=state.claims.values())


@dataclass(frozen=True)
class _ObservedBoard:
    """`observed_board`'s own result: the projected board, plus every live
    claim it was built from -- `next`'s own `parallel_set`
    needs each claim's scope for its overlap notes, and this is
    the one fetch that already read them, never a second store observation
    for the same run. `trunk_landings` is the one walk of the trunk the board was
    built from, which a recurring audit counts landings in."""

    board: workboard.Board
    live_claims: tuple[protocol.ScopedClaim, ...]
    trunk_landings: tuple[checkout.TrunkLanding, ...]


@dataclass(frozen=True)
class _StoreAndIssues:
    """`_store_observation_and_issues`'s own result: the context's
    observation of the claim state and the open-issue list, read
    concurrently rather than one after the other -- neither
    reads the other's result. Under `github` both are round trips a board
    build pays; under `state-ref` the forge already holds the observation
    and the item files before the threads start, so neither
    thread pays a round trip."""

    observed: protocol.ClaimState
    issues: tuple[workboard.Issue, ...]


def _store_observation_and_issues(context: RunContext) -> _StoreAndIssues:
    """The claim-state fetch (`ls-remote` + `fetch`) and the open-issue list
    overlap on separate threads: a board build that needs
    both -- every one that has not already been handed a pre-fetched
    `issues` tuple -- pays the longer wait, not the sum. The forge
    is resolved first, on this thread, so its refusals keep their order and
    the context's facts are read once, before either thread asks for them;
    the state-ref board already reads the context's one observation there,
    which the observing thread then finds held."""
    client = context.forge
    with ThreadPoolExecutor(max_workers=2) as pool:
        observation = pool.submit(lambda: context.observation)
        issues = pool.submit(client.list_open_board_issues)
        return _StoreAndIssues(observation.result(), issues.result())


def observed_board(
    context: RunContext,
    *,
    listings: OpenListings | None = None,
) -> _ObservedBoard:
    """`board`/`next` share this: the store's live claims, projected
    onto forge board data (claims come from the store; the
    forge is the board's own data source)."""
    if listings is None:
        fetched = _store_observation_and_issues(context)
        observed, listings = fetched.observed, OpenListings(fetched.issues)
    else:
        # A caller that already fetched the listings itself (`next`) has
        # nothing left to overlap the state fetch with.
        observed = context.observation
    live_claims = tuple(observed.claims.values())
    trunk_landings = checkout.trunk_landings(
        context.trunk_ref, TRUNK_LANDING_DEPTH, directory=context.toplevel
    )
    projected = build_board(
        context,
        live_claims,
        listings=listings,
        history=ClaimHistory(claim_ages(context.toplevel, observed), trunk_landings),
    )
    return _ObservedBoard(projected, live_claims, trunk_landings)


def pull_request_sentence(number: int, *, command: str) -> str:
    """The refusal sentence for a pull request named where `command` needs an issue."""
    return f"#{number} is a pull request, not an issue; {command} needs an issue"


def item_or_refuse(
    client: forge.ForgeReader, number: int, *, command: str, storage: body.Storage
) -> forge.ItemReference:
    """The live reference of issue `number`, or a by-name refusal before any
    write: `rule` and `ask` both target one existing issue, never a pull
    request -- a pull request exists only on a forge, so that refusal
    keeps the forge's own `#n`."""
    reference = client.item_reference(number)
    if reference.state is forge.ItemState.MISSING:
        raise protocol.ClaimUnavailableError(
            f"{workboard.item_label(number, storage)} does not exist"
        )
    if reference.is_landing:
        raise protocol.ClaimUnavailableError(pull_request_sentence(number, command=command))
    return reference


def item_body_or_refuse(
    client: forge.ForgeReader, number: int, *, command: str, storage: body.Storage
) -> str:
    """The live body of issue `number`, or `item_or_refuse`'s refusal."""
    return item_or_refuse(client, number, command=command, storage=storage).body or ""


def require_readable_item(client: forge.ForgeReader, issue: workboard.Issue | None) -> None:
    """Refuses a board row the state-ref store set aside as unreadable with
    the store's own refusal for that item (PIN-14, PIN-15), the one sentence a
    single-item read of it prints. A row on any other storage is never
    unreadable, so this does nothing there."""
    if issue is not None and issue.unreadable is not None:
        client.item_reference(issue.number)


def _item_state(
    target: ahead_of_caller.ItemTarget, own_forge: forge.ForgeReader
) -> tuple[ahead_of_caller.ItemState, str | None]:
    reader = own_forge if target.repository is None else github.GitHubForge(target.repository)
    try:
        return ahead_of_caller.state_of(reader.item_reference(target.number)), None
    except protocol.ClaimError as error:
        return ahead_of_caller.ItemState.UNREADABLE, str(error)


def ahead_of_caller_reading(
    context: RunContext,
) -> tuple[ahead_of_caller.JudgedEntry, ...] | ahead_of_caller.Unavailable:
    """The trunk's list of code built ahead of its caller with each entry's
    item read once per distinct reference, or why the list is unavailable.
    The trunk's copy counts, never the worktree's."""
    try:
        text = checkout.file_at_revision(
            ahead_of_caller.LIST_PATH, revision=context.trunk_ref, directory=context.toplevel
        )
    except (protocol.ClaimError, UnicodeDecodeError) as error:
        return ahead_of_caller.Unavailable(f"{ahead_of_caller.LIST_PATH} cannot be read: {error}")
    parsed = ahead_of_caller.parse(text or "")
    if isinstance(parsed, ahead_of_caller.Unavailable):
        return parsed
    states = {
        target: _item_state(target, context.forge)
        for target in dict.fromkeys(entry.item for entry in parsed)
    }
    return tuple(ahead_of_caller.JudgedEntry(entry, *states[entry.item]) for entry in parsed)


class _AuditTrunk:
    """The trunk walk the audits are judged against: the board's own until an
    anchor names a commit it lacks, then the walk of the freshly fetched trunk,
    read once for every entry."""

    def __init__(self, context: RunContext, landings: tuple[checkout.TrunkLanding, ...]) -> None:
        self._context = context
        self._landings = landings
        self._fetched = False

    def holding(self, anchor: recurring_audit.Anchor) -> tuple[checkout.TrunkLanding, ...]:
        if not self._fetched and recurring_audit.is_off_trunk(anchor, self._landings):
            self._landings = checkout.trunk_landings(
                self._context.fetched_trunk_ref(),
                TRUNK_LANDING_DEPTH,
                directory=self._context.toplevel,
            )
            self._fetched = True
        return self._landings


def _audit_finding(
    context: RunContext, entry: recurring_audit.RecurringAudit, trunk: _AuditTrunk
) -> recurring_audit.Finding | None:
    try:
        anchor = recurring_audit.anchor_in(context.forge.newest_labelled_issues(entry.label))
        landings = trunk.holding(anchor) if anchor is not None else ()
    except protocol.ClaimError as error:
        return recurring_audit.unavailable(entry, str(error))
    return recurring_audit.verdict(entry, anchor, landings, context.today())


def recurring_audit_reading(
    context: RunContext, trunk_landings: tuple[checkout.TrunkLanding, ...]
) -> tuple[recurring_audit.Finding, ...]:
    """The due or unavailable audits of the configuration, one anchor listing per
    entry and none without an entry; `trunk_landings` is the walk the board was built
    from."""
    trunk = _AuditTrunk(context, trunk_landings)
    findings = (_audit_finding(context, entry, trunk) for entry in context.config.audit)
    return tuple(finding for finding in findings if finding is not None)
