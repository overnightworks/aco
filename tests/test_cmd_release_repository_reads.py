"""How often `aco release --merged` reads its own repository's answer, `GET repos/{owner}/{name}`,
over the real adapter and the one fake `gh`: never, since the pull request's answer names the
default branch and the repository."""

from pathlib import Path

import pytest
from check_pull_request_fixtures import serve_json
from cli_fixtures import run_cli
from fake_gh import FakeGh
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from landing_over_gh import (
    PULL_PATH,
    merged_pull_request,
    repository_reads,
    serve_board_with_a_foreign_blocker,
    serve_landing,
)
from landing_over_gh import lane as build_lane

pytestmark = pytest.mark.integration


@pytest.fixture
def merged_lane(
    gh_server: FakeGh, github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A claimed lane whose pull request the forge shows merged, on a board holding an item
    blocked by a foreign issue."""
    lane = build_lane(github_clone, bare_remote, monkeypatch)
    serve_landing(gh_server, lane)
    serve_json(gh_server, PULL_PATH, merged_pull_request(lane))
    serve_board_with_a_foreign_blocker(gh_server)


@pytest.mark.usefixtures("merged_lane")
def test_a_release_of_a_merged_pull_request_reads_its_repository_never(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    result = run_cli(
        ["release", str(WORK_ITEM_ISSUE), "--merged", "12", "--branch", LANDING_BRANCH], capsys
    )

    assert result.status == 0, result.stderr
    assert "hint: could not read the board" not in result.stdout + result.stderr
    assert repository_reads(tmp_path) == 0
