"""The `land` command (`specs/land.spec.md`)."""
# ruff: noqa: T201 - the land command writes its result lines to stdout

import argparse
import time
import tomllib
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple, cast

from . import (
    board_read,
    body,
    checkout,
    cmd_land_door,
    cmd_land_merge,
    cmd_land_queue,
    cmd_release,
    forge,
    github,
    lane_record,
    policy,
    protocol,
    release_record,
    report,
    store,
    workboard,
)
from .session import RunContext

_LAND_GITHUB_ONLY_REFUSAL = (
    "aco land is a github command; storage = state-ref has no pull requests to land"
)
_LAND_HEAD_REQUIRED_REFUSAL = (
    "aco land needs --head <sha>, the head the reviewers saw: it merges only that state"
)
_LAND_SELF_PACKAGE_NAME = "overnightworks-aco"
_LAND_REINSTALL_LINE = f"reinstall: uv tool install --force --from . {_LAND_SELF_PACKAGE_NAME}"


# GitHub answers `mergeable_state = unknown` while it recomputes a pull
# request's state after a push or a base change, and settles within about
# half a minute. Bounded by a count of reads, so only the pause needs a seam.
UNKNOWN_STATE_PAUSE_SECONDS = 3.0
UNKNOWN_STATE_MAXIMUM_PAUSES = 10
# Looked up at each call, so a test replaces it and never really waits.
pause_between_reads = time.sleep


def settled_readiness(
    read: Callable[[], forge.LandingReadiness], pause: Callable[[float], None]
) -> forge.LandingReadiness:
    """The readiness `read` reports once GitHub's transient `unknown`
    mergeable state has passed: re-read after `pause` for at most
    `UNKNOWN_STATE_MAXIMUM_PAUSES` pauses, so a state that stays unknown is
    judged as it stands. Any other state, and a pull request that is not
    open, is judged at once."""
    readiness = read()
    for _ in range(UNKNOWN_STATE_MAXIMUM_PAUSES):
        if not readiness.open or readiness.mergeable_state != forge.MERGEABLE_STATE_UNKNOWN:
            break
        pause(UNKNOWN_STATE_PAUSE_SECONDS)
        readiness = read()
    return readiness


class MergePath(StrEnum):
    """How `aco land` merges a pull request that passed its preflight (LANDCMD-79)."""

    DIRECT = "direct"
    QUEUE = "queue"
    DOOR = "door"


def _land_not_open_refusal(number: int) -> str:
    return f"pull request #{number} is not open; it cannot be landed"


def _land_draft_refusal(number: int) -> str:
    return f"pull request #{number} is a draft; mark it ready with gh pr ready {number}"


def _land_not_mergeable_refusal(number: int, state: str) -> str:
    return f"pull request #{number} is not mergeable ({state})"


def _land_pending_check_names(checks: tuple[forge.CheckRun, ...]) -> tuple[str, ...]:
    return tuple(
        workboard.truncated_display_name(check.name) for check in checks if check.conclusion is None
    )


def _land_failed_check(
    checks: tuple[forge.CheckRun, ...],
    tolerated: frozenset[str] = forge.CHECK_CONCLUSIONS_PASSING,
) -> forge.CheckRun | None:
    return next(
        (
            check
            for check in checks
            if check.conclusion is not None and check.conclusion not in tolerated
        ),
        None,
    )


def _land_failed_trunk_check(checks: tuple[forge.CheckRun, ...]) -> forge.CheckRun | None:
    """The first failed check of the trunk: a skipped or neutral one is not a failure."""
    return _land_failed_check(checks, forge.CHECK_CONCLUSIONS_NOT_FAILED)


def _land_checks_refusal(number: int, checks: tuple[forge.CheckRun, ...]) -> str | None:
    """Why `aco land`'s preflight refuses on `checks` alone, or `None` when
    every one of them proves green: no checks at all, a check
    still running, then a check that finished without success -- in that
    order, since a still-running check is not yet a failure."""
    if not checks:
        return f"pull request #{number} exposes no CI checks; cannot verify green CI"
    pending = _land_pending_check_names(checks)
    if pending:
        # Capped the same way `next`'s own `parallel:` line is
        # (`protocol.named_with_overflow_count`): a pull request with many
        # still-running checks must never print a refusal past 200
        # characters -- each name already
        # truncated by `_land_pending_check_names` before this grammar sees
        # it, `report.bounded_refusal` a final backstop on the whole line.
        return report.bounded_refusal(
            f"pull request #{number} has checks still running: "
            f"{protocol.named_with_overflow_count(pending)}; wait for every check to succeed"
        )
    failed = _land_failed_check(checks)
    if failed is not None:
        conclusion = failed.conclusion
        assert conclusion is not None  # noqa: S101 - `_land_failed_check` only returns a completed check.
        return report.bounded_refusal(
            f"pull request #{number} has non-successful checks: "
            f"{workboard.truncated_display_name(failed.name)} ({conclusion}); "
            "land only after every check succeeds"
        )
    return None


def _land_merge_path(
    number: int,
    branch: str,
    readiness: forge.LandingReadiness,
    *,
    gate_adopted: bool,
    queued: bool,
) -> MergePath:
    """LANDCMD-79: the way this pull request merges. The quality door takes one whose only
    unsuccessful checks are the gate's own, where the default branch adopts the gate; a branch
    that requires the merge queue refuses it (LANDCMD-81)."""
    door = gate_adopted and cmd_land_door.only_the_gate_is_red(readiness.checks)
    if door and queued:
        raise cmd_land_door.queue_refusal(number, branch)
    if queued:
        return MergePath.QUEUE
    return MergePath.DOOR if door else MergePath.DIRECT


def _refuse_land_readiness(
    client: github.GitHubForge,
    readiness: forge.LandingReadiness,
    resolve_default_branch: Callable[[], str],
    *,
    queued: bool,
) -> MergePath:
    """LANDCMD-02, LANDCMD-74, LANDCMD-43, LANDCMD-03..06: what the pull request's own readiness
    refuses, else the path it merges by. The default branch -- never the pull request head --
    declares the quality gate, and where it does the verdict must be among the checks."""
    number = readiness.number
    if not readiness.open:
        raise protocol.ClaimUnavailableError(_land_not_open_refusal(number))
    if readiness.draft:
        raise protocol.ClaimUnavailableError(_land_draft_refusal(number))
    branch = resolve_default_branch()
    adopted = cmd_land_door.gate_adopted_on(client, branch)
    if adopted and cmd_land_door.lacks_verdict(readiness.checks):
        raise cmd_land_door.missing_verdict_refusal(number, branch)
    path = _land_merge_path(number, branch, readiness, gate_adopted=adopted, queued=queued)
    through_door = path is MergePath.DOOR
    mergeable = cmd_land_door.MERGEABLE_STATES if through_door else {forge.MERGEABLE_STATE_CLEAN}
    if readiness.mergeable_state not in mergeable:
        raise protocol.ClaimUnavailableError(
            _land_not_mergeable_refusal(number, readiness.mergeable_state)
        )
    checks_refusal = None if through_door else _land_checks_refusal(number, readiness.checks)
    if checks_refusal is not None:
        raise protocol.ClaimUnavailableError(checks_refusal)
    return path


def _refuse_unreviewed_head(readiness: forge.LandingReadiness, reviewed_head: str) -> None:
    """`land --head`: the head this preflight read -- the one
    the merge pins -- must be the commit the reviewers saw, so a push after
    their review never lands unseen."""
    if forge.pin_names_head(readiness.head_sha, reviewed_head):
        return
    raise protocol.ClaimUnavailableError(
        f"pull request #{readiness.number} head is {readiness.head_sha}, "
        f"not the reviewed {reviewed_head}; review the new head before landing"
    )


def _land_governing_settings(config: workboard.BoardConfig) -> dict[str, object]:
    """The settings that decide where `aco land`'s own release half writes: a pull request may
    change any other setting and still
    land, but never one of these under its own landing."""
    return {"storage": config.storage, "canonical_remote": config.canonical_remote}


def _land_head_config_refusal(
    number: int, head_text: str | None, landed: workboard.BoardConfig
) -> str | None:
    """Why the pull request head's board configuration `head_text` refuses
    `aco land` against the default branch's own `landed` one (LANDCMD-22..24),
    or `None` when it keeps every governing setting. The head's copy is
    only checked, never obeyed: `landed` alone governs this run."""
    path = workboard.CONFIG_PATH
    cannot_release = "aco land cannot release its claim across that change"
    if head_text is None:
        return f"pull request #{number} removes {path}; {cannot_release}"
    try:
        head = workboard.parse_config(head_text, path)
    except protocol.ClaimError as error:
        return report.bounded_refusal(f"pull request #{number} carries an invalid {path}: {error}")
    landed_settings = _land_governing_settings(landed)
    changed = next(
        (
            setting
            for setting, value in _land_governing_settings(head).items()
            if value != landed_settings[setting]
        ),
        None,
    )
    if changed is None:
        return None
    return f"pull request #{number} changes {changed} in {path}; {cannot_release}"


def _refuse_land_head_config(
    client: github.GitHubForge, readiness: forge.LandingReadiness, landed: workboard.BoardConfig
) -> None:
    head_text = client.file_at_commit(workboard.CONFIG_PATH, readiness.head_sha)
    refusal = _land_head_config_refusal(readiness.number, head_text, landed)
    if refusal is not None:
        raise protocol.ClaimUnavailableError(refusal)


def _land_preflight(
    client: github.GitHubForge,
    claims_provider: Callable[[], protocol.ClaimState],
    context: policy.LandingCheckContext,
    parsed: argparse.Namespace,
    *,
    queued: bool,
) -> tuple[forge.Landing, workboard.Classification, forge.LandingReadiness, MergePath]:
    """Every read-only precondition `aco land` proves before its first write: a green, open,
    mergeable pull request classifying exactly
    one open item, or declaring itself issue-less -- reusing `check <pr>`'s
    own classification/claim/parent/closing rules (`policy.structural_classification`/
    `policy.classification_defect`) rather than a second copy of them. Dependency
    listings must match the readiness head that `--head` verified and the merge pins.

    In order: the reviewed head `--head` names, readiness (neither a local
    git read), the pull request's own
    shape, its head's board configuration against this checkout's own
    (LANDCMD-22..24), then the named item's live open state --
    LANDCMD-08 before claim validation --
    then `claims_provider`, the local read of `refs/aco/state` (`run` read it before, for the
    stored runs), and finally this session's own authorization against the
    exact claim just proven to exist (`cmd_release.authorize_releaser`, `release`'s
    own claimant/coordinator-override check): a
    claim held by another agent or role refuses here, before the merge,
    rather than only once the delegated `release --merged` step runs after
    it, and a claim that stores no run, without `--record`, refuses as LANREC-100
    right after (`release_record.require_lane_record`). `run`'s own entry already validated
    `--coordinator-override`'s role -- before this preflight, and before
    the fresh/rerun split that skips it entirely on a rerun -- so this
    function itself never repeats that check.
    """
    number = parsed.pull_request
    readiness = settled_readiness(lambda: client.landing_readiness(number), pause_between_reads)
    _refuse_unreviewed_head(readiness, parsed.head)
    path = _refuse_land_readiness(
        client, readiness, lambda: context.run.default_branch, queued=queued
    )
    detail = client.landing(number)
    structural = policy.structural_classification(context, detail)
    if isinstance(structural, workboard.ClassificationDefect):
        raise protocol.ClaimUnavailableError(f"pull request #{number} {structural.message}")
    _refuse_land_head_config(client, readiness, context.run.config)
    if isinstance(structural, workboard.WorkItemClassification):
        reference = board_read.fetch_issue_reference(client, structural.item.number)
        if reference.state is not forge.ItemState.OPEN:
            raise protocol.ClaimUnavailableError(
                f"work item #{structural.item.number} is not open; it cannot be landed"
            )
    observed = claims_provider()
    defect = policy.classification_defect(
        context,
        tuple(observed.claims.values()),
        detail,
        structural,
        expected_head=readiness.head_sha,
    )
    if defect is not None:
        raise protocol.ClaimUnavailableError(
            report.bounded_refusal(f"pull request #{number} {defect.message}")
        )
    _land_authorized_claim(context, parsed, observed, detail, structural)
    return detail, structural, readiness, path


def _land_authorized_claim(
    context: policy.LandingCheckContext,
    parsed: argparse.Namespace,
    observed: protocol.ClaimState,
    detail: forge.Landing,
    structural: workboard.Classification,
) -> None:
    """The claim the landing releases: selected for the classified item or lane, authorized for
    this session (LANDCMD-10), then judged to have a lane record (LANDCMD-78)."""
    identity: protocol.ClaimIdentity = (
        protocol.IssueIdentity(structural.item.number)
        if isinstance(structural, workboard.WorkItemClassification)
        else protocol.LaneIdentity()
    )
    selected = cmd_release.select_release_claim(
        argparse.Namespace(branch=None, claim_id=None),
        observed,
        identity,
        detail.source_branch,
        context.storage,
    )
    cmd_release.authorize_releaser(parsed, selected, workboard.item_labeller(context.storage))
    release_record.require_lane_record(
        context.run.toplevel, observed, selected, parsed.record, parsed.head
    )


def _land_merge_body(
    title: str, body: str, classification: workboard.Classification, *, directory: Path
) -> str:
    """The merge commit message `aco land` composes itself: the pull request's own body with its
    classification
    line removed, then that classification, in the trunk's own trailer
    grammar, as the message's own last line -- so the trailer a later trunk
    walk reads through git's own trailer parsing is never wherever the pull
    request body happened to put it. Git reads trailers from the last
    paragraph only, so a body already ending in a trailer block (a
    `Co-Authored-By:` line) takes the classification into that block
    rather than behind a blank line that would orphan it -- but only where
    git then reads that block's trailers and the classification both, a
    question asked of the composed message itself: git reading the body
    alone skips a trailing comment line and still finds the trailer block
    above it, but once joined that comment line no longer ends the message,
    and git reads it with the classification as the last paragraph instead."""
    without_classification = workboard.body_without_classification(body)
    trailer = workboard.land_trunk_trailer(classification)
    if not without_classification:
        return f"{trailer}\n"
    joined = f"{without_classification}\n{trailer}"
    body_trailers = checkout.message_trailers(
        f"{title}\n\n{without_classification}\n", directory=directory
    )
    # Read as git reads it: a configured `trailer.<token>.key` renames it.
    classification_trailers = checkout.message_trailers(
        f"{title}\n\n{trailer}\n", directory=directory
    )
    joined_keeps_every_trailer = bool(body_trailers) and checkout.message_trailers(
        f"{title}\n\n{joined}\n", directory=directory
    ) == (*body_trailers, *classification_trailers)
    if joined_keeps_every_trailer:
        return f"{joined}\n"
    return f"{without_classification}\n\n{trailer}\n"


def _land_merge_title(method: workboard.MergeMethod, detail: forge.Landing) -> str:
    """A merge commit's own title, or a squash commit's: the pull request
    title plus `(#<n>)`, the convention a squash-only history reads."""
    if method is workboard.MergeMethod.SQUASH:
        return f"{detail.title} (#{detail.number})"
    return f"Merge pull request #{detail.number}"


def _land_merge(
    client: github.GitHubForge,
    detail: forge.Landing,
    readiness: forge.LandingReadiness,
    method: workboard.MergeMethod,
    body: str,
) -> str:
    try:
        return client.merge_landing(
            detail.number,
            head_sha=readiness.head_sha,
            method=method,
            title=_land_merge_title(method, detail),
            body=body,
        )
    except forge.ForgeMergeConflictError as error:
        raise cmd_land_queue.head_moved_refusal(detail.number) from error
    except forge.ForgeMergeRefusedError as error:
        raise protocol.ClaimUnavailableError(
            f"GitHub refused the merge of pull request #{detail.number}: "
            f"{protocol.terminal_text(str(error))}"
        ) from error
    except forge.ForgeMergeInProgressError as error:
        raise cmd_land_merge.pending_refusal(detail.number, str(error)) from error
    except forge.ForgeMergeUnansweredError as error:
        return cmd_land_merge.merge_commit_after_server_error(
            client, detail.number, readiness.head_sha, error
        )


_LAND_READ_FAILURE_ERRORS = frozenset({forge.ForgeError, forge.ForgeMalformedResponseError})
_LAND_READ_FAILURE_REFUSAL = (
    "pull request #{number} was not merged: reading {what} failed ({foreign}); "
    "re-run aco land {number} --head <sha>"
)


def _land_read_head_checked(
    client: github.GitHubForge, number: int, repository: str
) -> forge.Landing:
    """The pull request, read once and refused before anything else runs when
    its head is a branch `land` must not act on (LANDCMD-50): an unsafe name on
    either path, a merged pull request of another repository on a rerun -- the
    first run's own preflight refuses that one before the merge, and
    `_land_merge_unmerged` one the merge queue holds."""
    detail = _land_read(number, "the pull request", lambda: client.landing(number))
    defect = policy.unsafe_head_branch_defect(detail)
    if defect is None and detail.merged:
        defect = policy.cross_repository_defect(repository, detail)
    if defect is not None:
        raise _land_head_refusal(number, defect)
    return detail


def _land_head_refusal(
    number: int, defect: workboard.ClassificationDefect
) -> protocol.ClaimUnavailableError:
    return protocol.ClaimUnavailableError(
        report.bounded_refusal(f"pull request #{number} {defect.message}")
    )


def _land_read[LandStepResult](
    number: int, what: str, read: Callable[[], LandStepResult]
) -> LandStepResult:
    """A read `aco land` runs before its merge: a forge failure
    of exactly the unclassified, transient or malformed kind refuses naming
    what was read and that nothing was merged, so a re-run helps. Any other
    forge error keeps its own text. The read is never repeated here."""
    try:
        return read()
    except forge.ForgeError as error:
        if type(error) not in _LAND_READ_FAILURE_ERRORS and not isinstance(
            error, forge.ForgeTransientError
        ):
            raise
        raise protocol.ClaimUnavailableError(
            report.refusal_around_foreign_text(
                _LAND_READ_FAILURE_REFUSAL, str(error), number=number, what=what
            )
        ) from error


def _land_step[LandStepResult](
    number: int, sha: str, step: str, action: Callable[[], LandStepResult]
) -> LandStepResult:
    """Every step `aco land` runs once its merge already landed: a failure here never means "not
    merged" -- the merge already
    happened -- so it reports the one ruled recovery line instead of the
    generic refusal an earlier precondition would print. A rerun starts
    `run` over from the top, finds the pull request already merged,
    and resumes here without a second merge. The failure is Git's or the
    forge's own text, so its display controls print escaped and the
    recovery stays one line."""
    try:
        return action()
    except protocol.ClaimError as error:
        raise protocol.ClaimUnavailableError(
            f"MERGED pull request #{number} as {sha}; follow-up incomplete: {step} "
            f"({protocol.terminal_text(str(error))}); re-run aco land {number} --head <sha>"
        ) from error


def _land_release_routing(
    classification: workboard.Classification | None, merge_sha: str, context: RunContext
) -> int | None:
    """The issue `aco land`'s own delegated `release --merged` call routes
    to: a fresh merge reuses the classification this
    same run's own preflight already verified, never a re-read of the pull
    request's own mutable body. `classification` is `None` only for a rerun
    against a pull request `run` found already merged -- preflight
    never ran this time -- so this reads the merge commit's own trailer
    instead, exactly as `cmd_release._verify_merged_release` does: the same authority a lane
    release itself checks, never the pull
    request's `body`, which stays mutable long after the merge. Runs inside
    the `release` step's own `_land_step`, so a
    defect here -- an edited body's classification long gone from the merge
    commit's own history -- prints the ruled `MERGED ... follow-up
    incomplete: release; re-run aco land <n> --head <sha>` line, never a bare refusal."""
    if classification is not None:
        if isinstance(classification, workboard.WorkItemClassification):
            return classification.item.number
        return None
    landings = checkout.trunk_landings(
        context.fetched_default_branch_ref(),
        board_read.TRUNK_LANDING_DEPTH,
        directory=context.toplevel,
    )
    landing = next((entry for entry in landings if entry.sha == merge_sha), None)
    trunk_classification = None if landing is None else landing.classification
    if isinstance(trunk_classification, workboard.TrunkWorkItemClassification):
        return trunk_classification.numbers[0]
    if isinstance(trunk_classification, workboard.NoItemClassification):
        return None
    raise protocol.ClaimUnavailableError(
        f"merge commit {merge_sha} carries no `Work-Item:` or `No-Item:` trailer"
    )


def _land_release(
    parsed: argparse.Namespace,
    context: RunContext,
    issue: int | None,
    branch: str,
) -> cmd_release.ReleaseEnding:
    """`aco land`'s own delegated call into the existing `release --merged` path: never a second
    copy of its close/release/report/cleanup -- `--branch` selects the lane by name without
    requiring this checkout to be on it: the release may run from the coordinator's primary
    checkout, exactly where `land` runs from. Calls `cmd_release.release_transition` directly,
    never `cmd_release.run`: `land` needs a raised `ClaimError` here so `_land_step` can convert
    it into its own ruled `MERGED ... follow-up incomplete: release` line, not `cmd_release.run`'s
    own caught-and-printed `--json` refusal, which `land` never uses and which would print the
    sentence twice. The release reads through a fresh `context`: the fast-forward just wrote
    the landed trunk into this very checkout, so the configuration and forge read before it no
    longer answer for it."""
    release_parsed = argparse.Namespace(
        issue=issue,
        agent=parsed.agent,
        role=parsed.role,
        branch=branch,
        merged=str(parsed.pull_request),
        abandoned=None,
        record=parsed.record,
        claim_id=None,
        coordinator_override=parsed.coordinator_override,
        keep_worktree=parsed.keep_worktree,
        # `land` has no `--json` mode of its own (specs/land.spec.md): the
        # delegated release path always reports in text, exactly as every
        # other line `land` itself prints does.
        json=False,
        repo=parsed.repo,
    )
    return cmd_release.release_transition(release_parsed, context.fresh(), branch)


def _land_is_own_repository(toplevel: Path) -> bool:
    """Whether `toplevel` is this very package's own repository: `land`'s own reinstall reminder
    applies only there -- landing in
    any other repository this tool coordinates leaves nothing to
    reinstall."""
    try:
        with (toplevel / "pyproject.toml").open("rb") as stream:
            data = tomllib.load(stream)
    except OSError, tomllib.TOMLDecodeError:
        return False
    project = data.get("project")
    return isinstance(project, dict) and project.get("name") == _LAND_SELF_PACKAGE_NAME


def _land_peek_claims(context: RunContext) -> protocol.ClaimState:
    # `store.peek_state`, never `RunContext.observation`'s
    # `fetch_state`: a pull
    # request this preflight goes on to refuse must anchor no ref
    # and stamp no lineage -- the same read-only requirement
    # `cmd_reset._reset_observation` already carries for `reset`.
    observed = store.peek_state(worktree=context.toplevel, remote=context.canonical_remote)
    protocol.require_state_ref(observed)
    return observed


def _land_trunk_state_line(
    client: github.GitHubForge, merge_sha: str, toplevel: Path
) -> str | None:
    """LANDCMD-54, LANDCMD-55: the line naming the first failed check of the
    default branch at `merge_sha`'s first parent (its tip just before the
    merge, whose checks have finished), or why that read failed; `None`
    when the trunk is not red."""
    first_parent = checkout.git_output(["rev-parse", f"{merge_sha}^1"], directory=toplevel)
    try:
        failed = _land_failed_trunk_check(client.commit_checks(first_parent, push_only=True))
    except protocol.ClaimError as error:
        return f"trunk: unreadable at {first_parent[:7]}: {protocol.terminal_text(str(error))}"
    if failed is None:
        return None
    name = protocol.terminal_text(failed.name)
    conclusion = protocol.terminal_text(str(failed.conclusion))
    return f"trunk: red at {first_parent[:7]}: {name} ({conclusion})"


def _land_print_released_notes(client: github.GitHubForge, merge_sha: str, toplevel: Path) -> None:
    """What follows a RELEASED ending: LANDCMD-57's line, then LANDCMD-54's, then LANDCMD-17's."""
    print(f"merged: {merge_sha}")
    trunk_line = _land_trunk_state_line(client, merge_sha, toplevel)
    if trunk_line is not None:
        print(trunk_line)
    if _land_is_own_repository(toplevel):
        print(_LAND_REINSTALL_LINE)


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco land <pr>`: preflight every ruled precondition read-only, merge with a pinned head
    sha and a commit message this tool composes itself (or, where the target branch requires the
    merge queue, queue the pull request pinned to that head and wait for the queue to merge it,
    or, where only the quality gate's own checks are red, merge it through `quality merge`),
    delete the merged branch, fast-forward this checkout's own default branch, then run the
    existing `release --merged` path unchanged. A pull request `landing` already finds merged --
    a resumed run -- skips preflight and the merge itself: `merge_landing` never runs twice.
    What judges the lane is checked here, before that fresh/rerun split, since a rerun skips
    `_land_preflight` and a check placed only there left it free to delete the branch and close
    the item: `--coordinator-override`'s role and `--record`'s verdict and risk class at entry,
    then the stored runs of the claims on the pull request's head branch, once that branch is
    read; the lane record every other landing needs is judged in `_land_preflight`, which a rerun
    skips. A refusal after a signal reached the door exits 130 instead of 2."""
    try:
        return _land(parsed, context)
    except cmd_land_door.InterruptedLandingError as refusal:
        report.render_error(refusal)
        return cmd_land_door.INTERRUPTED_EXIT_STATUS


class _Merged(NamedTuple):
    """The pull request a run merged or found merged, the classification its preflight verified
    (`None` where none ran), its merge commit and, where the quality door merged it, that merge."""

    detail: forge.Landing
    classification: workboard.Classification | None
    merge_commit: str
    door: cmd_land_door.DoorMerge | None = None


def _land(parsed: argparse.Namespace, context: RunContext) -> int:
    if parsed.head is None:
        raise protocol.ClaimUnavailableError(_LAND_HEAD_REQUIRED_REFUSAL)
    if context.config.storage is not body.Storage.GITHUB:
        raise protocol.ClaimUnavailableError(_LAND_GITHUB_ONLY_REFUSAL)
    if parsed.coordinator_override:
        protocol.require_coordinator_override(parsed.role)
    lane_record.require_landable_record(parsed.record, parsed.head)
    client = cast(github.GitHubForge, context.forge)
    detail = _land_read_head_checked(client, parsed.pull_request, client.repository.path)
    observed = _land_peek_claims(context)
    release_record.require_landable_runs(
        context.toplevel, observed, detail.source_branch, parsed.record, parsed.head
    )
    if detail.merged:
        assert detail.merge_commit is not None  # noqa: S101 - `merged` is true; github.py guarantees this.
        checkout.refuse_unlandable_checkout(context.default_branch, directory=context.toplevel)
        # A rerun's own preflight never ran, so it verified no classification:
        # `_land_release_routing` reads the merge commit's own trailer instead.
        merged = _Merged(detail, None, detail.merge_commit)
    else:
        merged = _land_merge_unmerged(parsed, context, client, detail)
    _land_after_merge(parsed, context, merged.detail, merged.classification, merged.merge_commit)
    return cmd_land_door.ending_status(merged.door)


def _land_queue_standing(
    client: github.GitHubForge, detail: forge.Landing
) -> tuple[forge.BranchMergeRules, forge.MergeQueueState | None]:
    """The rules on the target branch, read once for the whole run, and where the pull
    request stands in the branch's merge queue, `None` where a direct merge is the way: no
    `merge_queue` rule applies (LANDCMD-59). The target is read from the pull request, so a
    closed one reads nothing of the default branch."""
    number = detail.number
    rules = _land_read(number, "its merge rules", lambda: client.merge_rules(detail.target_branch))
    if not rules.requires_merge_queue:
        return rules, None
    standing = _land_read(number, "its merge queue state", lambda: client.merge_queue_state(number))
    return rules, standing


def _land_merge_unmerged(
    parsed: argparse.Namespace,
    context: RunContext,
    client: github.GitHubForge,
    detail: forge.Landing,
) -> _Merged:
    """The pull request `run` found open, merged: through the merge queue where a rule
    requires one, through the quality door where only the gate's own checks are red, directly
    otherwise. The queue state is read before the preflight, so a
    pull request already queued or merged by it waits or releases without one (LANDCMD-69);
    the classification is `None` there, which `_land_release_routing` reads from the
    merge commit's own trailer."""
    number = detail.number
    rules, standing = _land_queue_standing(client, detail)
    pause = cmd_land_queue.pause_between_queue_reads
    if isinstance(standing, forge.MergedPullRequest | forge.QueuedPullRequest):
        defect = policy.cross_repository_defect(client.repository.path, detail)
        if defect is not None:
            raise _land_head_refusal(number, defect)
        checkout.refuse_unlandable_checkout(context.default_branch, directory=context.toplevel)
        if isinstance(standing, forge.QueuedPullRequest):
            cmd_land_queue.refuse_other_pinned_head(number, detail.head_sha, parsed.head)
        return _Merged(detail, None, cmd_land_queue.await_merge(client, number, standing, pause))
    check_context = policy.LandingCheckContext(
        context, client.repository.path, context.config.storage
    )
    detail, classification, readiness, path = _land_read(
        number,
        "its landing preconditions",
        lambda: _land_preflight(
            client,
            lambda: _land_peek_claims(context),
            check_context,
            parsed,
            queued=standing is not None,
        ),
    )
    checkout.refuse_unlandable_checkout(context.default_branch, directory=context.toplevel)
    if path is MergePath.DOOR:
        door = cmd_land_door.merge(client, detail, readiness.head_sha)
        return _Merged(detail, classification, door.merge_commit, door)
    if path is MergePath.DIRECT:
        allowed = _land_read(
            number,
            "its merge rules",
            lambda: cmd_land_merge.allowed_merge_methods(client, number, rules),
        )
        method = cmd_land_merge.merge_method(
            context.config.merge_method, allowed, context.default_branch
        )
        body = _land_merge_body(
            _land_merge_title(method, detail),
            detail.body,
            classification,
            directory=context.toplevel,
        )
        return _Merged(detail, classification, _land_merge(client, detail, readiness, method, body))
    message = _land_merge_body(
        _land_merge_title(workboard.MergeMethod.SQUASH, detail),
        detail.body,
        classification,
        directory=context.toplevel,
    )
    cmd_land_queue.enqueue(client, detail, readiness.head_sha, message)
    queued = forge.QueuedPullRequest()
    return _Merged(
        detail, classification, cmd_land_queue.await_merge(client, number, queued, pause)
    )


def _land_after_merge(
    parsed: argparse.Namespace,
    context: RunContext,
    detail: forge.Landing,
    classification: workboard.Classification | None,
    merge_sha: str,
) -> None:
    """What follows the merge on every path: the branch's deletion, the fast-forward and
    the delegated release with its notes."""
    client = cast(github.GitHubForge, context.forge)
    number, toplevel = detail.number, context.toplevel
    _land_step(
        number, merge_sha, "delete-branch", lambda: client.delete_branch(detail.source_branch)
    )
    _land_step(
        number,
        merge_sha,
        "fast-forward",
        lambda: checkout.fast_forward_default_branch(
            context.fetched_default_branch_ref(), directory=toplevel
        ),
    )
    ending = _land_step(
        number,
        merge_sha,
        "release",
        lambda: _land_release(
            parsed,
            context,
            _land_release_routing(classification, merge_sha, context),
            detail.source_branch,
        ),
    )
    # The run whose release succeeded already printed it (LANDCMD-38).
    if ending is cmd_release.ReleaseEnding.RELEASED:
        _land_print_released_notes(client, merge_sha, toplevel)
