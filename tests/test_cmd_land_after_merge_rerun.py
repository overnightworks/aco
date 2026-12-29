"""Resume a landed lane using its immutable merge trailer and recorded head."""

import os
import shlex
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from cli_fixtures import (
    CliRun,
    configure_github_remote,
    fresh_observation,
    local_branches,
    real_git,
    run_cli,
    without_git_identity,
)
from github_fixtures import (
    FakeForge,
    LandingWorld,
    landed_world,
    landing_world,
)
from store_fixtures import claim_intent, state_ref_tip

from aco import board_config, checkout, forge, protocol, store

pytestmark = pytest.mark.integration


@dataclass(frozen=True)
class SeparateCase:
    identity: protocol.ClaimIdentity = field(default_factory=lambda: protocol.IssueIdentity(72))
    branch: str = "codex/issue-72-claims"
    body: str = "Work-Item: #72\n\nCloses #72"
    before_claim: str | None = None
    race_claim: str | None = None
    release_command: str = "aco release 72 --merged 12 --branch codex/issue-72-claims"
    keep_arguments: tuple[str, ...] = ()
    land_status: int = 0
    land_stdout: str = "LANDED pull request #12 already; nothing left to release\n"
    land_stderr: str = ""
    release_status: int = 0
    release_stdout: str = (
        "LANDED pull request #12 already; nothing left to release\nworktree: removed\n"
    )
    release_stderr: str = ""
    merge_calls: int = 1
    closed_items: frozenset[int] = frozenset()
    comments: dict[int, str] = field(default_factory=dict[int, str])
    issue_reads: tuple[int, ...] = ()
    claims: tuple[tuple[protocol.ClaimIdentity, str, str], ...] = ()
    lane_exists: bool = False
    branch_exists: bool = False
    publications: int = 0
    author_name: str = "Lander"
    author_email: str = "lander@example.com"


@dataclass(frozen=True)
class SeparateWorld:
    landing: LandingWorld
    original: Path
    lane: Path
    head: str
    case: SeparateCase


def separate_claims(world: SeparateWorld) -> tuple[tuple[protocol.ClaimIdentity, str, str], ...]:
    claims = store.peek_state(worktree=world.landing.clone, remote=str(world.landing.remote)).claims
    return tuple(
        sorted(
            ((claim.identity, claim.branch, str(claim.claim_id)) for claim in claims.values()),
            key=lambda claim: (claim[1], claim[2]),
        )
    )


@pytest.fixture
def separate_world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> SeparateWorld:
    case: SeparateCase = request.param

    def arrange(client: FakeForge, _head: str) -> None:
        client.allowed_methods = frozenset({board_config.MergeMethod.SQUASH})
        client.closes_on_merge = True

    original = landed_world(
        github_clone,
        bare_remote,
        monkeypatch,
        identity=case.identity,
        branch=case.branch,
        body=case.body,
        extra_arrange=arrange,
    )
    real_git(github_clone, "config", "user.name", "Original")
    real_git(github_clone, "config", "user.email", "original@example.com")
    clone = github_clone.parent / "landing-clone"
    real_git(github_clone.parent, "clone", "-q", str(bare_remote), str(clone))
    configure_github_remote(clone, bare_remote)
    without_git_identity(monkeypatch, clone)
    real_git(clone, "config", "user.name", "Lander")
    real_git(clone, "config", "user.email", "lander@example.com")
    monkeypatch.chdir(clone)
    landing = landing_world(
        clone,
        bare_remote,
        original.landing.forge,
        remote_tip=str(original.landing.unchanged["remote"]),
    )
    observed = {
        "landing.linked-worktrees": tuple(
            path for path in store.list_worktrees(clone) if path != clone
        ),
        "landing.lane-branch.exists": case.branch in local_branches(clone),
        "original.lane.head": real_git(original.lane, "rev-parse", "HEAD").stdout.strip(),
        "environment.GIT_AUTHOR_NAME": os.environ.get("GIT_AUTHOR_NAME"),
        "environment.GIT_COMMITTER_NAME": os.environ.get("GIT_COMMITTER_NAME"),
        "environment.GIT_AUTHOR_EMAIL": os.environ.get("GIT_AUTHOR_EMAIL"),
        "environment.GIT_COMMITTER_EMAIL": os.environ.get("GIT_COMMITTER_EMAIL"),
        "environment.EMAIL": os.environ.get("EMAIL"),
        "landing.user.name": real_git(clone, "config", "--local", "user.name").stdout,
        "landing.user.email": real_git(clone, "config", "--local", "user.email").stdout,
        "original.user.name": real_git(github_clone, "config", "--local", "user.name").stdout,
        "original.user.email": real_git(github_clone, "config", "--local", "user.email").stdout,
        "allowed.methods": landing.forge.allowed_methods,
        "closes-on-merge": landing.forge.closes_on_merge,
        "toplevel": Path(checkout.git_output(["rev-parse", "--show-toplevel"])),
        "cwd": Path.cwd(),
    }
    expected = {
        "landing.linked-worktrees": (),
        "landing.lane-branch.exists": False,
        "original.lane.head": original.landing.head,
        "environment.GIT_AUTHOR_NAME": None,
        "environment.GIT_COMMITTER_NAME": None,
        "environment.GIT_AUTHOR_EMAIL": None,
        "environment.GIT_COMMITTER_EMAIL": None,
        "environment.EMAIL": None,
        "landing.user.name": "Lander\n",
        "landing.user.email": "lander@example.com\n",
        "original.user.name": "Original\n",
        "original.user.email": "original@example.com\n",
        "allowed.methods": frozenset({board_config.MergeMethod.SQUASH}),
        "closes-on-merge": True,
        "toplevel": clone,
        "cwd": clone,
    }
    assert observed == expected
    return SeparateWorld(landing, github_clone, original.lane, original.landing.head, case)


def publish_separate_claim(world: SeparateWorld, claim_id: str) -> str | None:
    identity = protocol.IssueIdentity(72)
    written = store.commit_transition(
        observed=fresh_observation(world.original, world.landing.remote),
        subject=store.transition_subject("claim", identity, world.case.branch),
        intent=claim_intent(
            identity=identity,
            branch=world.case.branch,
            claim_id=claim_id,
            operation_id=claim_id + "-op",
        ),
    )
    return written.tip


@dataclass
class SeparateRelease:
    world: SeparateWorld
    tip: str | None
    publications: int = 0

    def run(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> CliRun:
        case = self.world.case
        monkeypatch.chdir(self.world.original)
        race_claim = case.race_claim
        if race_claim is not None:
            client = self.world.landing.forge
            original_landing = client.landing

            def landing(number: int) -> forge.Landing:
                if self.publications == 0:
                    self.tip = publish_separate_claim(self.world, race_claim)
                    self.publications += 1
                return original_landing(number)

            monkeypatch.setattr(client, "landing", landing)
        # Execute the release command whose printed spelling land_stdout verifies.
        return run_cli([*shlex.split(case.release_command)[1:], *case.keep_arguments], capsys)


def prepare_separate_rerun(
    world: SeparateWorld, capsys: pytest.CaptureFixture[str]
) -> tuple[str, SeparateRelease]:
    capsys.readouterr()
    initial = run_cli(["land", "12", "--head", world.head], capsys)
    client = world.landing.forge
    merge = client.landings[12].merge_commit
    observed = {
        "initial-land.exit": initial.status,
        "merge.commit": real_git(world.landing.remote, "rev-parse", "main").stdout.strip(),
        "merge.calls": len(client.merge_calls),
        "claims": separate_claims(world),
        "lane.exists": world.lane.exists(),
        "lane.branch.head": real_git(world.original, "rev-parse", world.case.branch).stdout.strip(),
        "recorded.head": client.landings[12].head_sha,
        "merge.parents": len(
            real_git(world.landing.remote, "show", "-s", "--format=%P", str(merge)).stdout.split()
        ),
        "lane.ancestor": real_git(
            world.landing.remote, "merge-base", "--is-ancestor", world.head, str(merge), check=False
        ).returncode,
    }
    expected = {
        "initial-land.exit": 0,
        "merge.commit": merge,
        "merge.calls": 1,
        "claims": (),
        "lane.exists": True,
        "lane.branch.head": world.head,
        "recorded.head": world.head,
        "merge.parents": 1,
        "lane.ancestor": 1,
    }
    assert observed == expected
    client.closed_issues.discard(72)
    client.landing_comments.clear()
    client.issue_reference_lookups.clear()
    tip = state_ref_tip(world.landing.remote)
    before_claims = ()
    if world.case.before_claim is not None:
        tip = publish_separate_claim(world, world.case.before_claim)
        before_claims = world.case.claims
    release = SeparateRelease(world, tip)
    observed = {
        "closed.items": frozenset(client.closed_issues),
        "landing.comments": client.landing_comments,
        "issue.reads": tuple(client.issue_reference_lookups),
        "claims": separate_claims(world),
        "state.tip": state_ref_tip(world.landing.remote),
    }
    expected = {
        "closed.items": frozenset[int](),
        "landing.comments": dict[int, str](),
        "issue.reads": (),
        "claims": before_claims,
        "state.tip": tip,
    }
    assert observed == expected
    return str(merge), release


def assert_rerun_race_guard(
    world: SeparateWorld, release: SeparateRelease, *, follow_up_checkout: Path
) -> None:
    observed_guard = {
        "race.publications.after": release.publications,
        "follow-up.cwd": Path.cwd(),
        "follow-up.toplevel": Path(checkout.git_output(["rev-parse", "--show-toplevel"])),
    }
    expected_guard = {
        "race.publications.after": world.case.publications,
        "follow-up.cwd": follow_up_checkout,
        "follow-up.toplevel": follow_up_checkout,
    }
    assert observed_guard == expected_guard


def assert_separate_rerun_outcome(
    world: SeparateWorld,
    release: SeparateRelease,
    *,
    merge: str,
    before_tip: str | None,
    land_result: CliRun,
    land_tip: str | None,
    follow_up_checkout: Path,
) -> None:
    """Assert the race guard, then the land outcome of a rerun in a separate
    checkout against the world's case."""
    case = world.case
    assert_rerun_race_guard(world, release, follow_up_checkout=follow_up_checkout)
    observed = {
        "land.exit": land_result.status,
        "land.stdout": land_result.stdout,
        "land.stderr": land_result.stderr,
        "merge.calls": len(world.landing.forge.merge_calls),
        "closed.items": frozenset(world.landing.forge.closed_issues),
        "landing.comments": world.landing.forge.landing_comments,
        "issue.reads": tuple(world.landing.forge.issue_reference_lookups),
        "claims": separate_claims(world),
        "state.tip": state_ref_tip(world.landing.remote),
        "land.state.tip": land_tip,
        "lane.exists": world.lane.exists(),
        "lane.branch.exists": case.branch in local_branches(world.original),
    }
    expected = {
        "land.exit": case.land_status,
        "land.stdout": case.land_stdout.format(merge=merge),
        "land.stderr": case.land_stderr.format(merge=merge),
        "merge.calls": case.merge_calls,
        "closed.items": case.closed_items,
        "landing.comments": case.comments,
        "issue.reads": case.issue_reads,
        "claims": case.claims,
        "state.tip": release.tip,
        "land.state.tip": before_tip,
        "lane.exists": case.lane_exists,
        "lane.branch.exists": case.branch_exists,
    }
    assert observed == expected


FOREIGN_LANE = SeparateCase(
    identity=protocol.LaneIdentity(),
    branch="dependabot/x",
    body="No-Item: fix",
    release_command="aco release --merged 12 --branch dependabot/x",
    land_stdout="LANDED pull request #12 already; nothing left to release\n",
)
RACE_RELEASE_STDOUT = (
    "LANDED pull request #12 already; nothing left to release\n"
    "worktree: kept -- claimed again while this release ran\n"
)
KEEP_RELEASE_STDOUT = (
    "LANDED pull request #12 already; nothing left to release\n"
    "worktree: kept -- --keep-worktree was given\n"
)


class TestLandAfterMergeRerun:
    @pytest.mark.parametrize(
        "separate_world",
        [
            pytest.param(
                SeparateCase(
                    land_stdout="RELEASED issue #72: landing\nfreed: none\nnext: none\n"
                    "worktree: kept -- no linked worktree on codex/issue-72-claims "
                    "in this checkout; "
                    "run aco release 72 --merged 12 --branch codex/issue-72-claims "
                    "in the checkout that holds it\nmerged: {merge}\n",
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="local-identity",
            )
        ],
        indirect=True,
    )
    def test_lands_from_a_separate_clone(
        self, separate_world: SeparateWorld, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """LANDCMD-25. Example: E-LANDCMD-18a. Local identity releases; the original lane stays."""
        world = separate_world
        case = world.case
        capsys.readouterr()
        result = run_cli(["land", "12", "--head", world.head], capsys)
        observed = {
            "land.exit": result.status,
            "land.stdout": result.stdout,
            "land.stderr": result.stderr,
            "merge.calls": len(world.landing.forge.merge_calls),
            "claims": separate_claims(world),
            "lane.exists": world.lane.exists(),
            "lane.branch.exists": world.case.branch in local_branches(world.original),
            "release.author.name": real_git(
                world.landing.remote, "show", "-s", "--format=%an", store.STATE_REF, check=False
            ).stdout.strip(),
            "release.author.email": real_git(
                world.landing.remote, "show", "-s", "--format=%ae", store.STATE_REF, check=False
            ).stdout.strip(),
        }
        expected = {
            "land.exit": case.land_status,
            "land.stdout": case.land_stdout.format(
                merge=world.landing.forge.landings[12].merge_commit
            ),
            "land.stderr": case.land_stderr,
            "merge.calls": case.merge_calls,
            "claims": case.claims,
            "lane.exists": case.lane_exists,
            "lane.branch.exists": case.branch_exists,
            "release.author.name": case.author_name,
            "release.author.email": case.author_email,
        }
        assert observed == expected

    @pytest.mark.parametrize(
        "separate_world",
        [
            pytest.param(SeparateCase(), id="issue-removes-the-lane"),
            pytest.param(
                SeparateCase(
                    race_claim="reopened-claim",
                    publications=1,
                    release_stdout=RACE_RELEASE_STDOUT,
                    claims=(
                        (protocol.IssueIdentity(72), "codex/issue-72-claims", "reopened-claim"),
                    ),
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="issue-a-claim-taken-meanwhile-keeps-the-lane",
            ),
            pytest.param(
                SeparateCase(
                    keep_arguments=("--keep-worktree",),
                    release_stdout=KEEP_RELEASE_STDOUT,
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="issue-the-keep-worktree-flag-keeps-the-lane",
            ),
            pytest.param(FOREIGN_LANE, id="foreign-lane-removes-the-lane"),
            pytest.param(
                replace(
                    FOREIGN_LANE,
                    race_claim="reopened-claim",
                    publications=1,
                    release_stdout=RACE_RELEASE_STDOUT,
                    claims=((protocol.IssueIdentity(72), "dependabot/x", "reopened-claim"),),
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="foreign-lane-a-claim-taken-meanwhile-keeps-the-lane",
            ),
            pytest.param(
                replace(
                    FOREIGN_LANE,
                    keep_arguments=("--keep-worktree",),
                    release_stdout=KEEP_RELEASE_STDOUT,
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="foreign-lane-the-keep-worktree-flag-keeps-the-lane",
            ),
        ],
        indirect=True,
    )
    def test_releases_in_the_original_checkout(
        self,
        separate_world: SeparateWorld,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Spec: LANDCMD-38, REL-26, REL-47, REL-55, REL-59. Example: E-LANDCMD-18a, E-REL-24."""
        world = separate_world
        merge, release = prepare_separate_rerun(world, capsys)
        before_tip = release.tip
        land_result = run_cli(["land", "12", "--head", world.head], capsys)
        land_tip = state_ref_tip(world.landing.remote)
        release_result = release.run(monkeypatch, capsys)
        assert_separate_rerun_outcome(
            world,
            release,
            merge=merge,
            before_tip=before_tip,
            land_result=land_result,
            land_tip=land_tip,
            follow_up_checkout=world.original,
        )
        assert (release_result.status, release_result.stdout, release_result.stderr) == (
            world.case.release_status,
            world.case.release_stdout,
            world.case.release_stderr,
        )

    @pytest.mark.parametrize(
        "separate_world",
        [
            pytest.param(
                replace(
                    FOREIGN_LANE,
                    before_claim="bob-claim",
                    land_status=2,
                    land_stdout="",
                    land_stderr="ERROR: MERGED pull request #12 as {merge}; follow-up incomplete: "
                    "release (branch 'dependabot/x' is not an issueless lane; "
                    "pass an issue number, or check out a branch prefixed 'docs/' or 'fix/'); "
                    "re-run aco land 12 --head <sha>\n",
                    claims=((protocol.IssueIdentity(72), "dependabot/x", "bob-claim"),),
                    lane_exists=True,
                    branch_exists=True,
                ),
                id="foreign-lane-an-issue-claim-taken-since-the-release-refuses",
            ),
        ],
        indirect=True,
    )
    def test_refuses_a_foreign_lane_with_an_issue_claim(
        self, separate_world: SeparateWorld, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: REL-58. An issue claim prevents an issueless rerun from releasing the lane."""
        world = separate_world
        merge, release = prepare_separate_rerun(world, capsys)
        before_tip = release.tip
        result = run_cli(["land", "12", "--head", world.head], capsys)
        assert_separate_rerun_outcome(
            world,
            release,
            merge=merge,
            before_tip=before_tip,
            land_result=result,
            land_tip=state_ref_tip(world.landing.remote),
            follow_up_checkout=world.landing.clone,
        )
