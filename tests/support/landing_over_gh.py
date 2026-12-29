"""A claimed lane whose squash merge already stands on the remote's `main`, the forge's answers
`aco land` and a merged release ask for over the one fake `gh`, those of a checked write of a pull
request's body, and the record of the calls such a run started. Beside them the fixtures of a lane
ready to land over the fake forge, with and without the stored run of its claim."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from check_pull_request_fixtures import serve_json
from cli_fixtures import push_lane_branch, real_git
from fake_gh import NOT_FOUND, FakeGh, Resource
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE, LaneLandingWorld, landed_world
from github_pages import (
    api_head,
    api_issue,
    api_pull_request,
    relation_connection,
    relation_node,
    relations_answer,
)
from issue_on_github import Revision
from landing_world_parts import merge_on_the_forge
from lane_run_entries import seed_landing_claim
from store_fixtures import claim_intent

from aco import github_calls, protocol
from aco.board_config import MergeMethod

REPOSITORY_PATH = f"repos/{REPOSITORY}"
ITEM_PATH = f"{REPOSITORY_PATH}/issues/{WORK_ITEM_ISSUE}"
PULL_PATH = f"{REPOSITORY_PATH}/pulls/12"
_FOREIGN_REPOSITORY = "example/other-repository"
_BLOCKED_ISSUE = 90


@dataclass(frozen=True)
class Lane:
    """A claimed lane whose squash merge already stands on the remote's `main`, for the forge to
    answer the merge call with."""

    base: str
    head: str
    merged: str


def lane(clone: Path, remote: Path, monkeypatch: pytest.MonkeyPatch) -> Lane:
    monkeypatch.setenv("ACO_AGENT", "Ada")
    base = real_git(clone, "rev-parse", "main").stdout.strip()
    head = push_lane_branch(clone, LANDING_BRANCH)
    intent = claim_intent(
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        branch=LANDING_BRANCH,
        agent="Ada",
        claim_id="landing",
        scope=("feature.txt",),
        base=protocol.ObjectId(base),
    )
    seed_landing_claim(clone, remote, intent, head, stored_run=True)
    message = f"feat: land the lane (#12)\n\nWork-Item: #{WORK_ITEM_ISSUE}"
    merged = merge_on_the_forge(remote, "main", LANDING_BRANCH, message, MergeMethod.SQUASH)
    return Lane(base, head, merged)


@pytest.fixture
def landing(
    github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> LaneLandingWorld:
    return landed_world(github_clone, bare_remote, monkeypatch).landing


@pytest.fixture
def landing_without_runs(
    github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> LaneLandingWorld:
    return landed_world(github_clone, bare_remote, monkeypatch, stored_run=False).landing


def serve_checks(gh: FakeGh, lane: Lane) -> None:
    """A green check on the lane's head and on the trunk it lands on."""
    check_run = {"id": 1, "name": "ci", "app": {"slug": "ci"}, "status": "completed"}
    check_runs = {"check_runs": [check_run | {"conclusion": "success"}]}
    for sha in (lane.head, lane.base):
        commit_path = f"{REPOSITORY_PATH}/commits/{sha}"
        serve_json(gh, f"{commit_path}/check-runs", check_runs)
        serve_json(gh, f"{commit_path}/status", {"state": "pending", "total_count": 0})
    serve_json(gh, f"{REPOSITORY_PATH}/actions/runs", {"workflow_runs": []})


def open_pull_request(lane: Lane) -> dict[str, object]:
    """Pull request #12 of the lane, open and ready to merge."""
    return api_pull_request(
        body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
        head=api_head(ref=LANDING_BRANCH, sha=lane.head),
        state="open",
        draft=False,
        mergeable_state="clean",
        merged_at=None,
        merge_commit_sha=None,
    )


def merged_pull_request(lane: Lane) -> dict[str, object]:
    return open_pull_request(lane) | {
        "state": "closed",
        "merged_at": "2026-09-05T10:00:00Z",
        "merge_commit_sha": lane.merged,
    }


def serve_landing(gh: FakeGh, lane: Lane) -> None:
    """Everything `aco land 12` asks for, the merge call turning the open pull request into the
    merged one."""
    settings = {
        "allow_squash_merge": True,
        "allow_merge_commit": False,
        "allow_rebase_merge": False,
    }
    repository = {"default_branch": "main", "full_name": REPOSITORY}
    serve_json(gh, REPOSITORY_PATH, repository | settings)
    serve_json(gh, ITEM_PATH, api_issue())
    serve_json(gh, f"{ITEM_PATH}/comments", [])
    serve_json(gh, PULL_PATH, open_pull_request(lane))
    serve_json(gh, f"{PULL_PATH}/files", [{"filename": "feature.txt", "status": "added"}])
    serve_checks(gh, lane)
    serve_json(gh, f"{REPOSITORY_PATH}/rules/branches/main", [])
    serve_json(gh, f"{REPOSITORY_PATH}/git/refs/heads/{LANDING_BRANCH}", {})
    gh.refuse(f"{REPOSITORY_PATH}/contents/", "404 Not Found", NOT_FOUND)
    empty_config = {"encoding": "base64", "content": ""}
    serve_json(gh, f"{REPOSITORY_PATH}/contents/.aco/board.toml", empty_config)
    merge_answer = json.dumps({"merged": True, "sha": lane.merged})
    landed = Resource(json.dumps(merged_pull_request(lane)))
    gh.serve(f"{PULL_PATH}/merge", Resource(merge_answer, then={PULL_PATH: landed}))


def serve_checked_body_write(
    gh: FakeGh, issue_path: str, patch_answer: object, *, before: str, after: str
) -> None:
    """A write of a pull request's body from `before` to `after`, and the two reads that check it:
    the answer to the `PATCH`, and the edit history that lists both revisions."""
    serve_json(gh, f"PATCH {issue_path}", patch_answer)
    before_write = {"n0": {"__typename": "PullRequest"}}
    serve_json(gh, "timelineItems", {"data": {"repository": before_write}})
    revisions = [Revision(body).node() for body in (after, before)]
    history = {"n0": {"userContentEdits": {"nodes": revisions}}}
    serve_json(gh, "graphql", {"data": {"repository": history}})


def serve_board_with_a_foreign_blocker(gh: FakeGh) -> None:
    """The open board a release reports from: one item blocked by an issue of another
    repository, so an answer names a repository the run has to judge."""
    blocked: dict[str, object] = {
        "number": _BLOCKED_ISSUE,
        "title": "Blocked",
        "labels": [],
        "body": "",
        "created_at": "2026-08-20T00:00:00Z",
        "updated_at": "2026-08-20T00:00:00Z",
        "type": None,
        "issue_dependencies_summary": {"total_blocked_by": 1, "blocking": 0},
    }
    serve_json(gh, f"{REPOSITORY_PATH}/issues?state=open", [blocked])
    serve_json(gh, f"{REPOSITORY_PATH}/issues?state=closed", [])
    serve_json(gh, f"{REPOSITORY_PATH}/pulls?state=open", [])
    blockers = relation_connection(relation_node(_FOREIGN_REPOSITORY, 7))
    relations = json.loads(relations_answer(blocked_by=blockers))
    serve_json(gh, "blockedBy", {"data": {"repository": relations}})


def repository_reads(tmp_path: Path) -> int:
    """How many calls of the record read the repository's own answer."""
    record = tmp_path / "state" / "aco" / github_calls.RECORD_FILE
    lines = [json.loads(line) for line in record.read_text().splitlines()]
    return sum((line["method"], line["url_template"]) == ("GET", "repos/{}") for line in lines)
