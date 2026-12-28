"""The claim `start` makes (`docs/specs/claim.spec.md`)."""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from . import (
    agent_identity,
    ahead_of_caller,
    board_read,
    body,
    checkout,
    claim_names,
    claim_overlap,
    forge,
    forge_records,
    items,
    landing_grammar,
    next_actions,
    policy,
    protocol,
    report,
    session,
    store,
    terminal,
    workboard,
)

DEFAULT_CLAIM_ROLE = "builder"


@dataclass(frozen=True)
class ClaimArguments:
    """What `claim_request` reads of the claim `start` makes."""

    base: str
    branch: str
    issue: int | None = None
    agent: str | None = None
    scope: list[str] | None = None
    out_of_order: str | None = None
    whole: str | None = None


def claim_request(arguments: ClaimArguments, *, adopted: bool = False) -> protocol.ClaimRequest:
    """The `protocol.ClaimRequest` a claim submits, `arguments.scope` bound as-is when
    given. Omitted -- an item's claim only; `start` refuses a lane without one first -- it
    binds the empty tuple: `checked_claim` replaces it with the item's own body scope
    before this request's scope ever reaches a wide-scope check or a write. It reads no
    checkout, since `start` checks its claim before the worktree exists. `adopted` claims
    a pull request's own head branch, whatever its prefix, as an issue-less lane."""
    agent = protocol.outbound_text(
        agent_identity.resolved_agent(arguments.agent), "agent", maximum=protocol.AGENT_MAX_LENGTH
    )
    branch = protocol.valid_branch({"branch": arguments.branch})
    issue = protocol.optional_issue_number(arguments.issue)
    identity = protocol.LaneIdentity() if adopted else protocol.resolved_identity(issue, branch)
    whole_reason = None if arguments.whole is None else body.bounded_whole_reason(arguments.whole)
    return protocol.ClaimRequest(
        identity=identity,
        agent=agent,
        role=DEFAULT_CLAIM_ROLE,
        base=arguments.base,
        branch=branch,
        scope=() if arguments.scope is None else protocol.valid_scope(arguments.scope),
        claim_id=uuid.uuid4().hex,
        out_of_order_reason=arguments.out_of_order,
        whole_reason=whole_reason,
        exclusive_branch=adopted,
    )


@dataclass(frozen=True)
class ScopeVersioning:
    """How much of the claimed scope's Git history the checkout already has, for the
    claim's cost line."""

    versioned_files: int
    versioned_files_total: int


_OUT_OF_ORDER_CHECK = "out-of-order"
_BLOCKED_CHECK = "blocked"
_DOWNGRADABLE_CHECKS = frozenset({_OUT_OF_ORDER_CHECK, _BLOCKED_CHECK})


@dataclass(frozen=True)
class _SliceCheck:
    """One slice-rule finding."""

    level: str
    check: str
    text: str

    def render(self) -> str:
        prefix = "ERROR" if self.level == "error" else "WARNING"
        return f"{prefix}: {protocol.terminal_text(self.text)}"


def _issue_reference_state(
    client: forge.ForgeReader,
    open_by_number: dict[int, forge_records.Issue],
    number: int,
) -> tuple[forge.ItemState, str | None, str | None]:
    open_issue = open_by_number.get(number)
    if open_issue is not None:
        return forge.ItemState.OPEN, open_issue.title, open_issue.body
    reference = board_read.fetch_issue_reference(client, number)
    return reference.state, reference.title, reference.body


def _out_of_order_check(
    projected: workboard.Board,
    issue: int | None,
    out_of_order_reason: str | None,
    storage: body.Storage,
) -> _SliceCheck | None:
    highest = next_actions.highest_scored_actionable(projected)
    if highest is None or issue is None:
        return None
    claimed_item = next((item for item in projected.items if item.number == issue), None)
    if claimed_item is None or workboard.precedence(highest) >= workboard.precedence(claimed_item):
        return None
    return _SliceCheck(
        "warning" if out_of_order_reason is not None else "error",
        _OUT_OF_ORDER_CHECK,
        f"higher-priority actionable item {items.item_label(highest.number, storage)} "
        f"(score {highest.score}) is free: {highest.title}; "
        "use --out-of-order REASON to proceed",
    )


def _blocked_check(
    item: workboard.BoardItem | None,
    out_of_order_reason: str | None,
    repository: str,
    storage: body.Storage,
) -> _SliceCheck | None:
    if item is None or not item.open_blockers:
        return None
    blockers = ", ".join(
        workboard.open_blocker_label(blocker, repository, storage) for blocker in item.open_blockers
    )
    return _SliceCheck(
        "warning" if out_of_order_reason is not None else "error",
        _BLOCKED_CHECK,
        f"{items.item_label(item.number, storage)} is blocked by {blockers} (open); "
        "pass --out-of-order REASON to claim it anyway",
    )


def _parent_checks(
    client: forge.ForgeReader, repository: str, issue: int, title: str, storage: body.Storage
) -> _SliceCheck | None:
    """Warn when a slice-shaped title names a parent GitHub does not record as one."""
    match = landing_grammar.slice_title_match(title)
    if match is None:
        return None
    slice_number, parent_item = match
    if items.names_no_item(parent_item, storage):
        return None
    parent = client.parent_issue(issue)
    if parent is not None and parent.reference == forge_records.IssueReference(
        repository, parent_item
    ):
        return None
    parent_label = items.item_label(parent_item, storage)
    return _SliceCheck(
        "warning",
        "missing-parent",
        f"looks like slice {slice_number} of {parent_label} but is no sub-issue "
        f"of {parent_label}; the parent inherits nothing",
    )


def _malformed_checks(item: workboard.BoardItem) -> tuple[_SliceCheck, ...] | None:
    """The one refusal a malformed block body gets -- every other
    body-contract check (blocker state, completeness) never runs, since
    neither the parsed projections nor the blocker set can be trusted once
    the body itself failed to read."""
    if item.read_state is body.BodyReadState.MALFORMED:
        return tuple(
            _SliceCheck("error", "body-contract", body.body_defect_text(defect))
            for defect in item.contract.defects
        )
    return None


def _body_checks(item: workboard.BoardItem, storage: body.Storage) -> tuple[_SliceCheck, ...]:
    malformed = _malformed_checks(item)
    if malformed is not None:
        return malformed
    contract = item.contract
    checks: list[_SliceCheck] = []
    # Read the two atomic facts directly rather than `item.actionable_reason`:
    # that reason is the *first* one `workboard._actionable_reason` finds (frozen,
    # claimed, blocked, then incomplete), so an item both blocked and incomplete
    # would report only "blocked" there -- masking the incomplete body this check
    # exists to name. A freshly `cut` child (an incomplete but defect-free
    # skeleton) is refused here exactly as it is invisible to `next`.
    if not item.contract_complete:
        missing = ", ".join(body.missing_or_empty_sections(contract))
        checks.append(
            _SliceCheck(
                "error",
                "body-incomplete",
                f"{items.item_label(item.number, storage)} body incomplete: {missing}",
            )
        )
    return tuple(checks)


@dataclass(frozen=True)
class _BoardReferenceLookup:
    """The board client, its repository, and the currently open issues it can
    resolve `#reference`s against — what every cross-issue slice/parent check
    below needs to look a referenced issue up."""

    client: forge.ForgeReader
    repository: str
    open_by_number: dict[int, forge_records.Issue]


def _slice_rule_checks(
    lookup: _BoardReferenceLookup,
    issue: int,
    projected: workboard.Board,
    out_of_order_reason: str | None,
    storage: body.Storage,
) -> tuple[_SliceCheck, ...]:
    checks: list[_SliceCheck] = []
    out_of_order = _out_of_order_check(projected, issue, out_of_order_reason, storage)
    if out_of_order is not None:
        checks.append(out_of_order)
    label = items.item_label(issue, storage)
    item = next((item for item in projected.items if item.number == issue), None)
    if item is not None and item.kind is body.ItemKind.CONTAINER:
        checks.append(_SliceCheck("error", "container", f"{label} is a container; claim a child"))
    blocked = _blocked_check(item, out_of_order_reason, lookup.repository, storage)
    if blocked is not None:
        checks.append(blocked)
    state, title, _body = _issue_reference_state(lookup.client, lookup.open_by_number, issue)
    if state is forge.ItemState.CLOSED:
        checks.append(_SliceCheck("error", "closed-issue", f"issue {label} is closed"))
    elif state is forge.ItemState.MISSING:
        checks.append(_SliceCheck("error", "missing-issue", f"issue {label} does not exist here"))
    if item is not None:
        checks.extend(_body_checks(item, storage))
    if title is not None:
        parent_check = _parent_checks(lookup.client, lookup.repository, issue, title, storage)
        if parent_check is not None:
            checks.append(parent_check)
    return tuple(checks)


def _claim_intent_from_request(
    request: protocol.ClaimRequest, operation_id: str, item_pin: protocol.ItemPin | None
) -> protocol.ClaimIntent:
    """`claim_request`'s validated `protocol.ClaimRequest`, converted to the store's own
    intent (`protocol.ClaimRequest` stays the CLI-facing input,
    `protocol.ClaimIntent` is what `protocol.apply` actually consumes), pinned to `item_pin`
    when the claim's checks judged a state-ref item open."""
    return protocol.ClaimIntent(
        identity=request.identity,
        agent=request.agent,
        role=request.role,
        base=protocol.ObjectId(request.base),
        branch=request.branch,
        scope=request.scope,
        claim_id=protocol.ClaimId(request.claim_id),
        operation_id=operation_id,
        whole_reason=request.whole_reason,
        item_pin=item_pin,
        exclusive_branch=request.exclusive_branch,
    )


def _claimed_item_pin(
    identity: protocol.ClaimIdentity, observed: protocol.ClaimState, storage: body.Storage
) -> protocol.ItemPin | None:
    """The state-ref item a claim's checks judged open, pinned to its blob in
    `observed`, the observation those checks read. `None` for a
    lane, and under `github`, whose forge holds the item's state while the
    ledger holds no fact of it; `None` too for an item `observed` lacks,
    which the checks already refuse as missing."""
    if storage is not body.Storage.STATE_REF or not isinstance(identity, protocol.IssueIdentity):
        return None
    item_id = items.format_item_id(identity.issue)
    oid = observed.items.get(item_id)
    return None if oid is None else protocol.ItemPin(item_id, oid)


LANE_CLAIM_SCOPE_REQUIRED = "lane claim requires --scope; a lane names no item to derive it from"


_CLAIM_SCOPE_MISSING = "item names no scope; pass --scope"


CLAIM_SCOPE_MISMATCH = "claim scope differs from the item's scope; correct the item first"


def _item_target_body(
    client: forge.ForgeReader,
    open_by_number: Mapping[int, forge_records.Issue],
    number: int,
    storage: body.Storage,
) -> str:
    """The item's own body for `_item_scope`/`_item_whole`:
    from `open_by_number` -- the open-board listing a claim needs anyway
    for its slice-rule checks -- when the target is open, so a derived
    scope costs no separate body read; a closed, missing, or pull-request
    target never appears there, and falls back to the one single-item
    lookup `_issue_reference_state` uses for the same reason, which
    refuses a missing item or a pull request by name."""
    issue = open_by_number.get(number)
    if issue is not None:
        return issue.body
    return board_read.item_body_or_refuse(client, number, command="start", storage=storage)


def _read_item_body(
    client: forge.ForgeReader,
    open_by_number: Mapping[int, forge_records.Issue],
    number: int,
    *,
    storage: body.Storage,
) -> body.ParsedBody:
    """Scope and whole readers refuse the target's first body defect."""
    raw_body = _item_target_body(client, open_by_number, number, storage)
    parsed = body.parse_body(raw_body, storage=storage)
    if parsed.read_state is body.BodyReadState.MALFORMED:
        defect = parsed.contract.defects[0]
        raise protocol.ClaimUnavailableError(
            f"{items.item_label(number, storage)} {body.body_defect_text(defect)}"
        )
    return parsed


def _item_scope(
    client: forge.ForgeReader,
    open_by_number: Mapping[int, forge_records.Issue],
    number: int,
    *,
    storage: body.Storage,
) -> tuple[str, ...] | None:
    return _read_item_body(client, open_by_number, number, storage=storage).scope


def _item_whole(
    client: forge.ForgeReader,
    open_by_number: Mapping[int, forge_records.Issue],
    number: int,
    *,
    storage: body.Storage,
) -> str | None:
    return _read_item_body(client, open_by_number, number, storage=storage).whole


def _whole_from_item_body(
    context: session.RunContext,
    identity: protocol.ClaimIdentity,
    *,
    open_by_number: Mapping[int, forge_records.Issue] | None,
) -> Callable[[], str | None] | None:
    """Read only the target when a wide claim has no explicit reason.

    Lane claims have no body fallback. Narrow claims and live start resumes
    avoid this read; a fallback that does read shares the scope reader's
    malformed-body refusal. Reuse the board listing when already available.
    """
    if not isinstance(identity, protocol.IssueIdentity):
        return None
    number = identity.issue

    def resolve() -> str | None:
        client = context.forge
        storage = context.config.storage
        return _item_whole(client, open_by_number or {}, number, storage=storage)

    return resolve


def _resolved_issue_scope(
    identity: protocol.IssueIdentity, context: session.RunContext, storage: body.Storage
) -> tuple[tuple[str, ...], dict[int, forge_records.Issue]]:
    """The scope of an item's claim that omitted `--scope`: the item's own body
    `scope = [...]`, paired with the open-board listing that reading it cost, which the
    slice-rule checks reuse rather than asking again."""
    client = context.forge
    open_by_number = {issue.number: issue for issue in client.list_open_board_issues()}
    board_read.require_readable_item(client, open_by_number.get(identity.issue))
    item_scope = _item_scope(client, open_by_number, identity.issue, storage=storage)
    if item_scope is None:
        raise protocol.ClaimUnavailableError(_CLAIM_SCOPE_MISSING)
    return item_scope, open_by_number


def _reject_scope_mismatch(
    open_by_number: Mapping[int, forge_records.Issue],
    target_issue: int,
    scope: tuple[str, ...],
    storage: body.Storage,
) -> None:
    """Refuses an explicit `--scope` whose canonical set differs from the
    target item's own body scope -- reusing the open board the claim
    fetches once, whether for a derived scope or for its
    slice-rule checks, so this costs no second forge read. A target item
    outside the fetched open list, or one with no `scope` field of its own,
    has nothing to differ from and is silently accepted. A derived scope always
    comes from this same body, so the comparison here is trivially satisfied
    -- never an extra read, just an inexpensive no-op check."""
    issue = open_by_number.get(target_issue)
    if issue is None:
        return
    item_scope = body.parse_body(issue.body, storage=storage).scope
    if item_scope is not None and item_scope != scope:
        raise protocol.ClaimUnavailableError(CLAIM_SCOPE_MISMATCH)


def scope_versioning(
    scope: tuple[str, ...],
    whole_reason: str | None,
    *,
    context: session.RunContext,
    whole_from_body: Callable[[], str | None] | None = None,
    revision: str | None = None,
) -> tuple[ScopeVersioning, str | None]:
    """A claim's local, forge-free scope checks (the comma guard,
    the wide-scope width gate) against the real checkout, run once the
    requested scope is final -- whether it came from `--scope` or was
    derived from the item's own body. Read from `context`'s directory via
    `-C` when it names one (`start`'s own resolved worktree,
    never a process-wide `os.chdir`) or the calling process's own cwd
    otherwise. The second element is the effective `whole_reason` the width
    gate actually admitted the scope with: `whole_reason`
    itself, or `whole_from_body()`'s own result when the gate tripped and
    needed it -- the caller's own claim persists this, not the raw
    `whole_reason` it passed in. Given `revision`, the scope is measured
    against that commit's tree instead of the checkout (
    `start`'s fetched trunk, before any worktree of it exists)."""
    versioned = checkout.versioned_paths(directory=context.directory, revision=revision)
    policy.reject_ungrounded_comma_scope(scope, versioned, flag="--scope")
    directories = checkout.scope_directories(
        scope, directory=context.directory, toplevel=lambda: context.toplevel, revision=revision
    )
    covered_file_count, versioned_file_count, _share, effective_whole_reason = (
        policy.reject_wide_scope(
            scope,
            versioned,
            whole_reason,
            directories=directories,
            whole_from_body=whole_from_body,
        )
    )
    return ScopeVersioning(covered_file_count, versioned_file_count), effective_whole_reason


@dataclass(frozen=True)
class _ClaimTargetContext:
    """The board-environment scalars `_claim_target_checks` needs beyond
    the claim request itself, bundled once instead of PLR0913's
    five-scalar ceiling: `storage` and `worktree` `checked_claim`
    already resolved before this point, and `open_by_number` -- the open
    board, when deriving the scope already fetched it, `None` otherwise --
    so an item's claim that did not derive its scope still fetches the
    board exactly once, inside `_claim_target_checks` itself."""

    storage: body.Storage
    worktree: Path
    open_by_number: dict[int, forge_records.Issue] | None


def _claim_target_checks(
    context: session.RunContext,
    requested: protocol.ClaimRequest,
    observed: protocol.ClaimState,
    target: _ClaimTargetContext,
) -> tuple[_SliceCheck, ...]:
    """The slice-rule checks against a claim's own target item, `()` for a lane
    claim -- there is no target item to check against. An item's claim reuses
    `target.open_by_number` when deriving the scope already fetched it, so this never
    re-fetches the open board a second time, then runs the mismatch and
    slice-rule gates against it."""
    if not isinstance(requested.identity, protocol.IssueIdentity):
        return ()
    target_issue = requested.identity.issue
    client = context.forge
    open_by_number = target.open_by_number
    if open_by_number is None:
        open_by_number = {issue.number: issue for issue in client.list_open_board_issues()}
    board_read.require_readable_item(client, open_by_number.get(target_issue))
    _reject_scope_mismatch(open_by_number, target_issue, requested.scope, target.storage)
    projected = board_read.build_board(
        context,
        tuple(observed.claims.values()),
        listings=board_read.OpenListings(tuple(open_by_number.values())),
        history=board_read.ClaimHistory(ages=board_read.claim_ages(target.worktree, observed)),
    )
    return _slice_rule_checks(
        _BoardReferenceLookup(client, client.repository.path, open_by_number),
        target_issue,
        projected,
        requested.out_of_order_reason,
        target.storage,
    )


@dataclass(frozen=True)
class _ClaimPlan:
    """What a claim's check phase accepted, and everything its commit phase
    writes and reports: `start` runs the two phases around the
    worktree it builds, so a refusal comes before the build."""

    requested: protocol.ClaimRequest
    storage: body.Storage
    versioning: ScopeVersioning
    checks: tuple[_SliceCheck, ...]
    intent: protocol.ClaimIntent

    @property
    def refused(self) -> bool:
        return any(check.level == "error" for check in self.checks)


@dataclass(frozen=True)
class _PreparedClaimScope:
    """A claim's resolved, validated scope paired with the store observation
    and open-board snapshot that resolving it produced."""

    requested: protocol.ClaimRequest
    observed: protocol.ClaimState
    storage: body.Storage
    versioning: ScopeVersioning
    open_by_number: dict[int, forge_records.Issue] | None


def _apply_scope_versioning(
    requested: protocol.ClaimRequest,
    context: session.RunContext,
    *,
    open_by_number: dict[int, forge_records.Issue] | None,
    revision: str,
) -> tuple[protocol.ClaimRequest, ScopeVersioning]:
    versioning, effective_whole = scope_versioning(
        requested.scope,
        requested.whole_reason,
        context=context,
        whole_from_body=_whole_from_item_body(
            context, requested.identity, open_by_number=open_by_number
        ),
        revision=revision,
    )
    return replace(requested, whole_reason=effective_whole), versioning


def held_refusal(
    live: protocol.ActiveClaim, identity: protocol.ClaimIdentity, branch: str
) -> protocol.ClaimConflictError:
    """The refusal of a claim on `identity` and `branch` while `live` stands on it,
    naming its holder (CLAIM-11, CLAIM-12)."""
    return protocol.ClaimConflictError(
        naming=partial(protocol.claimed_by_sentence, identity, branch, live)
    )


def _observe_unheld(
    requested: protocol.ClaimRequest, context: session.RunContext
) -> protocol.ClaimState:
    """The store observation, refused before anything is derived from it when a live
    claim already stands on the requested identity and branch."""
    observed = context.observation
    protocol.require_state_ref(observed)
    live = observed.claims.get(protocol.claim_key(requested.identity, requested.branch))
    if live is not None:
        raise held_refusal(live, requested.identity, requested.branch)
    return observed


def _prepare_claim_scope(
    requested: protocol.ClaimRequest,
    context: session.RunContext,
    *,
    revision: str,
) -> _PreparedClaimScope:
    """Resolve and validate the claim's scope alongside the store observation."""
    if requested.scope or not isinstance(requested.identity, protocol.IssueIdentity):
        # Scope already final: the local shape checks run first, so a comma
        # or width refusal never touches the store or the toplevel -- unless
        # the scope is wide and names no `--whole`, where the width gate
        # resolves the toplevel itself.
        requested, versioning = _apply_scope_versioning(
            requested, context, open_by_number=None, revision=revision
        )
        observed = _observe_unheld(requested, context)
        return _PreparedClaimScope(
            requested, observed, context.config.storage, versioning, open_by_number=None
        )
    # `--scope` omitted in issue mode: the item's own scope comes from
    # the store and usually the forge, each observed once, here.
    observed = _observe_unheld(requested, context)
    storage = context.config.storage
    scope, open_by_number = _resolved_issue_scope(requested.identity, context, storage)
    requested, versioning = _apply_scope_versioning(
        replace(requested, scope=scope), context, open_by_number=open_by_number, revision=revision
    )
    return _PreparedClaimScope(requested, observed, storage, versioning, open_by_number)


def checked_claim(
    requested: protocol.ClaimRequest, context: session.RunContext, *, revision: str
) -> _ClaimPlan:
    """A claim's check phase: every refusal it meets before its one ledger write --
    the holder, the scope's shape and width, the store and the target's slice rules.
    Refusing slice rules come back in the plan for the caller to report; every other
    refusal raises. `revision` names the commit the scope is measured against."""
    prepared = _prepare_claim_scope(requested, context, revision=revision)
    checks = _claim_target_checks(
        context,
        prepared.requested,
        prepared.observed,
        _ClaimTargetContext(prepared.storage, context.toplevel, prepared.open_by_number),
    )
    return _ClaimPlan(
        requested=prepared.requested,
        storage=prepared.storage,
        versioning=prepared.versioning,
        checks=checks,
        intent=_claim_intent_from_request(
            prepared.requested,
            uuid.uuid4().hex,
            _claimed_item_pin(prepared.requested.identity, prepared.observed, prepared.storage),
        ),
    )


def checked_lane_claim(
    requested: protocol.ClaimRequest, context: session.RunContext, *, revision: str
) -> _ClaimPlan | int:
    """`checked_claim` for a lane `start` claims: the holder's conflict is named as the
    user's own storage names it, and a refusing check is reported -- the exit status
    `2` comes back instead of a plan."""
    try:
        plan = checked_claim(requested, context, revision=revision)
    except protocol.ClaimConflictError as error:
        raise claim_names.named_refusal(error, context.config.storage) from error
    if plan.refused:
        for check in plan.checks:
            terminal.warn(check.render())
        return 2
    return plan


def print_claim_checks(plan: _ClaimPlan) -> None:
    for check in plan.checks:
        terminal.say(check.render())
    identity = plan.requested.identity
    if (
        plan.requested.out_of_order_reason is not None
        and isinstance(identity, protocol.IssueIdentity)
        and not any(check.check in _DOWNGRADABLE_CHECKS for check in plan.checks)
    ):
        label = items.item_label(identity.issue, plan.storage)
        terminal.say(
            f"hint: --out-of-order was not needed for {label}: nothing free ranks above it "
            "and nothing blocks it; aco refuses a start that needs one"
        )


def committed_claim(
    plan: _ClaimPlan, writer: session.RunContext
) -> tuple[protocol.ActiveClaim, tuple[protocol.ActiveClaim, ...]]:
    """A claim's commit phase: the plan's one ledger write, made from the checkout `writer`
    stands for, with every live claim after it."""
    requested = plan.requested
    new_state = writer.transition(
        store.transition_subject("claim", requested.identity, requested.branch), plan.intent
    )
    claimed = new_state.claims[protocol.claim_key(requested.identity, requested.branch)]
    return claimed, tuple(new_state.claims.values())


def print_claimed(
    claimed: protocol.ActiveClaim,
    *,
    versioning: ScopeVersioning,
    overlap: claim_overlap.ClaimOverlap,
    context: session.RunContext,
) -> None:
    """`CLAIMED`, the cost line, and before them the warnings of an overlap
    that could not read a branch or the trunk; after them, the listed code
    the claim's scope meets."""
    storage = context.config.storage
    for warning in overlap.warnings:
        terminal.say(warning)
    terminal.say(f"CLAIMED {claim_names.claim_subject(claimed, storage)}: {claimed.claim_id}")
    terminal.say(
        claim_overlap.claim_cost_line(
            versioning.versioned_files, versioning.versioned_files_total, overlap, storage
        )
    )
    _print_listed_code(claimed.scope, context)


def _print_listed_code(scope: tuple[str, ...], context: session.RunContext) -> None:
    listed = board_read.ahead_of_caller_list(context)
    if isinstance(listed, ahead_of_caller.Unavailable):
        terminal.say(ahead_of_caller.unavailable_line(listed))
        return
    for entry in ahead_of_caller.entries_meeting(listed, scope):
        terminal.say(ahead_of_caller.entry_line(entry, context.config.storage))


def report_claim(
    plan: _ClaimPlan,
    claimed: protocol.ActiveClaim,
    live: tuple[protocol.ActiveClaim, ...],
    context: session.RunContext,
) -> int:
    overlap = claim_overlap.claim_overlap(claimed, live, context)
    print_claimed(claimed, versioning=plan.versioning, overlap=overlap, context=context)
    return 0


@dataclass(frozen=True)
class LaneWorktree:
    """The lane worktree and its branch."""

    path: Path
    branch: str


@dataclass(frozen=True)
class LaneBuild:
    """The worktree build and its caller-owned refusal wording."""

    worktree: LaneWorktree
    start_point: str
    moved_refusal: str


def print_lane_worktree(target: LaneWorktree) -> None:
    terminal.say(f"worktree: {target.path}")
    terminal.say(f"branch: {target.branch}")


def _remove_refused_worktree(target: LaneWorktree) -> None:
    """Undo a build whose claim was refused after the check
    phase passed, saying so: a refusal must leave no worktree
    or branch behind. When git will not remove the worktree, that is said
    too, beside the refusal rather than in its place."""
    try:
        outcome = checkout.remove_linked_worktree(target.path, branch=target.branch)
    except protocol.ClaimError as error:
        terminal.warn(
            f"worktree {target.path} and branch '{target.branch}' this start created "
            f"kept: git failure: {error}",
        )
        return
    if outcome.branch.fate is checkout.BranchFate.REMOVED:
        terminal.warn(
            f"removed worktree {target.path} and branch '{target.branch}' this start created",
        )
        return
    terminal.warn(
        f"removed worktree {target.path} this start created; "
        f"branch '{target.branch}' {outcome.branch.fate}: {outcome.branch.reason}",
    )


def validate_built_worktree(
    request: protocol.ClaimRequest,
    target: LaneWorktree,
    context: session.RunContext,
    *,
    moved_refusal: str,
) -> None:
    """Validate the built checkout against the checked request and the main
    checkout's recorded default branch. The caller owns the repair message
    when the start point moved between checking and building (START-26)."""
    try:
        checkout.validate_checkout(
            request,
            default_branch=lambda: context.recorded_default_branch,
            directory=target.path,
        )
    except checkout.CheckoutBaseMismatchError as error:
        raise protocol.ClaimUnavailableError(moved_refusal) from error


def report_uncertain_worktree_claim(error: protocol.ClaimError, target: LaneWorktree) -> int:
    """A claim write whose outcome the store cannot tell after its push was
    sent: the claim may have landed, so the worktree it may name stays, and
    the next invocation resumes whichever it finds (START-25)."""
    status = report.render_error(error)
    terminal.warn(
        f"the claim's push was sent, its outcome unknown; worktree {target.path} and "
        f"branch '{target.branch}' kept; run start again to resume it",
    )
    return status


def refuse_built_worktree(error: protocol.ClaimError, target: LaneWorktree) -> int:
    try:
        return report.render_error(error)
    finally:
        # A refusal that cannot be written (a closed stderr) must still
        # leave nothing behind (START-18).
        _remove_refused_worktree(target)


def claim_in_new_worktree(
    plan: _ClaimPlan,
    requested: protocol.ClaimRequest,
    context: session.RunContext,
    build: LaneBuild,
) -> tuple[protocol.ActiveClaim, tuple[protocol.ActiveClaim, ...]] | int:
    """Build around a checked claim, retaining the pair only for an uncertain write."""
    worktree = build.worktree
    checkout.create_linked_worktree(
        worktree.path,
        branch=worktree.branch,
        start_point=build.start_point,
        directory=context.toplevel,
    )
    print_lane_worktree(worktree)
    print_claim_checks(plan)
    try:
        validate_built_worktree(requested, worktree, context, moved_refusal=build.moved_refusal)
        # The lane's own lineage stamp and fetch anchor start at its claim (CAS-09).
        return committed_claim(plan, context.for_lane_worktree(worktree.path))
    except protocol.UncertainWriteError as error:
        return report_uncertain_worktree_claim(
            claim_names.named_refusal(error, context.config.storage), worktree
        )
    except protocol.ClaimError as error:
        return refuse_built_worktree(
            claim_names.named_refusal(error, context.config.storage), worktree
        )
