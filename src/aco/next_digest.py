"""What `aco next --digest` reads and prints before plain `next`: each live claim with its
worktree, pull request and stored runs, the worktrees no claim names and a red trunk
(`specs/next.spec.md`, NEXT-89..NEXT-107)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from . import (
    body,
    checkout,
    claim_json,
    cmd_land_checks,
    github,
    lane_record,
    lane_runs,
    protocol,
    session,
    store,
    workboard,
)
from .worktree_list import WorktreeEntry

_Trunk = cmd_land_checks.TrunkRed | cmd_land_checks.TrunkUnreadable | None


@dataclass(frozen=True)
class RunsUnavailable:
    """Stored runs that cannot be used, and LANREC-62's sentence for them."""

    sentence: str


@dataclass(frozen=True)
class ClaimDigest:
    """One live claim with the worktree on its branch, its open pull request (`None`: none, or
    the board source lists none) and its stored runs."""

    claim: protocol.ActiveClaim
    this_session: bool
    worktree: WorktreeEntry | None
    pull_request: int | None
    stored: lane_runs.RunsFile | RunsUnavailable


@dataclass(frozen=True)
class Digest:
    claims: tuple[ClaimDigest, ...]
    unclaimed: tuple[WorktreeEntry, ...]
    trunk: _Trunk
    pull_requests_listed: bool

    def is_empty(self) -> bool:
        return not (self.claims or self.unclaimed or self.trunk)


def _this_session_agent() -> str | None:
    """CLAIM-75's agent; an environment that names none usable names none."""
    try:
        return checkout.session_agent()
    except protocol.ClaimError:
        return None


def _claim_label(claim: protocol.ActiveClaim, context: session.RunContext) -> str:
    if isinstance(claim.identity, protocol.IssueIdentity):
        return workboard.item_label(claim.identity.issue, context.config.storage)
    return f"lane {claim.branch}"


def _stored_runs(
    claim: protocol.ActiveClaim, context: session.RunContext
) -> lane_runs.RunsFile | RunsUnavailable:
    stored = context.observation.runs.get(claim.claim_id)
    if stored is None:
        return lane_runs.RunsFile()
    try:
        return lane_runs.read_stored_runs(context.toplevel, stored, _claim_label(claim, context))
    except protocol.ClaimUnavailableError as error:
        return RunsUnavailable(str(error))


def _read_trunk(context: session.RunContext) -> _Trunk:
    tip = checkout.resolved_commit(context.trunk_ref, directory=context.toplevel)
    if tip is None:
        return None
    client = cast(github.GitHubForge, context.forge)
    return cmd_land_checks.read_trunk(tip, lambda sha: client.commit_checks(sha, push_only=True))


def read_digest(
    context: session.RunContext,
    pull_requests: Sequence[workboard.PullRequest],
) -> Digest:
    """The digest of the claims `context.observation` holds and the open `pull_requests` the board
    already read; a
    `git worktree list` that fails raises `ClaimError`."""
    live_claims = tuple(context.observation.claims.values())
    entries = store.worktree_entries(context.toplevel)
    session_agent = _this_session_agent()
    listed = context.forge.lists_pull_requests
    claims = tuple(
        ClaimDigest(
            claim,
            this_session=claim.agent == session_agent,
            worktree=next((entry for entry in entries if entry.branch == claim.branch), None),
            pull_request=next(
                (row.number for row in pull_requests if row.head_ref_name == claim.branch), None
            ),
            stored=_stored_runs(claim, context),
        )
        for claim in sorted(live_claims, key=lambda claim: claim.claim_id)
    )
    claimed_branches = {claim.branch for claim in live_claims}
    unclaimed = tuple(entry for entry in entries[1:] if entry.branch not in claimed_branches)
    return Digest(claims, unclaimed, _read_trunk(context) if listed else None, listed)


def _newest_phrase(newest: lane_runs.RunEntry) -> str:
    if newest.added is None:
        return "newest has no record"
    stages = " ".join(newest.added.ran)
    return f"newest ended at {newest.added.end_tip[:7]} after {stages}"


def _last_verdicts(figures: lane_record.LaneFigures) -> str:
    """Each stage's last verdict, review before gate."""
    last = {judged.stage: judged for judged in figures.verdicts}
    return ", ".join(
        f"{stage} {last[stage].verdict} at {last[stage].sha[:7]}"
        for stage in lane_record.VerdictStage
        if stage in last
    )


def _runs_lines(stored: lane_runs.RunsFile | RunsUnavailable) -> list[str]:
    if isinstance(stored, RunsUnavailable):
        return [f"  runs: unavailable ({protocol.terminal_text(stored.sentence)})"]
    newest = stored.newest()
    if newest is None:
        return ["  runs: none stored"]
    figures = lane_runs.lane_figures(stored)
    state = "complete" if lane_runs.is_complete(stored) else "incomplete"
    risk = "" if figures.risk is None else f", risk {figures.risk}"
    lines = [f"  runs: {len(stored.runs)} stored, {state}, {_newest_phrase(newest)}{risk}"]
    verdicts = _last_verdicts(figures)
    return [*lines, f"  verdicts: {verdicts}"] if verdicts else lines


def _claim_lines(digest: Digest, entry: ClaimDigest, storage: body.Storage) -> list[str]:
    claim = entry.claim
    subject = workboard.claim_subject(claim, storage)
    session_part = ", this session" if entry.this_session else ""
    branch_part = (
        f", branch {protocol.terminal_text(claim.branch)}"
        if isinstance(claim.identity, protocol.IssueIdentity)
        else ""
    )
    lines = [f"claim {subject}: {claim_json.claim_holder(claim)}{session_part}{branch_part}"]
    if entry.worktree is None:
        lines.append("  worktree: none")
    else:
        head = cast(str, entry.worktree.head)
        lines.append(f"  worktree {protocol.terminal_text(str(entry.worktree.path))} at {head[:7]}")
    if digest.pull_requests_listed:
        lines.append(
            "  pull request: none"
            if entry.pull_request is None
            else f"  pull request #{entry.pull_request}"
        )
    return [*lines, *_runs_lines(entry.stored)]


def digest_lines(digest: Digest, storage: body.Storage) -> list[str]:
    """The lines printed before plain `next`'s, ending in a blank line; none for an empty digest."""
    if digest.is_empty():
        return []
    lines = [line for entry in digest.claims for line in _claim_lines(digest, entry, storage)]
    for entry in digest.unclaimed:
        where = "detached" if entry.branch is None else f"on {protocol.terminal_text(entry.branch)}"
        lines.append(f"unclaimed worktree {protocol.terminal_text(str(entry.path))} {where}")
    if digest.trunk is not None:
        lines.append(cmd_land_checks.trunk_line(digest.trunk))
    return [*lines, ""]


def _stored_json(stored: lane_runs.RunsFile) -> dict[str, object]:
    shown = stored.holds_runs()
    return {
        "runs": [lane_runs.run_object(entry) for entry in stored.runs],
        "complete": lane_runs.is_complete(stored) if shown else None,
        "lane": lane_runs.lane_object(lane_runs.lane_figures(stored)) if shown else None,
    }


def _claim_json(entry: ClaimDigest) -> dict[str, object]:
    stored = entry.stored
    return {
        **claim_json.claim_identity_fields(entry.claim),
        "this_session": entry.this_session,
        "worktree": None if entry.worktree is None else str(entry.worktree.path),
        "head": None if entry.worktree is None else entry.worktree.head,
        "pull_request": entry.pull_request,
        "stored": None if isinstance(stored, RunsUnavailable) else _stored_json(stored),
        "stored_unavailable": stored.sentence if isinstance(stored, RunsUnavailable) else None,
    }


def _trunk_json(trunk: _Trunk) -> dict[str, object] | None:
    if trunk is None:
        return None
    if isinstance(trunk, cmd_land_checks.TrunkUnreadable):
        return {
            "sha": trunk.sha,
            "state": "unreadable",
            "check": None,
            "conclusion": None,
            "error": trunk.error,
        }
    return {
        "sha": trunk.sha,
        "state": "red",
        "check": trunk.check.name,
        "conclusion": str(trunk.check.conclusion),
        "error": None,
    }


def digest_json(digest: Digest) -> dict[str, object]:
    """The keys `--digest --json` adds to plain `next --json`'s."""
    return {
        "claims": [_claim_json(entry) for entry in digest.claims],
        "unclaimed_worktrees": [
            {"path": str(entry.path), "head": entry.head, "branch": entry.branch}
            for entry in digest.unclaimed
        ],
        "trunk": _trunk_json(digest.trunk),
    }
