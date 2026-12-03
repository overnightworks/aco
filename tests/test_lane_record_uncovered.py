"""The `lane_uncovered` figure of a released lane's record: the paths its merge changed that its
claim left uncovered."""

from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from cli_fixtures import real_git, run_cli
from lane_record_fixtures import LANE_BRANCH
from merged_release import arrange_merged_pull_request
from store_fixtures import lane_trailers

from aco import protocol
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
