"""The `start` command (`docs/specs/start.spec.md`)."""

import argparse
from dataclasses import dataclass
from enum import StrEnum

from . import (
    agent_identity,
    body,
    checkout,
    claim_names,
    claim_overlap,
    cmd_start_claim,
    cmd_start_pull_request,
    forge,
    items,
    landing_grammar,
    protocol,
    usage,
)
from .session import RunContext

_MOVED_REFUSAL = "the trunk moved after start checked it; run start again"
_START_COMMAND = "start"
_LANE_BRANCH_REFUSAL = "--branch must be fix/<slug> or docs/<slug>"
_START_DESCRIPTION = (
    "Opens a lane in one command: an item's, an issue-less fix or docs branch's, an open "
    "pull request's, or an item's on an open pull request's own head branch. Creates the "
    "linked worktree and branch from the canonical remote's own trunk when neither exists "
    "yet, then claims it; a second call against the same worktree only claims, or reports "
    "the live claim."
)


class Form(StrEnum):
    """The four lanes `start` opens, each named by the arguments that select it."""

    ITEM = "<item>"
    BRANCH = "--branch"
    PULL_REQUEST = "--pr"
    ITEM_ON_PULL_REQUEST = "<item> with --pr"


# Each option that only some forms take: its flag, its parsed attribute, and the forms it goes with.
_FORM_OPTIONS = (
    ("--slug", "slug", (Form.ITEM,)),
    ("--out-of-order", "out_of_order", (Form.ITEM, Form.ITEM_ON_PULL_REQUEST)),
    ("--scope", "scope", (Form.ITEM, Form.BRANCH, Form.ITEM_ON_PULL_REQUEST)),
    ("--no-item", "no_item", (Form.PULL_REQUEST,)),
)


def add_parser(commands: usage.Subcommands, name: str) -> None:
    start = commands.add_parser(
        name,
        help="open a lane: create its linked worktree and branch, then claim it",
        description=_START_DESCRIPTION,
    )
    start.add_argument("item", type=items.parse_item_reference, nargs="?", help=usage.ITEM_REF_HELP)
    start.add_argument(
        "--branch",
        help="open an issue-less lane on this fix/<slug> or docs/<slug> branch; needs --scope",
    )
    start.add_argument(
        "--pr",
        dest="pull_request",
        type=usage.positive_int,
        metavar="N",
        help=(
            "open a lane on this open pull request's head branch; needs --no-item, or an item "
            "whose Work-Item: line the pull request declares"
        ),
    )
    start.add_argument(
        "--no-item",
        choices=[kind.value for kind in landing_grammar.NoItemKind],
        help="with --pr: the issue-less classification the pull request would declare",
    )
    start.add_argument(
        "--scope",
        action="append",
        help=(
            "a repository-relative path; repeat --scope for more than one path; an item's "
            "own body scope when omitted, always required with --branch"
        ),
    )
    start.add_argument(
        "--slug",
        help=(
            "an item's worktree/branch slug; derived from its title (lowercase, at most "
            "40 characters) when omitted"
        ),
    )
    start.add_argument("--whole", metavar="REASON", help=usage.WHOLE_HELP)
    start.add_argument("--out-of-order", metavar="REASON", help=usage.OUT_OF_ORDER_HELP)
    start.refused_combination = refused_combination


def _given_forms(parsed: argparse.Namespace) -> list[Form]:
    selected = {
        Form.ITEM: parsed.item,
        Form.BRANCH: parsed.branch,
        Form.PULL_REQUEST: parsed.pull_request,
    }
    given = [form for form, value in selected.items() if value is not None]
    return [Form.ITEM_ON_PULL_REQUEST] if given == [Form.ITEM, Form.PULL_REQUEST] else given


def form(parsed: argparse.Namespace) -> Form:
    """The one form a parsed command line names; `refused_combination` has refused any other."""
    [named] = _given_forms(parsed)
    return named


def refused_combination(parsed: argparse.Namespace) -> str | None:
    """The parser's refusal of arguments that name no single lane or carry an option the
    lane's form does not take (START-32)."""
    if len(_given_forms(parsed)) != 1:
        *listed, last = Form
        return f"name exactly one of {', '.join(listed)}, or {last}"
    named = form(parsed)
    for flag, attribute, forms in _FORM_OPTIONS:
        if getattr(parsed, attribute) is not None and named not in forms:
            return f"{flag} goes only with {' or '.join(forms)}"
    if named is Form.PULL_REQUEST and parsed.no_item is None:
        return f"{Form.PULL_REQUEST} requires {Form.ITEM} or --no-item"
    return None


@dataclass(frozen=True)
class _Lane:
    """What `start` opens: the identity its claim carries and the worktree and branch it builds."""

    identity: protocol.ClaimIdentity
    target: cmd_start_claim.LaneWorktree
    naming: checkout.StartNaming


def _runs_in_lane_worktree(context: RunContext, lane_branch: str) -> bool:
    """Whether `start` runs inside a linked worktree checked out on
    `lane_branch` -- the live claim's own lane, whatever slug
    its path carries."""
    caller = checkout.resolve_path_checkout(context.toplevel)
    return (
        caller is not None
        and caller.kind is checkout.CheckoutKind.LINKED_WORKTREE
        and caller.branch == lane_branch
    )


def _is_own_claim(live: protocol.ActiveClaim) -> bool:
    """Whether `live` is this session's own claim in `start`'s claiming role -- the only one
    `start` resumes, on the lane's computed branch or from inside its own worktree.
    `protocol.claim_key` is an issue-only key for a `protocol.IssueIdentity`, so a claim
    found under it may belong to another agent, another role or another branch."""
    return protocol.held_by(
        live, agent_identity.resolved_agent(), cmd_start_claim.DEFAULT_CLAIM_ROLE
    )


RESUME_SCOPE_MISMATCH = "live claim scope differs; release it first"


def _refuse_resume_scope_mismatch(live: protocol.ActiveClaim, parsed: argparse.Namespace) -> None:
    if parsed.scope is not None and protocol.valid_scope(parsed.scope) != live.scope:
        raise protocol.ClaimUnavailableError(RESUME_SCOPE_MISMATCH)


def _checked_start_resume(
    live: protocol.ActiveClaim,
    parsed: argparse.Namespace,
    *,
    context: RunContext,
    revision: str | None = None,
) -> cmd_start_claim.ScopeVersioning:
    """Every refusal `start`'s resume of `live` can meet, run before anything
    is printed or built: an explicit `--scope` that disagrees
    with the live claim's own stored scope (resume must
    not silently ignore it), then the stored scope's own shape and width
    against `context`'s checkout -- or `revision`, the fetched trunk a gone
    worktree is rebuilt from. `--whole` is never required here even when the
    live scope is wide, since the stored claim's own `whole_reason` already
    justified it once."""
    _refuse_resume_scope_mismatch(live, parsed)
    whole_reason = (
        live.whole_reason if parsed.whole is None else body.bounded_whole_reason(parsed.whole)
    )
    versioning, _effective_whole = cmd_start_claim.scope_versioning(
        live.scope,
        whole_reason,
        context=context,
        revision=revision,
    )
    return versioning


def _print_start_resume(
    live: protocol.ActiveClaim,
    observed: protocol.ClaimState,
    context: RunContext,
    versioning: cmd_start_claim.ScopeVersioning,
) -> None:
    """`start`'s own resume path: prints the
    same `CLAIMED ...`/cost-line grammar a fresh claim prints, for the live
    claim `run` already found in the store -- the same
    `observed.claims` lookup `status`/`release` use -- rather than minting a
    second, fresh id for an item that already has one."""
    overlap = claim_overlap.claim_overlap(live, tuple(observed.claims.values()), context)
    cmd_start_claim.print_claimed(live, versioning=versioning, overlap=overlap, context=context)


def _start_branch_and_slug(parsed: argparse.Namespace, context: RunContext) -> tuple[str, str]:
    """The lane branch and slug `start` builds for an open item, refusing a
    missing or closed one, an unusable slug, and an unsafe prefix before any
    git write."""
    number = parsed.item
    item = context.forge.item_reference(number)
    label = items.item_label(number, context.config.storage)
    if item.state is forge.ItemState.MISSING:
        raise protocol.ClaimUnavailableError(f"issue {label} does not exist here")
    if item.state is forge.ItemState.CLOSED:
        raise protocol.ClaimUnavailableError(f"issue {label} is closed")
    slug = (
        agent_identity.validate_slug(parsed.slug)
        if parsed.slug is not None
        else agent_identity.slug_from_title(item.title or "")
    )
    prefix = agent_identity.branch_prefix_for_identity()
    branch = f"{prefix}/issue-{number}-{slug}"
    agent_identity.refuse_unsafe_start_branch(branch, prefix=prefix)
    return branch, slug


def _item_lane(parsed: argparse.Namespace, context: RunContext) -> _Lane:
    branch, slug = _start_branch_and_slug(parsed, context)
    path = checkout.sibling_worktree_path(context.toplevel, f"issue-{parsed.item}-{slug}")
    return _Lane(
        protocol.resolved_identity(parsed.item, branch),
        cmd_start_claim.LaneWorktree(path, branch),
        checkout.ITEM_NAMING,
    )


def _branch_lane(parsed: argparse.Namespace, context: RunContext) -> _Lane:
    """The issue-less lane `--branch` names, refusing a branch that is no `fix/<slug>` or
    `docs/<slug>` (START-34), a missing `--scope` (START-35) and a missing identity
    (START-03) before any git write."""
    branch = parsed.branch
    if not protocol.is_issueless_lane_branch(branch):
        raise protocol.ClaimUnavailableError(_LANE_BRANCH_REFUSAL)
    prefix, _separator, slug = branch.partition("/")
    agent_identity.validate_slug(slug, subject="--branch slug")
    if parsed.scope is None:
        raise protocol.ClaimUnavailableError(cmd_start_claim.LANE_CLAIM_SCOPE_REQUIRED)
    agent_identity.required_session_agent()
    path = checkout.sibling_worktree_path(context.toplevel, f"{prefix}-{slug}")
    return _Lane(
        protocol.LaneIdentity(), cmd_start_claim.LaneWorktree(path, branch), checkout.BRANCH_NAMING
    )


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """Opens the lane of the form the command line names."""
    match form(parsed):
        case Form.PULL_REQUEST:
            return cmd_start_pull_request.run(parsed, context)
        case Form.ITEM_ON_PULL_REQUEST:
            return cmd_start_pull_request.run_work_item(parsed, context)
        case _:
            return _open_own_lane(parsed, context)


def _open_own_lane(parsed: argparse.Namespace, context: RunContext) -> int:
    """Checks, then builds: a worktree already standing -- the
    caller's own lane, or a prior `start`'s at the computed path -- is
    claimed in place; otherwise the claim is checked against the freshly
    fetched trunk before the worktree is built, so a refusal leaves
    nothing behind. The item, the store, and every check the claim makes
    read the main checkout's own board configuration, never a lane
    worktree's the caller stands in or claims in: a lane may be changing
    its `board.toml`."""
    caller = context
    main_context = caller.for_directory(
        checkout.main_checkout_root(toplevel=caller.toplevel, command=_START_COMMAND),
        is_toplevel=True,
    )
    lane = (
        _branch_lane(parsed, main_context)
        if form(parsed) is Form.BRANCH
        else _item_lane(parsed, main_context)
    )
    target, branch = lane.target, lane.target.branch
    observed = main_context.observation
    protocol.require_state_ref(observed)
    live = observed.claims.get(protocol.claim_key(lane.identity, branch))
    inside = live is not None and _runs_in_lane_worktree(caller, live.branch)
    if live is not None and not (_is_own_claim(live) and (inside or live.branch == branch)):
        # Before the worktree is judged or a scope derived: whatever this session would
        # find there is the holder's to commit, remove or correct (START-16).
        refusal = cmd_start_claim.held_refusal(live, lane.identity, branch)
        raise claim_names.named_refusal(refusal, main_context.config.storage)
    if live is not None and inside:
        own_lane = cmd_start_claim.LaneWorktree(caller.toplevel, live.branch)
        return _claim_in_start_worktree(parsed, main_context, own_lane, observed, live)
    if checkout.existing_start_worktree(target.path, branch, lane.naming):
        return _claim_in_start_worktree(parsed, main_context, target, observed, live)
    if live is not None:
        return _rebuild_and_resume(parsed, main_context, target, observed, live)
    return _check_build_and_claim(parsed, main_context, target)


def _start_claim_request(
    parsed: argparse.Namespace, *, base: str, branch: str
) -> protocol.ClaimRequest:
    """The claim `start` asks for: this session's own agent as the builder."""
    return cmd_start_claim.claim_request(
        cmd_start_claim.ClaimArguments(
            issue=parsed.item,
            base=base,
            branch=branch,
            scope=parsed.scope,
            out_of_order=parsed.out_of_order,
            whole=parsed.whole,
        )
    )


def _claim_in_start_worktree(
    parsed: argparse.Namespace,
    context: RunContext,
    target: cmd_start_claim.LaneWorktree,
    observed: protocol.ClaimState,
    live: protocol.ActiveClaim | None,
) -> int:
    """Claim, or resume `live`, in a worktree that already stands: nothing is
    built, so a refusal has nothing to undo, and a claim whose outcome the
    store cannot tell says the worktree stays as a fresh build's would
    (START-25). `context` is the main checkout's; the scope is measured at the
    worktree's own `HEAD`, the claim's base, and the worktree is judged only
    once every check of the claim itself has passed."""
    if live is not None:
        versioning = _checked_start_resume(live, parsed, context=context.for_directory(target.path))
        cmd_start_claim.print_lane_worktree(target)
        _print_start_resume(live, observed, context, versioning)
        return 0
    cmd_start_claim.print_lane_worktree(target)
    base = checkout.git_output(["rev-parse", "HEAD"], directory=target.path)
    requested = _start_claim_request(parsed, base=base, branch=target.branch)
    # The main checkout's one observation, the same snapshot the lookup above
    # read (CAS-53): nothing fetched since.
    plan = cmd_start_claim.checked_lane_claim(requested, context, revision=base)
    if isinstance(plan, int):
        return plan
    checkout.validate_checkout(
        requested,
        default_branch=lambda: context.recorded_default_branch,
        directory=target.path,
    )
    cmd_start_claim.print_claim_checks(plan)
    try:
        claimed, claims = cmd_start_claim.committed_claim(
            plan, context.for_lane_worktree(target.path)
        )
    except protocol.UncertainWriteError as error:
        return cmd_start_claim.report_uncertain_worktree_claim(
            claim_names.named_refusal(error, context.config.storage), target
        )
    except protocol.ClaimConflictError as error:
        raise claim_names.named_refusal(error, context.config.storage) from error
    return cmd_start_claim.report_claim(plan, claimed, claims, context)


def _track_own_branch(target: cmd_start_claim.LaneWorktree, context: RunContext) -> None:
    """Point the lane branch's upstream at its own branch on the canonical
    remote, which need not exist yet. The build tracks the trunk only so a
    refused start can delete the fresh branch as merged (START-18); once the
    claim holds, a bare push or pull must never touch the trunk (START-31)."""
    branch_section = f"branch.{target.branch}"
    checkout.git_output(
        ["config", f"{branch_section}.remote", context.configured_canonical_remote],
        directory=target.path,
    )
    checkout.git_output(
        ["config", f"{branch_section}.merge", f"refs/heads/{target.branch}"],
        directory=target.path,
    )


def _rebuild_and_resume(
    parsed: argparse.Namespace,
    context: RunContext,
    target: cmd_start_claim.LaneWorktree,
    observed: protocol.ClaimState,
    resumed: protocol.ActiveClaim,
) -> int:
    """A live claim of this session's whose worktree is gone: its scope is
    checked against the fetched trunk first, then the worktree is built
    again from that trunk and the claim reprinted, never a second one
    minted. A worktree that stands on another commit -- another fetch moved
    the trunk after the checks -- is removed again, as a fresh build's is
    (START-18)."""
    trunk_ref = context.fetched_trunk_ref()
    trunk = checkout.commit_at(trunk_ref, directory=context.toplevel)
    versioning = _checked_start_resume(resumed, parsed, context=context, revision=trunk)
    checked = _start_claim_request(parsed, base=trunk, branch=target.branch)
    checkout.create_linked_worktree(
        target.path, branch=target.branch, start_point=trunk_ref, directory=context.toplevel
    )
    cmd_start_claim.print_lane_worktree(target)
    try:
        cmd_start_claim.validate_built_worktree(
            checked, target, context, moved_refusal=_MOVED_REFUSAL
        )
    except protocol.ClaimError as error:
        return cmd_start_claim.refuse_built_worktree(error, target)
    _track_own_branch(target, context)
    _print_start_resume(resumed, observed, context, versioning)
    return 0


def _check_build_and_claim(
    parsed: argparse.Namespace, context: RunContext, target: cmd_start_claim.LaneWorktree
) -> int:
    """Fetch the trunk, run the claim's check phase against that one commit,
    then build the worktree from the trunk and run the commit phase. A refusal after the build
    removes it again (START-18): the trunk
    moved under another fetch meanwhile, the new worktree failing the claim's
    own checkout preconditions, or the ledger refusing the write -- a claim
    or close that landed after the checks, a store it cannot reach -- also
    once a sent push was rejected and the store re-read nothing of it
    written. Only a sent write whose outcome the store cannot
    tell keeps the worktree and says so (START-25). An interrupt or an
    unexpected error is no refusal."""
    trunk_ref = context.fetched_trunk_ref()
    trunk = checkout.commit_at(trunk_ref, directory=context.toplevel)
    # The main checkout observed afresh, never the observation the
    # item-existence read already holds: the fetch above may take a while,
    # and the claim must read the item as it stands once the fetch is done,
    # not the snapshot that read took (CAS-55).
    check_context = context.observed_afresh()
    requested = _start_claim_request(parsed, base=trunk, branch=target.branch)
    plan = cmd_start_claim.checked_lane_claim(requested, check_context, revision=trunk)
    if isinstance(plan, int):
        return plan
    result = cmd_start_claim.claim_in_new_worktree(
        plan,
        requested,
        check_context,
        cmd_start_claim.LaneBuild(
            worktree=target,
            start_point=trunk_ref,
            moved_refusal=_MOVED_REFUSAL,
        ),
    )
    if isinstance(result, int):
        return result
    _track_own_branch(target, check_context)
    claimed, claims = result
    return cmd_start_claim.report_claim(plan, claimed, claims, check_context)
