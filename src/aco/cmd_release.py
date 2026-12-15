"""The `release` command (`docs/specs/release.spec.md`)."""

import argparse

from . import checkout, claim_names, claim_release, lane_record_file, protocol, report
from .session import RunContext

KEEP_WORKTREE_FLAG = "--keep-worktree"


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`release`'s own `--json` envelope: every refusal past the parser (REL-01's usage errors
    are `invalid_usage`) is caught here and reported as `precondition_failed`."""
    as_json = parsed.json
    try:
        lane_record_file.require_abandoned_release(parsed.record, parsed.abandoned)
        claim_release.release_transition(
            _release_request(parsed), context, _release_branch_for(parsed)
        )
    except protocol.ClaimError as error:
        # Only a refusal that names an item needs the storage, so a refusal that does not
        # still reaches the envelope when the board configuration cannot be read.
        if error.naming is not None:
            error = claim_names.named_refusal(error, context.config.storage)
        return report.refuse(
            claim_release.ReleaseReason.PRECONDITION_FAILED, error, as_json=as_json
        )
    return 0


def _release_request(parsed: argparse.Namespace) -> claim_release.ReleaseRequest:
    requested = (
        claim_release.Abandoned(parsed.abandoned)
        if parsed.merged is None
        else claim_release.Merged(parsed.merged)
    )
    return claim_release.ReleaseRequest(
        agent=parsed.agent,
        issue=parsed.issue,
        explicit_branch=parsed.branch,
        requested=requested,
        record=parsed.record,
        keep_worktree=parsed.keep_worktree,
        as_json=parsed.json,
    )


def _release_branch_for(parsed: argparse.Namespace) -> str | None:
    if parsed.branch is not None:
        # An explicit --branch selects the lane identity by name, exactly
        # like claim's own --branch, but never requires the checkout to be
        # on it: a lane's worktree may be gone, or the release
        # may run from the coordinator's primary checkout.
        return parsed.branch
    release_branch = checkout.current_branch()
    if release_branch:
        return release_branch
    if parsed.issue is None:
        raise protocol.ClaimUnavailableError(
            "lane release requires a non-empty current branch; "
            "check out the docs/ or fix/ lane branch, or pass "
            "an issue number"
        )
    raise protocol.ClaimUnavailableError(
        "release requires a non-empty current branch; pass --branch"
    )
