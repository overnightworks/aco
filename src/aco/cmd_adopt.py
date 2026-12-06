"""Adopting a pull request (`docs/specs/adopt.spec.md`), run by `aco start --pr`: checks
the pull request, builds its lane, claims it exclusively and writes its `No-Item:` line."""

import argparse
import os
from dataclasses import dataclass, replace
from pathlib import Path

from . import (
    body,
    checkout,
    cmd_claim,
    forge,
    github_body_write,
    policy,
    protocol,
    report,
    terminal,
    workboard,
)
from .session import RunContext

# Adopting runs as `aco start --pr`: the command a refusal tells the caller to run again.
_COMMAND = "start"
_GITHUB_ONLY_REFUSAL = (
    "aco start --pr is a github command; storage = state-ref has no pull requests to adopt"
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
    """The pull request `adopt` judged, as the main checkout read it."""

    context: policy.LandingCheckContext
    detail: forge.Landing
    kind: workboard.NoItemKind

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


def _refuse_head_branch_collisions(adoption: _Adoption) -> None:
    """ADOPT-17, ADOPT-09, ADOPT-13, ADOPT-10: the head branch must be a safe
    name, nothing may stand where the lane would be built, and the remote's
    tip must still be the head the checks read."""
    context, number = adoption.run, adoption.number
    branch = adoption.detail.source_branch
    unsafe_head = policy.unsafe_head_branch_defect(adoption.detail)
    if unsafe_head is not None:
        raise protocol.ClaimUnavailableError(f"pull request #{number} {unsafe_head.message}")
    worktree = _pull_request_worktree(context, number)
    if os.path.lexists(worktree):
        raise _collision_refusal(f"{worktree} already exists")
    if checkout.branch_exists(branch):
        raise _collision_refusal(f"branch {branch!r} already exists here")
    remote = context.configured_canonical_remote
    moved = protocol.ClaimUnavailableError(_moved_refusal(number))
    head_sha = adoption.detail.head_sha
    if checkout.remote_branch_tip(remote, branch, directory=context.toplevel) != head_sha:
        raise moved
    try:
        checkout.fetch_remote_branches(
            remote, (branch, context.default_branch), directory=context.toplevel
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
    classification = workboard.NoItemClassification(adoption.kind)
    terminal.say(workboard.pull_request_declaration(detail.number, detail.author, classification))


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
    if isinstance(left_body, workboard.ClassificationDefect):
        raise protocol.ClaimUnavailableError(f"pull request #{number} {left_body.message}")
    if left_body is not None:
        _write_the_body(adoption, left_body, replacing=reread or "")
    _print_declaration(adoption)


def _adopt_afresh(
    adoption: _Adoption, plan: policy.FreshAdoption, parsed: argparse.Namespace, agent: str
) -> int:
    """Steps 8 to 11: builds the lane on the head branch, claims it exclusively
    (CLAIM-71) for the listing's path set, then writes the line."""
    context, branch = adoption.run, adoption.detail.source_branch
    _refuse_head_branch_collisions(adoption)
    arguments = cmd_claim.ClaimArguments(
        agent=agent,
        base=plan.expected_head,
        branch=branch,
        scope=list(plan.scope),
        whole=parsed.whole,
    )
    requested = cmd_claim.claim_request(arguments, adopted=True)
    claim_plan = cmd_claim.checked_lane_claim(requested, context, revision=plan.expected_head)
    if isinstance(claim_plan, int):
        return claim_plan
    worktree = cmd_claim.LaneWorktree(_pull_request_worktree(context, adoption.number), branch)
    build = cmd_claim.LaneBuild(
        worktree=worktree,
        start_point=checkout.remote_tracking_ref(context.configured_canonical_remote, branch),
        command=_COMMAND,
        moved_refusal=_moved_refusal(adoption.number),
    )
    built = cmd_claim.claim_in_new_worktree(claim_plan, requested, context, build)
    if isinstance(built, int):
        return built
    claimed, live = built
    cmd_claim.report_claim(claim_plan, claimed, live, context, as_json=False)
    _leave_the_line(adoption, resumed=False)
    return 0


def _resume(adoption: _Adoption, holder: policy.HolderResume) -> int:
    """ADOPT-26: the holder's rerun builds and claims nothing; it writes the
    line only when it is missing."""
    claim = holder.claim
    terminal.say(
        f"CLAIMED {workboard.claim_subject(claim, adoption.context.storage)}: {claim.claim_id}"
    )
    _leave_the_line(adoption, resumed=True)
    return 0


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """Every refusal reaches the terminal as one escaped line of at most 200
    characters (`report.bounded_refusal`), whoever raised it."""
    try:
        return _judge(parsed, context)
    except protocol.ClaimError as error:
        raise protocol.ClaimUnavailableError(report.bounded_refusal(str(error))) from error


def _judge(parsed: argparse.Namespace, context: RunContext) -> int:
    """Judges pull request `parsed.pull_request` from the main checkout, as
    `start` does -- a linked worktree's own copy of the board configuration is
    never read -- refuses with the first failing step, and adopts it."""
    main = context.for_directory(
        checkout.main_checkout_root(toplevel=context.toplevel, command=_COMMAND),
        is_toplevel=True,
    )
    storage = main.config.storage
    if storage is not body.Storage.GITHUB:
        raise protocol.ClaimUnavailableError(_GITHUB_ONLY_REFUSAL)
    number = parsed.pull_request
    agent = parsed.agent
    kind = workboard.NoItemKind(parsed.no_item)
    adoption = _Adoption(
        policy.LandingCheckContext(
            main, main.forge.repository.path, storage, main.forge.item_reference
        ),
        main.forge.landing(number),
        kind,
    )
    outcome = policy.adoption_preflight(
        adoption.context,
        policy.AdoptionRequest(number, kind, agent, cmd_claim.DEFAULT_CLAIM_ROLE),
        adoption.detail,
        main.forge.item_reference(number),
        lambda: main.observation,
    )
    if isinstance(outcome, policy.AdoptionRefusal):
        raise protocol.ClaimUnavailableError(outcome.sentence)
    if isinstance(outcome, policy.FreshAdoption):
        return _adopt_afresh(adoption, outcome, parsed, agent)
    return _resume(adoption, outcome)
