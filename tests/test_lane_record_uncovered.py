"""The `lane_uncovered` figure of a released lane's record: the paths its merge changed that its
claim left uncovered."""

from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, write_repository_config
from cli_fixtures import real_git, run_cli
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from lane_record_fixtures import LANE_BRANCH
from merged_release import arrange_merged_pull_request, seed_open_item
from store_fixtures import lane_trailers

from aco import protocol, workboard
from aco.lane_record import LaneOutcome, parse_record


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        pytest.param(("feature.txt",), "lane_uncovered: 0", id="a-covering-scope"),
        pytest.param(("src/x.py",), "lane_uncovered: 1", id="an-uncovering-scope"),
    ],
)
def test_a_release_after_a_merge_outside_land_counts_the_paths_its_claim_leaves_uncovered(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    scope: tuple[str, ...],
    expected: str,
) -> None:
    """Spec: LANREC-112, LANREC-113"""
    arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.LaneIdentity(),
        trailers=("No-Item: docs",),
        pull_request_body="No-Item: docs",
        branch=LANE_BRANCH,
        scope=scope,
    )
    real_git(github_clone, "checkout", "-q", LANE_BRANCH)

    result = run_cli(["--repo", REPOSITORY, "release", "--merged", "12"], capsys)

    assert (result.status, result.stderr) == (0, "")
    assert [line for line in lane_trailers(bare_remote) if "uncovered" in line] == [expected]


BOARD = workboard.CONFIG_PATH.as_posix()
LANDED = "lane_outcome: landed"


@dataclass(frozen=True)
class Landing:
    """A merged pull request: the files the trunk commits before it, the files the pull request
    itself changes or removes, its claim's scope and the release's outcome and uncovered lines."""

    first_parent: dict[str, str]
    pull_request: dict[str, str]
    scope: tuple[str, ...]
    expected: list[str]
    removed: tuple[str, ...] = ()


def commit_files(clone: Path, files: dict[str, str], removed: tuple[str, ...] = ()) -> None:
    for name, text in files.items():
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        (clone / name).write_text(text)
    for name in removed:
        (clone / name).unlink()
    real_git(clone, "add", "-A")
    real_git(clone, "commit", "-q", "-m", "arranged files")


def outcome_and_uncovered_lines(remote: Path) -> list[str]:
    return [line for line in lane_trailers(remote) if line.startswith((LANDED, "lane_uncovered"))]


@pytest.mark.parametrize(
    "landing",
    [
        pytest.param(
            Landing(
                {"docs/registry.txt": "entry\n", BOARD: 'lane_shared = ["docs/registry.txt"]\n'},
                {BOARD: ""},
                ("feature.txt", BOARD),
                [LANDED, "lane_uncovered: 0"],
                removed=("docs/registry.txt",),
            ),
            id="a-tracked-entry-of-the-first-parent-covers-a-path",
        ),
        pytest.param(
            Landing(
                {},
                {"src/x.py": "added\n", BOARD: 'lane_shared = ["src/"]\n'},
                ("feature.txt", BOARD),
                [LANDED, "lane_uncovered: 1"],
            ),
            id="an-entry-the-pull-request-adds-covers-nothing",
        ),
        pytest.param(
            Landing(
                {BOARD: "an_unknown_key = true\n"},
                {"src/x.py": "added\n", BOARD: ""},
                ("feature.txt", BOARD),
                [LANDED],
            ),
            id="a-first-parent-configuration-with-an-unknown-key-leaves-no-line",
        ),
    ],
)
def test_a_release_reads_the_lane_shared_entries_of_the_merges_first_parent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    landing: Landing,
) -> None:
    """Spec: PIN-66, LANREC-112, LANREC-113"""
    if landing.first_parent:
        commit_files(github_clone, landing.first_parent)
        real_git(github_clone, "push", "-q", "origin", "main")
    real_git(github_clone, "checkout", "-q", "-b", "pull-request-base")
    commit_files(github_clone, landing.pull_request, landing.removed)
    arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.LaneIdentity(),
        trailers=("No-Item: docs",),
        pull_request_body="No-Item: docs",
        branch=LANE_BRANCH,
        scope=landing.scope,
    )
    real_git(github_clone, "checkout", "-q", LANE_BRANCH)

    result = run_cli(["--repo", REPOSITORY, "release", "--merged", "12"], capsys)

    assert (result.status, result.stderr) == (0, "")
    assert outcome_and_uncovered_lines(bare_remote) == landing.expected


def test_a_release_under_the_state_ref_counts_the_paths_its_claim_leaves_uncovered(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: LANREC-112, LANREC-113"""
    merged = arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=(f"Work-Item: #{WORK_ITEM_ISSUE}",),
        pull_request_body="",
        scope=("src/x.py",),
    )
    seed_open_item(github_clone, bare_remote)
    real_git(github_clone, "pull", "-q", "--ff-only", "origin", "main")
    write_repository_config(github_clone, 'storage = "state-ref"\n')
    real_git(github_clone, "checkout", "-q", LANDING_BRANCH)

    result = run_cli(
        ["release", str(WORK_ITEM_ISSUE), "--agent", "Ada", "--merged", merged.merge_commit],
        capsys,
    )

    assert (result.status, result.stderr) == (0, "")
    assert outcome_and_uncovered_lines(bare_remote) == [LANDED, "lane_uncovered: 1"]


def test_a_record_reads_its_uncovered_count_back_and_skips_a_key_it_does_not_know() -> None:
    """Spec: LANREC-114"""
    message = "release\n\nlane_outcome: landed\nlane_uncovered: 3\nlane_future: 7\n"

    record = parse_record(message)

    assert record is not None
    assert (record.outcome, record.uncovered) == (LaneOutcome.LANDED, 3)


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param("", id="missing"),
        pytest.param("lane_uncovered: 1\nlane_uncovered: 2\n", id="repeated"),
        pytest.param("lane_uncovered: many\n", id="malformed"),
    ],
)
def test_an_uncovered_count_that_is_missing_repeated_or_malformed_is_unknown(lines: str) -> None:
    """Spec: LANREC-114"""
    record = parse_record(f"release\n\nlane_outcome: landed\n{lines}")

    assert record is not None
    assert record.uncovered is None
