"""Adopting a pull request (`docs/specs/adopt.spec.md`), run by `aco start --pr`: checks
the pull request, builds its lane, claims it exclusively and writes its `No-Item:` line; and
an item's lane on a pull request that declares it (`docs/specs/start.spec.md`, START-39), run
by `aco start <item> --pr`: the same checks and build, an issue claim, no body written."""

import argparse
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from . import (
    agent_identity,
    body,
    checkout,
    claim_names,
    cmd_start_claim,
    forge,
    forge_records,
    github_body_write,
    landing_grammar,
    policy,
    protocol,
    report,
    terminal,
)
from .session import RunContext

# Adopting runs as `aco start --pr`: the command a refusal tells the caller to run again.
_COMMAND = "start"
_GITHUB_ONLY_REFUSAL = (
    "aco start --pr is a github command; storage = state-ref has no pull requests to adopt"
)
_HEAD_IS_DEFAULT_BRANCH = (
    "pull request #{number} head branch '{foreign}' is recorded or guessed as this clone's default "
    "branch; run git fetch {remote} and git remote set-head {remote} -a, then start again"
)
_CLAIM_STANDS = f"the claim stands; run {_COMMAND} again"
_RE_READ_FAILED = (
    "pull request #{number} body could not be read before writing ({foreign}); " + _CLAIM_STANDS
)
_BODY_OVERWRITTEN = (
    "pull request #{number} body written, but overwritten in the meantime by {foreign} at {time}; "
    + _CLAIM_STANDS
)
_BODY_WRITTEN_OVER_CHANGE = (
    "pull request #{number} body written over a change by {foreign} at {time} adopt had not read; "
    "the claim stands; that change is only in the edit history"
)
_BODY_NOT_VERIFIED = (
    "pull request #{number} body written, not verified ({foreign}); " + _CLAIM_STANDS
)
_BODY_WRITE_FAILED = {
    github_body_write.BodyWriteOutcome.REFUSED: (
        "pull request #{number} body not written ({foreign}); " + _CLAIM_STANDS + ", or release it"
    ),
    github_body_write.BodyWriteOutcome.UNKNOWN: (
        "pull request #{number} body write sent, outcome unknown ({foreign}); " + _CLAIM_STANDS
    ),
}


@dataclass(frozen=True)
class _Adoption:
    """The pull request `start --pr` judged, as the main checkout read it."""

    context: policy.LandingCheckContext
    detail: forge.Landing
    kind: landing_grammar.NoItemKind

    @property
    def run(self) -> RunContext:
        return self.context.run

    @property
    def number(self) -> int:
        return self.detail.number


def _collision_refusal(standing: str) -> protocol.ClaimUnavailableError:
    return protocol.ClaimUnavailableError(f"{standing}; remove it, then run {_COMMAND} again")


def _moved_refusal(number: int) -> str:
    return f"pull request #{number} moved while adopt read it; run {_COMMAND} again"


def _pull_request_worktree(context: RunContext, number: int) -> Path:
    return checkout.sibling_worktree_path(context.toplevel, f"pr-{number}")


def _refuse_head_branch_collisions(context: RunContext, detail: forge.Landing) -> None:
    """ADOPT-17, ADOPT-38, ADOPT-09, ADOPT-13, ADOPT-10: the head branch must be a safe
    name other than this clone's default branch, nothing may stand where the lane would be
    built, and the remote's tip must still be the head the checks read."""
    number, branch = detail.number, detail.source_branch
    unsafe_head = policy.unsafe_head_branch_defect(detail)
    if unsafe_head is not None:
        raise protocol.ClaimUnavailableError(f"pull request #{number} {unsafe_head.message}")
    remote = context.configured_canonical_remote
    if checkout.is_default_branch(branch, context.recorded_default_branch):
        raise _refusal_around_foreign_text(_HEAD_IS_DEFAULT_BRANCH, number, branch, remote=remote)
    worktree = _pull_request_worktree(context, number)
    if os.path.lexists(worktree):
        raise _collision_refusal(f"{worktree} already exists")
    if checkout.branch_exists(branch):
        raise _collision_refusal(f"branch {branch!r} already exists here")
    moved = protocol.ClaimUnavailableError(_moved_refusal(number))
    head_sha = detail.head_sha
    if checkout.remote_branch_tip(remote, branch, directory=context.toplevel) != head_sha:
        raise moved
    try:
        checkout.fetch_remote_branches(
            remote, (branch, detail.default_branch), directory=context.toplevel
        )
    except protocol.ClaimError:
        if checkout.remote_branch_tip(remote, branch, directory=context.toplevel) is not None:
            raise
        raise moved from None
    if (
        checkout.commit_at(checkout.remote_tracking_ref(remote, branch), directory=context.toplevel)
        != head_sha
    ):
        raise moved


def _refusal_around_foreign_text(
    template: str, number: int, foreign: str, **words: object
) -> protocol.ClaimUnavailableError:
    return protocol.ClaimUnavailableError(
        report.refusal_around_foreign_text(template, foreign, number=number, **words)
    )


def _checked_write_refusal(
    number: int, error: forge.ForgeBodyOverwrittenError | forge.ForgeBodyNotVerifiedError
) -> protocol.ClaimUnavailableError:
    if isinstance(error, forge.ForgeBodyNotVerifiedError):
        return _refusal_around_foreign_text(_BODY_NOT_VERIFIED, number, error.cause)
    template = _BODY_WRITTEN_OVER_CHANGE if error.kept else _BODY_OVERWRITTEN
    return _refusal_around_foreign_text(template, number, error.editor, time=error.edited_at)


def _write_the_body(adoption: _Adoption, left_body: str, *, replacing: str) -> None:
    """ADOPT-24, ADOPT-25, ADOPT-27, ADOPT-28: writes `left_body` over `replacing`; the
    forge's own check says whether the write stands, and every failure leaves the claim
    standing."""
    number = adoption.number
    try:
        adoption.run.forge_writer.update_item_body(number, left_body, replacing=replacing)
    except (forge.ForgeBodyOverwrittenError, forge.ForgeBodyNotVerifiedError) as error:
        raise _checked_write_refusal(number, error) from error
    except protocol.ClaimError as error:
        template = _BODY_WRITE_FAILED[github_body_write.body_write_outcome(error)]
        raise _refusal_around_foreign_text(template, number, str(error)) from error


def _print_declaration(adoption: _Adoption) -> None:
    detail = adoption.detail
    classification = landing_grammar.NoItemClassification(adoption.kind)
    terminal.say(
        landing_grammar.pull_request_declaration(detail.number, detail.author, classification)
    )


def _leave_the_line(adoption: _Adoption, *, resumed: bool) -> None:
    """ADOPT-23, ADOPT-33: the body is read again right before it is written, and judged
    and composed from that copy by `policy.adoption_body`, which names the
    body to write or none when the line already stands."""
    number = adoption.number
    try:
        reread = adoption.run.forge.item_reference(number).body
    except protocol.ClaimError as error:
        raise _refusal_around_foreign_text(_RE_READ_FAILED, number, str(error)) from error
    left_body = policy.adoption_body(
        adoption.context,
        replace(adoption.detail, body=reread),
        adoption.kind,
        resumed=resumed,
    )
    if isinstance(left_body, landing_grammar.ClassificationDefect):
        raise protocol.ClaimUnavailableError(f"pull request #{number} {left_body.message}")
    if left_body is not None:
        _write_the_body(adoption, left_body, replacing=reread or "")
    _print_declaration(adoption)


def _claim_on_head_branch(
    context: RunContext, detail: forge.Landing, requested: protocol.ClaimRequest
) -> int:
    """Builds the lane on the head branch at the head the checks read, claims it as
    `requested` says and prints the claim."""
    branch = detail.source_branch
    claim_plan = cmd_start_claim.checked_lane_claim(requested, context, revision=detail.head_sha)
    if isinstance(claim_plan, int):
        return claim_plan
    worktree = cmd_start_claim.LaneWorktree(_pull_request_worktree(context, detail.number), branch)
    build = cmd_start_claim.LaneBuild(
        worktree=worktree,
        start_point=checkout.remote_tracking_ref(context.configured_canonical_remote, branch),
        moved_refusal=_moved_refusal(detail.number),
    )
    built = cmd_start_claim.claim_in_new_worktree(claim_plan, requested, context, build)
    if isinstance(built, int):
        return built
    claimed, live = built
    return cmd_start_claim.report_claim(claim_plan, claimed, live, context)


def _adopt_afresh(
    adoption: _Adoption, plan: policy.FreshAdoption, parsed: argparse.Namespace
) -> int:
    """Steps 8 to 11: builds the lane on the head branch, claims it exclusively
    (CLAIM-71) for the listing's path set, then writes the line."""
    _refuse_head_branch_collisions(adoption.run, adoption.detail)
    arguments = cmd_start_claim.ClaimArguments(
        base=plan.expected_head,
        branch=adoption.detail.source_branch,
        scope=list(plan.scope),
        whole=parsed.whole,
    )
    requested = cmd_start_claim.claim_request(arguments, adopted=True)
    status = _claim_on_head_branch(adoption.run, adoption.detail, requested)
    if status != 0:
        return status
    _leave_the_line(adoption, resumed=False)
    return 0


def _print_holders_claim(claim: protocol.ActiveClaim, storage: body.Storage) -> None:
    terminal.say(f"CLAIMED {claim_names.claim_subject(claim, storage)}: {claim.claim_id}")


def _resume(adoption: _Adoption, holder: policy.HolderResume) -> int:
    """ADOPT-26: the holder's rerun builds and claims nothing; it writes the
    line only when it is missing."""
    _print_holders_claim(holder.claim, adoption.context.storage)
    _leave_the_line(adoption, resumed=True)
    return 0


def _bounded(
    judge: Callable[[argparse.Namespace, RunContext], int],
    parsed: argparse.Namespace,
    context: RunContext,
) -> int:
    """Every refusal reaches the terminal as one escaped line of at most 200
    characters (`report.bounded_refusal`), whoever raised it."""
    try:
        return judge(parsed, context)
    except protocol.ClaimError as error:
        raise protocol.ClaimUnavailableError(report.bounded_refusal(str(error))) from error


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    return _bounded(_judge, parsed, context)


def run_work_item(parsed: argparse.Namespace, context: RunContext) -> int:
    return _bounded(_judge_work_item, parsed, context)


def _github_main_checkout(context: RunContext) -> RunContext:
    """The main checkout, as `start` reads it -- a linked worktree's own copy of the board
    configuration is never read -- refusing a storage that has no pull requests."""
    main = context.for_directory(
        checkout.main_checkout_root(toplevel=context.toplevel, command=_COMMAND),
        is_toplevel=True,
    )
    if main.config.storage is not body.Storage.GITHUB:
        raise protocol.ClaimUnavailableError(_GITHUB_ONLY_REFUSAL)
    return main


def _landing_check_context(main: RunContext) -> policy.LandingCheckContext:
    return policy.LandingCheckContext(
        main, main.forge.repository.path, main.config.storage, main.forge.item_reference
    )


def _judge(parsed: argparse.Namespace, context: RunContext) -> int:
    """Judges pull request `parsed.pull_request` from the main checkout, refuses with the
    first failing step, and adopts it."""
    agent = agent_identity.required_session_agent()
    main = _github_main_checkout(context)
    number = parsed.pull_request
    kind = landing_grammar.NoItemKind(parsed.no_item)
    adoption = _Adoption(
        _landing_check_context(main),
        main.forge.landing(number),
        kind,
    )
    outcome = policy.adoption_preflight(
        adoption.context,
        policy.AdoptionRequest(number, kind, agent, cmd_start_claim.DEFAULT_CLAIM_ROLE),
        adoption.detail,
        main.forge.item_reference(number),
        lambda: main.observation,
    )
    if isinstance(outcome, policy.AdoptionRefusal):
        raise protocol.ClaimUnavailableError(outcome.sentence)
    if isinstance(outcome, policy.FreshAdoption):
        return _adopt_afresh(adoption, outcome, parsed)
    return _resume(adoption, outcome)


def _refuse_unless_declared(main: RunContext, detail: forge.Landing, item: int) -> None:
    """START-41: the pull request's own body declares `Work-Item:` for `item` of this repository."""
    declared = policy.structural_classification(
        _landing_check_context(main),
        detail,
    )
    if isinstance(declared, landing_grammar.ClassificationDefect):
        raise protocol.ClaimUnavailableError(f"pull request #{detail.number} {declared.message}")
    wanted = landing_grammar.WorkItemClassification(
        forge_records.IssueReference(main.forge.repository.path, item)
    )
    if declared != wanted:
        raise protocol.ClaimUnavailableError(
            f"pull request #{detail.number} declares {declared}, not Work-Item: #{item}"
        )


def _judge_work_item(parsed: argparse.Namespace, context: RunContext) -> int:
    """START-40: judges pull request `parsed.pull_request` for item `parsed.item` from the
    main checkout and refuses with the first failing step; a rerun by the holder reprints its
    claim, anything else builds the lane and claims the item on it."""
    agent = agent_identity.required_session_agent()
    main = _github_main_checkout(context)
    number, item = parsed.pull_request, parsed.item
    if main.forge.item_reference(number).state is not forge.ItemState.OPEN:
        raise protocol.ClaimUnavailableError(policy.NOT_OPEN_FOR_ADOPTION.format(number=number))
    detail = main.forge.landing(number)
    _refuse_unless_declared(main, detail, item)
    holder = policy.adoption_holder(
        protocol.branch_holders(main.observation.claims, detail.source_branch),
        main.config.storage,
        agent,
        cmd_start_claim.DEFAULT_CLAIM_ROLE,
        protocol.IssueIdentity(item),
    )
    if isinstance(holder, policy.AdoptionRefusal):
        raise protocol.ClaimUnavailableError(holder.sentence)
    if holder is not None:
        _print_holders_claim(holder.claim, main.config.storage)
        return 0
    _refuse_head_branch_collisions(main, detail)
    arguments = cmd_start_claim.ClaimArguments(
        issue=item,
        base=detail.head_sha,
        branch=detail.source_branch,
        scope=parsed.scope,
        out_of_order=parsed.out_of_order,
        whole=parsed.whole,
    )
    return _claim_on_head_branch(main, detail, cmd_start_claim.claim_request(arguments))
