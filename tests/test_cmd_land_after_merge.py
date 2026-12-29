"""Land's trunk update, repository reminder, cleanup and incomplete follow-up."""

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import pytest
from board_fixtures import board_issue, complete_contract
from cli_fixtures import (
    MainBranchState,
    init_bare_repository,
    local_branches,
    move_trunk,
    real_git,
    run_cli,
    stub_one_git_call,
    track_board_config,
    trunk_git_calls,
)
from github_fixtures import (
    LANDING_DEFAULT_BRANCH,
    FakeForge,
    LaneLandingWorld,
    arrange_follow_up_failures,
    landed_world,
)

from aco import process, store
from aco.board_config import MergeMethod

pytestmark = pytest.mark.integration


class TrunkState(Enum):
    ALIGNED = "0\t1\n"
    DIVERGED = "1\t1\n"


class ExpectedTrunk(Enum):
    UNCHANGED = "unchanged"
    FAST_FORWARDED = "fast-forwarded"


@dataclass(frozen=True)
class FailureCase:
    stderr: str
    error: str | None = None
    trunk: TrunkState = TrunkState.ALIGNED
    delete_error: str | None = None
    close_error: str | None = None
    deleted_branches: tuple[str, ...] = ("codex/issue-72-claims",)
    fetch_calls: tuple[str, ...] = ("fetch",)
    expected_trunk: ExpectedTrunk = ExpectedTrunk.UNCHANGED


def release_failure_case() -> FailureCase:
    return FailureCase(
        "ERROR: MERGED pull request #12 as <sha>; follow-up incomplete: "
        "release (forge unreachable); re-run aco land 12 --head <sha>\n",
        close_error="forge unreachable",
        expected_trunk=ExpectedTrunk.FAST_FORWARDED,
    )


@dataclass
class FailureWorld:
    landing: LaneLandingWorld
    case: FailureCase
    lane: Path
    trunk_before: str
    remote_before: str


class CanonicalRemote(Enum):
    ORIGIN = "origin"
    HUB = "hub"


@dataclass(frozen=True)
class TrunkCase:
    canonical: CanonicalRemote
    main: MainBranchState
    arguments: tuple[str, ...] = ()
    stdout: str = (
        "RELEASED issue #72: landing\nfreed: none\nnext: none\nworktree: removed\n"
        "merged: {merged}\n"
    )
    status: int = 0
    stderr: str = ""
    fetch_calls: tuple[str, ...] = ("fetch",)
    origin_calls: tuple[str, ...] = ("fetch",)
    lane_exists: bool = False


@dataclass
class TrunkWorld:
    landing: LaneLandingWorld
    case: TrunkCase
    lane: Path


class PackageFile(Enum):
    OWN = '[project]\nname = "overnightworks-aco"\n'
    OTHER = '[project]\nname = "other-package"\n'
    ABSENT = None
    INVALID = "[\n"
    PROJECT_SCALAR = 'project = "overnightworks-aco"\n'


@dataclass(frozen=True)
class PackageCase:
    package: PackageFile
    stdout: str = (
        "RELEASED issue #72: landing\nfreed: none\nnext: none\nworktree: removed\n"
        "merged: {merged}\n"
    )
    rerun_stdout: str = "LANDED pull request #12 already; nothing left to release\n"
    arguments: tuple[str, ...] = ()
    status: int = 0
    stderr: str = ""
    rerun_status: int = 0
    rerun_stderr: str = ""


@dataclass
class PackageWorld:
    landing: LaneLandingWorld
    case: PackageCase


@dataclass(frozen=True)
class KeepCase:
    arguments: tuple[str, ...] = ("--keep-worktree",)
    status: int = 0
    stdout: str = (
        "RELEASED issue #72: landing\nfreed: none\nnext: none\n"
        "worktree: kept -- --keep-worktree was given\nmerged: {merged}\n"
    )
    stderr: str = ""
    lane_exists: bool = True
    lane_status: str = ""
    branches: frozenset[str] = frozenset({"main", "codex/issue-72-claims"})
    claims: tuple[str, ...] = ()


@dataclass
class KeepWorld:
    landing: LaneLandingWorld
    case: KeepCase
    lane: Path


@pytest.fixture
def keep_world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> KeepWorld:
    landed = landed_world(github_clone, bare_remote, monkeypatch)
    return KeepWorld(landed.landing, request.param, landed.lane)


@pytest.fixture
def package_world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> PackageWorld:
    case: PackageCase = request.param

    def arrange(client: FakeForge, _head: str) -> None:
        if case.package.value is not None:
            (github_clone / "pyproject.toml").write_text(case.package.value)
            real_git(github_clone, "add", "pyproject.toml")
            real_git(github_clone, "commit", "-qm", "package identity")
            real_git(github_clone, "push", "-q", "origin", LANDING_DEFAULT_BRANCH)

    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=arrange)
    package = real_git(github_clone, "show", "HEAD:pyproject.toml", check=False)
    lane_file = landed.lane / "pyproject.toml"
    observed = {
        "package.trunk": package.stdout if package.returncode == 0 else None,
        "package.lane": lane_file.read_text() if lane_file.exists() else None,
    }
    expected = {"package.trunk": case.package.value, "package.lane": None}
    assert observed == expected
    return PackageWorld(landed.landing, case)


@dataclass(frozen=True)
class LaggingListingCase:
    other_open: tuple[int, ...]
    next_line: str

    @property
    def next_number(self) -> int | None:
        return self.other_open[0] if self.other_open else None


@dataclass
class LaggingListingWorld:
    landing: LaneLandingWorld
    case: LaggingListingCase


@pytest.fixture
def lagging_world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> LaggingListingWorld:
    case: LaggingListingCase = request.param

    def arrange(client: FakeForge, _head: str) -> None:
        client.board_issues = tuple(
            board_issue(
                number, "Other card" if number != 72 else "Landed card", complete_contract("Go.")
            )
            for number in (72, *case.other_open)
        )

    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=arrange)
    return LaggingListingWorld(landed.landing, case)


def delete_recorded_head(clone: Path, remote: str) -> int:
    real_git(clone, "remote", "set-head", remote, "--delete")
    return real_git(
        clone, "show-ref", "--verify", "--quiet", f"refs/remotes/{remote}/HEAD", check=False
    ).returncode


@pytest.fixture
def hub_remote(github_clone: Path, bare_remote: Path) -> Path:
    """Publish the configured canonical trunk beside the origin decoy."""
    remote = init_bare_repository(github_clone.parent / "hub.git")
    url = "https://github.com/example/agent-coordination.git"
    real_git(github_clone, "config", f"url.{remote}.insteadOf", url)
    real_git(github_clone, "remote", "add", "hub", url)
    old_tip = real_git(bare_remote, "rev-parse", "main").stdout.strip()
    track_board_config(github_clone, 'canonical_remote = "hub"\n')
    trunk = real_git(github_clone, "rev-parse", "trunk").stdout.strip()
    real_git(github_clone, "push", "-q", "hub", "trunk", f"{old_tip}:refs/heads/main")
    real_git(remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
    head_status = delete_recorded_head(github_clone, "hub")
    observed = {
        "hub.board-config": real_git(github_clone, "show", "HEAD:.aco/board.toml").stdout,
        "hub.url": real_git(github_clone, "config", "remote.hub.url").stdout,
        "hub.remote-head": real_git(remote, "symbolic-ref", "HEAD").stdout,
        "hub.trunk": real_git(remote, "rev-parse", "trunk").stdout.strip(),
        "hub.main": real_git(remote, "rev-parse", "main").stdout.strip(),
        "hub.head-status": head_status,
    }
    expected = {
        "hub.board-config": 'canonical_remote = "hub"\n',
        "hub.url": "https://github.com/example/agent-coordination.git\n",
        "hub.remote-head": "refs/heads/trunk\n",
        "hub.trunk": trunk,
        "hub.main": old_tip,
        "hub.head-status": 1,
    }
    assert observed == expected
    return remote


@pytest.fixture
def trunk_world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> TrunkWorld:
    case: TrunkCase = request.param
    move_trunk(github_clone, bare_remote, main_state=case.main)
    observed = delete_recorded_head(github_clone, "origin")
    expected = 1
    assert observed == expected
    remote = bare_remote
    config = ""
    if case.canonical is CanonicalRemote.HUB:
        remote = request.getfixturevalue("hub_remote")
        config = 'canonical_remote = "hub"\n'

    def arrange(client: FakeForge, head: str) -> None:
        if case.canonical is CanonicalRemote.HUB:
            real_git(github_clone, "push", "-q", "hub", "codex/issue-72-claims")
            observed = {
                "hub.lane": real_git(remote, "rev-parse", "codex/issue-72-claims").stdout.strip(),
                "hub.merge-remote": client.merge_remote,
            }
            expected = {"hub.lane": head, "hub.merge-remote": remote}
            assert observed == expected

    landed = landed_world(
        github_clone,
        remote,
        monkeypatch,
        default_branch="trunk",
        head_config=config,
        extra_arrange=arrange,
    )
    return TrunkWorld(landed.landing, case, landed.lane)


@pytest.fixture
def world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> FailureWorld:
    case: FailureCase = request.param
    real_git(github_clone, "config", "advice.diverging", "false")

    def arrange(client: FakeForge, _head: str) -> None:
        arrange_follow_up_failures(client, case.close_error, case.delete_error)
        if case.trunk is TrunkState.DIVERGED:
            real_git(github_clone, "commit", "--allow-empty", "-qm", "local trunk change")
        observed = {
            "topology": real_git(
                github_clone, "rev-list", "--left-right", "--count", "main...codex/issue-72-claims"
            ).stdout,
            "advice": real_git(github_clone, "config", "advice.diverging").stdout,
        }
        expected = {
            "topology": case.trunk.value,
            "advice": "false\n",
        }
        assert observed == expected

    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=arrange)
    if case.error is not None:
        stub_one_git_call(monkeypatch, ["fetch", "origin"], exit_status=1, stderr=case.error)
        probe = process.run_git(["fetch", "origin"], directory=github_clone)
        observed = (probe.exit_status, probe.stderr)
        expected = (1, case.error.encode())
        assert observed == expected
    return FailureWorld(
        landed.landing,
        case,
        landed.lane,
        real_git(github_clone, "rev-parse", LANDING_DEFAULT_BRANCH).stdout.strip(),
        real_git(bare_remote, "rev-parse", LANDING_DEFAULT_BRANCH).stdout.strip(),
    )


class TestLandAfterMerge:
    @pytest.mark.parametrize(
        "keep_world", [pytest.param(KeepCase(), id="keep-worktree")], indirect=True
    )
    def test_keeps_the_requested_worktree(
        self, keep_world: KeepWorld, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: REL-26.
        Land's Never 2 delegates cleanup; the explicit land sentence is still missing.
        """
        landing = keep_world.landing
        case = keep_world.case
        capsys.readouterr()
        result = run_cli(["land", "12", "--head", landing.head, *case.arguments], capsys)
        claims = store.peek_state(worktree=landing.clone, remote=str(landing.remote)).claims
        observed = {
            "exit": result.status,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "lane.exists": keep_world.lane.exists(),
            "lane.head": real_git(
                landing.clone,
                "rev-parse",
                "--verify",
                "--quiet",
                "refs/heads/codex/issue-72-claims",
                check=False,
            ).stdout.strip(),
            "lane.status": real_git(keep_world.lane, "status", "--porcelain").stdout
            if keep_world.lane.exists()
            else None,
            "branches": local_branches(landing.clone),
            "claims": tuple(sorted(str(claim.claim_id) for claim in claims.values())),
        }
        expected = {
            "exit": case.status,
            "stdout": case.stdout.format(merged=landing.forge.landings[12].merge_commit),
            "stderr": case.stderr,
            "lane.exists": case.lane_exists,
            "lane.head": landing.head,
            "lane.status": case.lane_status,
            "branches": case.branches,
            "claims": case.claims,
        }
        assert observed == expected

    @pytest.mark.parametrize(
        "package_world",
        [
            pytest.param(
                PackageCase(
                    PackageFile.OWN,
                    "RELEASED issue #72: landing\nfreed: none\nnext: none\nworktree: removed\n"
                    "merged: {merged}\n"
                    "reinstall: "
                    "uv tool install --force --python 3.14 --from '.[serve]' overnightworks-aco\n",
                ),
                id="this-package",
            ),
            pytest.param(
                PackageCase(PackageFile.OTHER),
                id="another-package",
            ),
            pytest.param(
                PackageCase(PackageFile.ABSENT),
                id="no-pyproject-toml",
            ),
            pytest.param(
                PackageCase(PackageFile.INVALID),
                id="invalid-pyproject-toml",
            ),
            pytest.param(
                PackageCase(PackageFile.PROJECT_SCALAR),
                id="project-is-not-a-table",
            ),
        ],
        indirect=True,
    )
    def test_prints_the_repository_reminder(
        self, package_world: PackageWorld, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: LANDCMD-17, LANDCMD-38.
        The own-package rerun proves "no LANDCMD-17 line follows".
        """
        case = package_world.case
        capsys.readouterr()
        arguments = ["land", "12", "--head", package_world.landing.head, *case.arguments]
        result = run_cli(arguments, capsys)
        rerun = run_cli(arguments, capsys)
        observed = {
            "exit": result.status,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "rerun.exit": rerun.status,
            "rerun.stdout": rerun.stdout,
            "rerun.stderr": rerun.stderr,
        }
        expected = {
            "exit": case.status,
            "stdout": case.stdout.format(
                merged=package_world.landing.forge.landings[12].merge_commit
            ),
            "stderr": case.stderr,
            "rerun.exit": case.rerun_status,
            "rerun.stdout": case.rerun_stdout,
            "rerun.stderr": case.rerun_stderr,
        }
        assert observed == expected

    @pytest.mark.parametrize(
        "trunk_world",
        [
            pytest.param(
                TrunkCase(CanonicalRemote.ORIGIN, MainBranchState.REMOTE_LEFTOVER),
                id="origin-trunk-fast-forwards",
            ),
            pytest.param(
                TrunkCase(CanonicalRemote.HUB, MainBranchState.REMOTE_LEFTOVER, origin_calls=()),
                id="hub-trunk-fast-forwards",
            ),
            pytest.param(
                TrunkCase(CanonicalRemote.ORIGIN, MainBranchState.ABSENT),
                id="origin-without-main-fast-forwards",
            ),
        ],
        indirect=True,
    )
    def test_uses_the_forges_trunk(
        self,
        trunk_world: TrunkWorld,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Spec: LANDCMD-20, LANDCMD-21, REL-37, REL-38, REL-25."""
        landing = trunk_world.landing
        case = trunk_world.case
        calls = trunk_git_calls(monkeypatch, case.canonical.value)
        origin_calls = trunk_git_calls(monkeypatch, "origin")
        capsys.readouterr()
        result = run_cli(["land", "12", "--head", landing.head, *case.arguments], capsys)
        land_calls = list(calls)
        origin_land_calls = list(origin_calls)
        observed = {
            "exit": result.status,
            "stderr": result.stderr,
            "stdout": result.stdout,
            "fetch.calls": land_calls,
            "origin.calls": origin_land_calls,
            "trunk": real_git(landing.clone, "rev-parse", "trunk").stdout.strip(),
            "lane.exists": trunk_world.lane.exists(),
        }
        expected = {
            "exit": case.status,
            "stderr": case.stderr,
            "stdout": case.stdout.format(merged=landing.forge.landings[12].merge_commit),
            "fetch.calls": [(call, landing.clone.resolve()) for call in case.fetch_calls],
            "origin.calls": [(call, landing.clone.resolve()) for call in case.origin_calls],
            "trunk": landing.forge.landings[12].merge_commit,
            "lane.exists": case.lane_exists,
        }
        assert observed == expected

    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(
                FailureCase(
                    "ERROR: MERGED pull request #12 as <sha>; follow-up incomplete: "
                    "delete-branch (delete branch failed (simulated)); "
                    "re-run aco land 12 --head <sha>\n",
                    delete_error="delete branch failed (simulated)",
                    deleted_branches=(),
                    fetch_calls=(),
                ),
                id="delete-branch",
            ),
            pytest.param(
                FailureCase(
                    "ERROR: MERGED pull request #12 as <sha>; follow-up incomplete: "
                    "fast-forward (fatal: unreachable); re-run aco land 12 --head <sha>\n",
                    error="fatal: unreachable",
                ),
                id="fetch-fails",
            ),
            pytest.param(
                FailureCase(
                    "ERROR: MERGED pull request #12 as <sha>; follow-up incomplete: "
                    "fast-forward (fatal: unreachable\\n\\x1b[2Jhint: \\u202eretry); "
                    "re-run aco land 12 --head <sha>\n",
                    error="fatal: unreachable\n\x1b[2Jhint: \u202eretry",
                ),
                id="fetch-fails-with-terminal-controls-escaped",
            ),
            pytest.param(
                FailureCase(
                    "ERROR: MERGED pull request #12 as <sha>; follow-up incomplete: "
                    "fast-forward (fatal: Not possible to fast-forward, aborting.); "
                    "re-run aco land 12 --head <sha>\n",
                    trunk=TrunkState.DIVERGED,
                ),
                id="ff-only-fails",
            ),
            pytest.param(
                release_failure_case(),
                id="release-fails",
            ),
        ],
        indirect=True,
    )
    def test_reports_incomplete_follow_up(
        self,
        world: FailureWorld,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Spec: LANDCMD-15, LANDCMD-26, LANDCMD-21, REL-24.
        Each failed step retains recoverable state and prints its own error and retry.
        """
        landing = world.landing
        calls = trunk_git_calls(monkeypatch, "origin")
        capsys.readouterr()
        result = run_cli(["land", "12", "--head", landing.head], capsys)
        land_calls = list(calls)
        remote = real_git(landing.remote, "rev-parse", landing.default_branch).stdout.strip()
        trunk = real_git(landing.clone, "rev-parse", landing.default_branch).stdout.strip()
        claims = store.peek_state(worktree=landing.clone, remote=str(landing.remote)).claims
        branches = local_branches(landing.clone)
        expected_trunks = {
            ExpectedTrunk.UNCHANGED: world.trunk_before,
            ExpectedTrunk.FAST_FORWARDED: landing.forge.landings[12].merge_commit,
        }
        observed = {
            "exit": result.status,
            "stdout": result.stdout,
            "stderr": result.stderr.replace(remote.strip(), "<sha>"),
            "merge.recorded": landing.forge.landings[12].merge_commit is not None,
            "merge.calls": len(landing.forge.merge_calls),
            "deleted.branches": tuple(landing.forge.deleted_branches),
            "trunk": trunk,
            "closed.items": set(landing.forge.closed_issues),
            "landing.comments": dict(landing.forge.landing_comments),
            "claims": tuple(sorted(str(claim.claim_id) for claim in claims.values())),
            "lane.exists": world.lane.exists(),
            "lane.branch.exists": "codex/issue-72-claims" in branches,
            "fetch.calls": land_calls,
            "remote.moved": remote != world.remote_before,
        }
        expected = {
            "exit": 2,
            "stdout": "",
            "stderr": world.case.stderr,
            "merge.recorded": True,
            "merge.calls": 1,
            "deleted.branches": world.case.deleted_branches,
            "trunk": expected_trunks[world.case.expected_trunk],
            "closed.items": set[int](),
            "landing.comments": dict[int, str](),
            "claims": ("landing",),
            "lane.exists": True,
            "lane.branch.exists": True,
            "fetch.calls": [(call, landing.clone.resolve()) for call in world.case.fetch_calls],
            "remote.moved": True,
        }
        assert observed == expected

    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(
                release_failure_case(),
                id="release-fails",
            )
        ],
        indirect=True,
    )
    def test_release_reports_the_same_close_failure(
        self, world: FailureWorld, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: LANDCMD-26. Land preserves standalone release's failure sentence."""
        capsys.readouterr()
        result = run_cli(["land", "12", "--head", world.landing.head], capsys)
        release = run_cli(
            ["release", "72", "--merged", "12", "--branch", "codex/issue-72-claims"], capsys
        )
        land_sentence = result.stderr.partition("release (")[2].rpartition(
            "); re-run aco land 12 --head <sha>\n"
        )[0]
        release_sentence = release.stderr.removeprefix("ERROR: ").removesuffix("\n")
        observed = {
            "release.exit": release.status,
            "release.stdout": release.stdout,
            "release.stderr": release.stderr,
            "land.release-sentence": land_sentence,
            "release.sentence": release_sentence,
            "release.sentence-equal": land_sentence == release_sentence,
        }
        expected = {
            "release.exit": 2,
            "release.stdout": "",
            "release.stderr": f"ERROR: {world.case.close_error}\n",
            "land.release-sentence": world.case.close_error,
            "release.sentence": world.case.close_error,
            "release.sentence-equal": True,
        }
        assert observed == expected

    @pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
    @pytest.mark.parametrize(
        "lagging_world",
        [
            pytest.param(
                LaggingListingCase(other_open=(80,), next_line="next: #80"),
                id="names-the-other-open-item",
            ),
            pytest.param(LaggingListingCase(other_open=(), next_line="next: none"), id="none-left"),
        ],
        indirect=True,
    )
    def test_next_never_names_the_item_the_release_closed(
        self,
        lagging_world: LaggingListingWorld,
        as_json: bool,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Spec: LAND-82. The forge's open listing still shows the closed item."""
        capsys.readouterr()
        if as_json:
            forge = lagging_world.landing.forge
            forge.merge_landing(
                12,
                head_sha=forge.landings[12].head_sha,
                method=MergeMethod.MERGE,
                title="Merge #12",
                body="Work-Item: #72",
            )
            result = run_cli(
                ["release", "72", "--merged", "12", "--branch", "codex/issue-72-claims", "--json"],
                capsys,
            )
            printed = json.loads(result.stdout)["next"]
            expected_next = lagging_world.case.next_number
        else:
            result = run_cli(["land", "12", "--head", lagging_world.landing.head], capsys)
            printed = [
                line.split(" score")[0]
                for line in result.stdout.splitlines()
                if line.startswith("next:")
            ]
            expected_next = [lagging_world.case.next_line]
        assert {"exit": result.status, "next": printed} == {"exit": 0, "next": expected_next}
