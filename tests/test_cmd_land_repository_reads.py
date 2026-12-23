"""How often `aco land` reads its own repository's answer, `GET repos/{owner}/{name}`, over the
real adapter and the one fake `gh`: a direct merge for its merge settings, a queue landing and a
rerun never."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from check_pull_request_fixtures import serve_json
from cli_fixtures import run_cli
from fake_gh import FakeGh, Resource
from issue_on_github import Revision
from landing_over_gh import (
    PULL_PATH,
    REPOSITORY_PATH,
    Lane,
    merged_pull_request,
    repository_reads,
    serve_board_with_a_foreign_blocker,
    serve_landing,
)
from landing_over_gh import lane as build_lane

from aco import cmd_land_queue

pytestmark = pytest.mark.integration

_BOARD_HINT = "hint: could not read the board"


@pytest.fixture
def lane_with_board(
    gh_server: FakeGh, github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> Lane:
    """A claimed lane on a forge whose open board holds an item blocked by a foreign issue."""
    serve_board_with_a_foreign_blocker(gh_server)
    return build_lane(github_clone, bare_remote, monkeypatch)


def _queue_state(state: str, merge_commit: str | None) -> Resource:
    pull_request = {
        "state": state,
        "mergeCommit": None if merge_commit is None else {"oid": merge_commit},
        "mergeQueueEntry": None,
        "removals": {"nodes": []},
        "additions": {"nodes": []},
    }
    return Resource(json.dumps({"data": {"repository": {"pullRequest": pull_request}}}))


def _serve_queued_landing(gh: FakeGh, lane: Lane) -> None:
    """A branch that requires the merge queue: the message is written into the pull request, the
    enqueue pinned to its head, and the queue has merged it by the next read."""
    serve_landing(gh, lane)
    serve_json(gh, f"{REPOSITORY_PATH}/rules/branches/main", [{"type": "merge_queue"}])
    gh.serve("mergeQueueEntry", _queue_state("OPEN", None))
    lookup = {"id": "PR_node", "headRefOid": lane.head}
    serve_json(gh, "headRefOid", {"data": {"repository": {"pullRequest": lookup}}})
    queued = {"data": {"enqueuePullRequest": {"mergeQueueEntry": {"id": "MQE_node"}}}}
    merged = {
        "mergeQueueEntry": _queue_state("MERGED", lane.merged),
        PULL_PATH: Resource(json.dumps(merged_pull_request(lane))),
    }
    gh.serve("enqueuePullRequest", Resource(json.dumps(queued), then=merged))
    before_write = {"n0": {"__typename": "PullRequest"}}
    serve_json(gh, "timelineItems", {"data": {"repository": before_write}})
    written = "written"
    serve_json(gh, f"PATCH {REPOSITORY_PATH}/issues/12", {"body": written})
    revisions = [Revision(body).node() for body in (written, "Work-Item: #72\n\nCloses #72")]
    history = {"n0": {"userContentEdits": {"nodes": revisions}}}
    serve_json(gh, "graphql", {"data": {"repository": history}})


def _serve_merged_landing(gh: FakeGh, lane: Lane) -> None:
    """A rerun: the pull request is already merged."""
    serve_landing(gh, lane)
    serve_json(gh, PULL_PATH, merged_pull_request(lane))


@dataclass(frozen=True)
class Landing:
    serve: Callable[[FakeGh, Lane], None]
    repository_reads: int


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(Landing(serve_landing, 1), id="direct-merge-reads-once"),
        pytest.param(Landing(_serve_queued_landing, 0), id="queue-reads-never"),
        pytest.param(Landing(_serve_merged_landing, 0), id="rerun-reads-never"),
    ],
)
def test_a_landing_reads_its_repository_only_for_the_merge_settings(
    case: Landing,
    gh_server: FakeGh,
    lane_with_board: Lane,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(cmd_land_queue, "pause_between_queue_reads", lambda seconds: None)
    case.serve(gh_server, lane_with_board)

    result = run_cli(["land", "12", "--head", lane_with_board.head], capsys)

    assert result.status == 0, result.stderr
    assert f"merged: {lane_with_board.merged}\n" in result.stdout
    assert _BOARD_HINT not in result.stdout + result.stderr
    assert repository_reads(tmp_path) == case.repository_reads
