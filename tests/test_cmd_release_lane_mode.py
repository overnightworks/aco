"""`aco release` in lane mode, whatever the branch's prefix, on real temporary
git worktrees and the real state ref. The forge is the only fake."""

import json
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from claim_worktrees import (
    OUTSIDE_LANE_BRANCH,
    StandIn,
    Standing,
    assert_json_refusal_object,
    issueless_lane_refusal,
    lane_held_by_ada,
    make_stand_in,
    standing_claims,
)
from cli_fixtures import count_context_reads, forbid_forge_resolution, real_git, run_cli
from github_fixtures import MERGE_COMMIT_SHA
from merged_release import arrange_merged_pull_request, state_ref_claims
from store_fixtures import state_ref_tip

from aco import protocol

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py",)
HELD_SCOPE = ("src/widget.py",)
DOCS_BRANCH = "docs/x"
ISSUE_CLAIM_OF_BOB = Standing(HELD_SCOPE, issue=42, branch=OUTSIDE_LANE_BRANCH, agent="Bob")


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def lane_release_arguments(*flags: str) -> list[str]:
    """`aco release` without an item, as Ada abandons the lane with `flags`."""
    return ["--repo", REPOSITORY, "release", *flags, "--abandoned", "stopped"]


@pytest.mark.parametrize(
    "standing",
    [
        pytest.param((), id="no-claim"),
        pytest.param((ISSUE_CLAIM_OF_BOB,), id="issue-claim-on-the-branch"),
    ],
)
def test_a_lane_release_on_a_branch_outside_docs_and_fix_without_a_lane_claim_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
    standing: tuple[Standing, ...],
) -> None:
    """Spec: REL-03, REL-57, CAS-53. Only a lane claim makes a branch outside
    `docs/` and `fix/` releasable; the refusal reads the state ref once."""
    stand_in(branch=OUTSIDE_LANE_BRANCH, standing=standing)
    tip_before = state_ref_tip(bare_remote)
    reads = count_context_reads(monkeypatch)

    result = run_cli(lane_release_arguments("--branch", OUTSIDE_LANE_BRANCH), capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        issueless_lane_refusal(OUTSIDE_LANE_BRANCH),
    )
    assert state_ref_tip(bare_remote) == tip_before
    assert sum(reads.observations.values()) == 1


@pytest.mark.parametrize(
    "branch_flags",
    [
        pytest.param(("--branch", OUTSIDE_LANE_BRANCH), id="named-branch"),
        pytest.param((), id="checkout-branch"),
    ],
)
def test_a_lane_release_releases_the_lane_claim_a_branch_outside_docs_and_fix_holds(
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    branch_flags: tuple[str, ...],
) -> None:
    """Spec: REL-57, REL-04. Whatever the prefix, the lane claim the branch
    holds is the one released; the branch is the named one, else the checkout's."""
    standpoint = stand_in(
        branch=OUTSIDE_LANE_BRANCH, standing=lane_held_by_ada(OUTSIDE_LANE_BRANCH, HELD_SCOPE)
    )

    result = run_cli([*lane_release_arguments(*branch_flags), "--json"], capsys)

    released = json.loads(result.stdout)
    assert (result.status, result.stderr) == (0, "")
    assert (released["ok"], released["reason"], released["lane"]) == (True, "abandoned", True)
    assert standing_claims(standpoint) == []


def test_a_lane_release_by_another_claimant_names_the_handover_route_of_the_branch(
    stand_in: StandIn,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-12, REL-41."""
    stand_in(
        branch=OUTSIDE_LANE_BRANCH,
        standing=(Standing(HELD_SCOPE, branch=OUTSIDE_LANE_BRANCH, agent="Bob"),),
    )
    tip_before = state_ref_tip(bare_remote)

    result = run_cli(lane_release_arguments(), capsys)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr.startswith(
        "ERROR: only the original claimant may release; take the claim over with "
        f"`aco handover --branch '{OUTSIDE_LANE_BRANCH}' --from Bob --reason <text>` "
    )
    assert state_ref_tip(bare_remote) == tip_before


def test_a_lane_release_on_a_docs_branch_reads_the_state_ref_once(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-03, CAS-53."""
    standpoint = stand_in(branch=DOCS_BRANCH, standing=lane_held_by_ada(DOCS_BRANCH, HELD_SCOPE))
    [held] = standing_claims(standpoint)
    reads = count_context_reads(monkeypatch)

    result = run_cli(lane_release_arguments("--branch", DOCS_BRANCH), capsys)

    assert (result.status, result.stdout, result.stderr) == (
        0,
        f"RELEASED lane {DOCS_BRANCH}: {held.claim_id}\n",
        "",
    )
    assert sum(reads.observations.values()) == 1


def test_a_lane_release_of_a_detached_head_refuses_in_json_when_the_board_cannot_be_read(
    stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: REL-24, REL-06 -- a refusal that names no item needs no configuration."""
    standpoint = stand_in(
        standing=lane_held_by_ada(DOCS_BRANCH, HELD_SCOPE), board_config="storage = [\n"
    )
    real_git(standpoint.directory, "checkout", "-q", "--detach")

    result = run_cli(["release", "--abandoned", "stopped", "--json"], capsys)

    assert result.status == 2
    assert_json_refusal_object(result.stderr, result.stdout, reason="precondition_failed")
    assert result.stderr == (
        "ERROR: lane release requires a non-empty current branch; "
        "check out the docs/ or fix/ lane branch, or pass an issue number\n"
    )


def test_a_merged_lane_release_is_no_rerun_under_state_ref_storage(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-03, REL-58. Under `storage = "state-ref"` a `--merged` release on a branch outside
    `docs/` and `fix/` that no claim holds is no rerun; the refusal comes before the forge is asked
    anything."""
    stand_in(branch=OUTSIDE_LANE_BRANCH, board_config='storage = "state-ref"\n')
    forbid_forge_resolution(monkeypatch)
    tip_before = state_ref_tip(bare_remote)

    result = run_cli(
        [
            "--repo",
            REPOSITORY,
            "release",
            "--branch",
            OUTSIDE_LANE_BRANCH,
            "--merged",
            MERGE_COMMIT_SHA,
        ],
        capsys,
    )

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        issueless_lane_refusal(OUTSIDE_LANE_BRANCH),
    )
    assert state_ref_tip(bare_remote) == tip_before


def test_a_merged_release_refuses_a_lane_claim_that_sits_on_another_branch_than_the_pull_requests(
    monkeypatch: pytest.MonkeyPatch,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-48, REL-57. The lane claim on `dependabot/x` is not the one
    pull request #12, merged from `dependabot/y`, landed; it stays."""
    arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.LaneIdentity(),
        trailers=("No-Item: fix",),
        pull_request_body="No-Item: fix",
        branch="dependabot/y",
        claim_branch=OUTSIDE_LANE_BRANCH,
    )
    claims_before = state_ref_claims(github_clone, bare_remote)

    result = run_cli(
        [
            "--repo",
            REPOSITORY,
            "release",
            "--branch",
            OUTSIDE_LANE_BRANCH,
            "--merged",
            "12",
        ],
        capsys,
    )

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        "ERROR: lane 'dependabot/x' is claimed on 'dependabot/x', not on pull request #12's "
        "branch 'dependabot/y'; release that claim by itself\n",
    )
    assert state_ref_claims(github_clone, bare_remote) == claims_before


@pytest.mark.parametrize(
    ("output_flags", "expected_stdout"),
    [
        pytest.param(
            (),
            "LANDED pull request #12 already; nothing left to release\n"
            "worktree: kept -- release ran from inside it\n",
            id="text",
        ),
        pytest.param(
            ("--json",),
            json.dumps(
                {
                    "ok": True,
                    "reason": "merged",
                    "outcome": "nothing left to release",
                    "issue": None,
                    "lane": True,
                    "branch": DOCS_BRANCH,
                    "worktree": "kept -- release ran from inside it",
                }
            )
            + "\n",
            id="json",
        ),
    ],
)
def test_a_merged_lane_release_with_no_claim_left_reports_nothing_left_to_release(
    monkeypatch: pytest.MonkeyPatch,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
    output_flags: tuple[str, ...],
    expected_stdout: str,
) -> None:
    """Spec: REL-47, REL-49, REL-51. A rerun on a `docs/` lane whose claim the
    first release removed closes nothing and writes no state."""
    arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=None,
        trailers=("No-Item: docs",),
        pull_request_body="No-Item: docs",
        branch=DOCS_BRANCH,
    )
    real_git(github_clone, "checkout", "-q", DOCS_BRANCH)
    tip_before = state_ref_tip(bare_remote)

    result = run_cli(["--repo", REPOSITORY, "release", "--merged", "12", *output_flags], capsys)

    assert (result.status, result.stdout, result.stderr) == (0, expected_stdout, "")
    assert state_ref_tip(bare_remote) == tip_before
