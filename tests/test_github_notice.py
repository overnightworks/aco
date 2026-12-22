"""What `gh` writes to standard error beside a valid answer changes nothing aco reads
(`docs/specs/output.spec.md`, OUT-21): the commands that read a pull request, run through the real
CLI and the real `gh` boundary over the one fake `gh`."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from adoption_world import ADOPTED_BODY, publish_branch_tip
from board_fixtures import REPOSITORY
from check_pull_request_fixtures import (
    WORK_ITEM_PULL_REQUEST_ACCEPTED,
    serve_json,
    serve_work_item_pull_request,
)
from cli_fixtures import (
    ADOPTED_BRANCH,
    ADOPTED_PULL_REQUEST,
    push_lane_branch,
    push_repository_trunk,
    real_git,
    run_cli,
    track_board_config,
)
from fake_gh import NOT_FOUND, FakeGh, Resource
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from github_pages import api_head, api_issue, api_pull_request
from issue_on_github import Revision
from lane_run_entries import seed_landing_claim
from rate_limit_fixtures import REST_REFUSAL
from store_fixtures import claim_intent

from aco import github_calls, github_responses, protocol

pytestmark = pytest.mark.integration


NOTICE = (
    "hint: if you need to wait for this pull request, use this instead of polling:\n"
    "    gh event listen --resource https://github.com/example/agent-coordination/pull/12\n"
)
REPOSITORY_PATH = f"repos/{REPOSITORY}"
ITEM_PATH = f"{REPOSITORY_PATH}/issues/{WORK_ITEM_ISSUE}"
PULL_PATH = f"{REPOSITORY_PATH}/pulls/12"


@pytest.fixture
def noisy_gh(gh_server: FakeGh) -> FakeGh:
    gh_server.add_notice(NOTICE)
    return gh_server


@pytest.fixture
def checkable(noisy_gh: FakeGh, github_clone: Path, bare_remote: Path) -> FakeGh:
    serve_work_item_pull_request(noisy_gh, github_clone, bare_remote)
    return noisy_gh


def test_check_accepts_a_pull_request_while_gh_writes_a_notice(
    checkable: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUT-21."""
    result = run_cli(["check", "12"], capsys)

    assert (result.status, result.stdout) == (0, WORK_ITEM_PULL_REQUEST_ACCEPTED)


def test_a_notice_stays_out_of_every_kept_answer(
    checkable: FakeGh, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Spec: OUT-21 -- every later 304 replays what was kept."""
    results = [run_cli(["check", "12"], capsys) for _ in range(2)]

    assert [(result.status, result.stdout) for result in results] == [
        (0, WORK_ITEM_PULL_REQUEST_ACCEPTED)
    ] * 2
    store = tmp_path / "cache" / "aco" / github_responses.STORE_DIRECTORY
    kept = [
        json.loads(entry.read_text())["output"]
        for entry in store.glob(f"*{github_responses.ENTRY_SUFFIX}")
    ]
    assert kept
    assert [output for output in kept if "hint:" in output] == []


def test_a_notice_changes_no_recorded_outcome(
    checkable: FakeGh, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Spec: OUT-21 -- a repeated check's calls are recorded as the 304s they are."""
    record = tmp_path / "state" / "aco" / github_calls.RECORD_FILE
    run_cli(["check", "12"], capsys)
    first_lines = len(record.read_text().splitlines())

    run_cli(["check", "12"], capsys)

    outcomes = {
        json.loads(line)["outcome"] for line in record.read_text().splitlines()[first_lines:]
    }
    assert outcomes == {github_calls.Outcome.NOT_MODIFIED}


@pytest.mark.parametrize(
    ("status", "closing", "sentence"),
    [
        pytest.param(
            "502 Bad Gateway",
            "gh: Server Error (HTTP 502)",
            "gh: Server Error (HTTP 502)",
            id="server-error-shows-gh-text",
        ),
        pytest.param(
            "403 Forbidden",
            REST_REFUSAL,
            "GitHub's REST rate limit is reached; its reset time could not be read",
            id="rate-limit-keeps-its-sentence",
        ),
    ],
)
def test_a_failing_call_beside_a_notice_is_reported_with_its_error(
    checkable: FakeGh,
    capsys: pytest.CaptureFixture[str],
    status: str,
    closing: str,
    sentence: str,
) -> None:
    """Spec: OUT-21, OUT-13."""
    checkable.refuse(PULL_PATH, status, closing)

    result = run_cli(["check", "12"], capsys)

    assert result.status == 2
    assert sentence in result.stderr


def test_start_adopts_a_pull_request_while_gh_writes_a_notice(
    noisy_gh: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
) -> None:
    """Spec: OUT-21."""
    track_board_config(github_clone, 'dependency_paths = ["uv.lock"]\n')
    push_repository_trunk(github_clone, "origin")
    run_cli(["bootstrap"], capsys).expect_success()
    head = publish_branch_tip(github_clone, "bump x")
    pull_path = f"{REPOSITORY_PATH}/pulls/{ADOPTED_PULL_REQUEST}"
    serve_json(noisy_gh, REPOSITORY_PATH, {"default_branch": "main"})
    serve_json(
        noisy_gh,
        pull_path,
        api_pull_request(
            number=ADOPTED_PULL_REQUEST,
            body="Bump x",
            head=api_head(ref=ADOPTED_BRANCH, sha=head),
            user={"login": "dependabot[bot]", "type": "Bot"},
            merged_at=None,
        ),
    )
    serve_json(noisy_gh, f"{pull_path}/files", [{"filename": "uv.lock", "status": "modified"}])
    issue_path = f"{REPOSITORY_PATH}/issues/{ADOPTED_PULL_REQUEST}"
    pull_issue = api_issue(body="Bump x", pull_request={"url": pull_path})
    serve_json(noisy_gh, issue_path, pull_issue)
    serve_json(noisy_gh, f"PATCH {issue_path}", pull_issue | {"body": ADOPTED_BODY})
    revisions = [Revision(body).node() for body in (ADOPTED_BODY, "Bump x")]
    history = {"n0": {"userContentEdits": {"nodes": revisions}}}
    before_write = {"n0": {"__typename": "PullRequest"}}
    serve_json(noisy_gh, "graphql", {"data": {"repository": history}})
    serve_json(noisy_gh, "timelineItems", {"data": {"repository": before_write}})

    result = run_cli(["start", "--pr", str(ADOPTED_PULL_REQUEST), "--no-item", "deps"], capsys)

    assert result.status == 0, result.stderr
    assert result.stdout.endswith("PR #45 by app/dependabot declares No-Item: deps\n")


@dataclass(frozen=True)
class Lane:
    """A claimed lane whose squash merge already stands on the remote's `main`, for the forge to
    answer the merge call with."""

    base: str
    head: str
    merged: str


@pytest.fixture
def lane(github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> Lane:
    monkeypatch.setenv("ACO_AGENT", "Ada")
    base = real_git(github_clone, "rev-parse", "main").stdout.strip()
    head = push_lane_branch(github_clone, LANDING_BRANCH)
    intent = claim_intent(
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        branch=LANDING_BRANCH,
        agent="Ada",
        claim_id="landing",
        scope=("feature.txt",),
        base=protocol.ObjectId(base),
    )
    seed_landing_claim(github_clone, bare_remote, intent, head, stored_run=True)
    message = f"feat: land the lane (#12)\n\nWork-Item: #{WORK_ITEM_ISSUE}"
    merged = real_git(
        github_clone, "commit-tree", f"{head}^{{tree}}", "-p", base, "-m", message
    ).stdout.strip()
    real_git(github_clone, "push", "-q", "origin", f"{merged}:refs/heads/main")
    return Lane(base, head, merged)


def serve_checks(gh: FakeGh, lane: Lane) -> None:
    """A green check on the lane's head and on the trunk it lands on."""
    check_run = {"id": 1, "name": "ci", "app": {"slug": "ci"}, "status": "completed"}
    check_runs = {"check_runs": [check_run | {"conclusion": "success"}]}
    for sha in (lane.head, lane.base):
        commit_path = f"{REPOSITORY_PATH}/commits/{sha}"
        serve_json(gh, f"{commit_path}/check-runs", check_runs)
        serve_json(gh, f"{commit_path}/status", {"state": "pending", "total_count": 0})
    serve_json(gh, f"{REPOSITORY_PATH}/actions/runs", {"workflow_runs": []})


def serve_landing(gh: FakeGh, lane: Lane) -> None:
    """Everything `aco land 12` asks for, the merge call turning the open pull request into the
    merged one."""
    pull_request = api_pull_request(
        body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
        head=api_head(ref=LANDING_BRANCH, sha=lane.head),
        state="open",
        draft=False,
        mergeable_state="clean",
        merged_at=None,
        merge_commit_sha=None,
    )
    landed = pull_request | {
        "state": "closed",
        "merged_at": "2026-09-05T10:00:00Z",
        "merge_commit_sha": lane.merged,
    }
    settings = {
        "allow_squash_merge": True,
        "allow_merge_commit": False,
        "allow_rebase_merge": False,
    }
    serve_json(gh, REPOSITORY_PATH, {"default_branch": "main"} | settings)
    serve_json(gh, ITEM_PATH, api_issue())
    serve_json(gh, f"{ITEM_PATH}/comments", [])
    serve_json(gh, PULL_PATH, pull_request)
    serve_json(gh, f"{PULL_PATH}/files", [{"filename": "feature.txt", "status": "added"}])
    serve_checks(gh, lane)
    serve_json(gh, f"{REPOSITORY_PATH}/rules/branches/main", [])
    serve_json(gh, f"{REPOSITORY_PATH}/git/refs/heads/{LANDING_BRANCH}", {})
    gh.refuse(f"{REPOSITORY_PATH}/contents/", "404 Not Found", NOT_FOUND)
    empty_config = {"encoding": "base64", "content": ""}
    serve_json(gh, f"{REPOSITORY_PATH}/contents/.aco/board.toml", empty_config)
    merge_answer = json.dumps({"merged": True, "sha": lane.merged})
    merged_pull_request = Resource(json.dumps(landed))
    gh.serve(f"{PULL_PATH}/merge", Resource(merge_answer, then={PULL_PATH: merged_pull_request}))


def test_land_merges_a_pull_request_while_gh_writes_a_notice(
    noisy_gh: FakeGh, capsys: pytest.CaptureFixture[str], lane: Lane
) -> None:
    """Spec: OUT-21."""
    serve_landing(noisy_gh, lane)

    result = run_cli(["land", "12", "--head", lane.head], capsys)

    assert result.status == 0, result.stderr
    assert f"merged: {lane.merged}\n" in result.stdout
