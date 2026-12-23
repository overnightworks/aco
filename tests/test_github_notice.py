"""What `gh` writes to standard error beside a valid answer changes nothing aco reads
(`docs/specs/output.spec.md`, OUT-21): the commands that read a pull request, run through the real
CLI and the real `gh` boundary over the one fake `gh`."""

import json
from pathlib import Path

import pytest
from adoption_world import ADOPTED_BODY, publish_branch_tip
from check_pull_request_fixtures import (
    WORK_ITEM_PULL_REQUEST_ACCEPTED,
    serve_json,
    serve_work_item_pull_request,
)
from cli_fixtures import (
    ADOPTED_BRANCH,
    ADOPTED_PULL_REQUEST,
    push_repository_trunk,
    run_cli,
    track_board_config,
)
from fake_gh import FakeGh
from github_pages import api_head, api_issue, api_pull_request
from issue_on_github import Revision
from landing_over_gh import PULL_PATH, REPOSITORY_PATH, Lane, serve_landing
from landing_over_gh import lane as build_lane
from rate_limit_fixtures import REST_REFUSAL

from aco import github_calls, github_responses

pytestmark = pytest.mark.integration


NOTICE = (
    "hint: if you need to wait for this pull request, use this instead of polling:\n"
    "    gh event listen --resource https://github.com/example/agent-coordination/pull/12\n"
)


@pytest.fixture
def noisy_gh(gh_server: FakeGh) -> FakeGh:
    gh_server.add_notice(NOTICE)
    return gh_server


@pytest.fixture
def checkable(noisy_gh: FakeGh, github_clone: Path, bare_remote: Path) -> FakeGh:
    serve_work_item_pull_request(noisy_gh, github_clone, bare_remote)
    return noisy_gh


def test_check_accepts_a_pull_request_and_keeps_no_answer_with_a_notice(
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
    """Spec: OUT-21 -- a call that exits 0 is recorded as answered, and a repeated check's calls
    as the 304s they are."""
    record = tmp_path / "state" / "aco" / github_calls.RECORD_FILE
    run_cli(["check", "12"], capsys)
    first_lines = len(record.read_text().splitlines())

    run_cli(["check", "12"], capsys)

    outcomes = [json.loads(line)["outcome"] for line in record.read_text().splitlines()]
    # The first run already repeats a read, which GitHub answers with a 304.
    assert set(outcomes[:first_lines]) == {
        github_calls.Outcome.ANSWERED,
        github_calls.Outcome.NOT_MODIFIED,
    }
    assert set(outcomes[first_lines:]) == {github_calls.Outcome.NOT_MODIFIED}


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


@pytest.fixture
def lane(github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> Lane:
    return build_lane(github_clone, bare_remote, monkeypatch)


def test_land_merges_a_pull_request_while_gh_writes_a_notice(
    noisy_gh: FakeGh, capsys: pytest.CaptureFixture[str], lane: Lane
) -> None:
    """Spec: OUT-21."""
    serve_landing(noisy_gh, lane)

    result = run_cli(["land", "12", "--head", lane.head], capsys)

    assert result.status == 0, result.stderr
    assert f"merged: {lane.merged}\n" in result.stdout
