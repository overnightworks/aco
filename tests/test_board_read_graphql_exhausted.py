"""With every GraphQL call refused, a board whose listing counts no blocker and no child, `aco
check -` and `aco check <pull request>` whose work item has no same-repository parent (No-Item
included) still answer; a board with a relation to read, `aco check <issue>` and `aco check <pull
request>` of a work item under a same-repository container, whose parent's children policy reads
over GraphQL, refuse with the rate-limit sentence, exit 2. The GitHub CLI is the only fake."""

import json
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, complete_contract
from check_pull_request_fixtures import LANE_BRANCH, LANE_CLAIM
from cli_fixtures import freeze_cli_now, run_cli
from fake_gh import FakeGh, Resource
from github_pages import api_head, api_pull_request
from rate_limit_fixtures import GRAPHQL_REFUSAL
from store_fixtures import publish_claims_from_a_second_clone

pytestmark = pytest.mark.integration


ITEM = 90
ISSUES = f"repos/{REPOSITORY}/issues"
PULLS = f"repos/{REPOSITORY}/pulls"
DECLARING_MERGE = {
    "number": 140,
    "title": "Lands it",
    "body": f"Work-Item: #{ITEM}\n\nCloses #{ITEM}",
    "pull_request": {"merged_at": "2026-08-20T12:00:00Z"},
}
OPEN_ITEM: dict[str, object] = {
    "number": ITEM,
    "title": "Landed but open",
    "body": complete_contract("Close it."),
    "labels": [],
    "created_at": "2026-08-01T00:00:00Z",
    "updated_at": "2026-08-20T00:00:00Z",
    "author_association": "MEMBER",
}
LANE_BODY = "No-Item: docs\n\nTidy the README."
CHECKED_PULL_REQUEST = api_pull_request(
    body=LANE_BODY,
    head=api_head(ref=LANE_BRANCH),
    merged_at=None,
    merge_commit_sha="b" * 40,
    changed_files=1,
)


def serve_rest(gh: FakeGh, rest: dict[str, object]) -> None:
    """Each REST route of `rest` answers its JSON through the request's own `--jq` filter, and
    every GraphQL call and every `gh pr` call is refused with the recorded rate-limit text."""
    gh.serve("graphql", Resource(failure=("", GRAPHQL_REFUSAL)))
    gh.serve("pr ", Resource(failure=("", GRAPHQL_REFUSAL)))
    for route, answer in rest.items():
        gh.serve(route, Resource(json.dumps(answer)))


def refused_calls(gh: FakeGh) -> list[list[str]]:
    return [call for call in gh.calls() if call[0] == "pr" or "graphql" in call]


@pytest.fixture(autouse=True)
def _freeze_clock(monkeypatch: pytest.MonkeyPatch, github_world: Path) -> None:
    freeze_cli_now(monkeypatch)


def test_a_board_read_with_a_recovery_candidate_succeeds_while_graphql_is_refused(
    gh_server: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    """BOARD-77."""
    serve_rest(
        gh_server,
        {
            f"{ISSUES}?state=open": [OPEN_ITEM],
            f"{ISSUES}?state=closed": [DECLARING_MERGE],
            f"{PULLS}?state=open": [],
            f"{ISSUES}/{ITEM}/events": [{"event": "closed", "created_at": "2026-08-20T12:00:01Z"}],
        },
    )

    result = run_cli(["board", "--json"], capsys)

    payload = json.loads(result.stdout)
    assert (
        result.status,
        [row["number"] for row in payload["recovery"]],
        refused_calls(gh_server),
    ) == (0, [ITEM], [])


def test_a_pull_request_check_succeeds_while_graphql_is_refused(
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    publish_claims_from_a_second_clone(github_clone, bare_remote, (LANE_CLAIM,))
    landing_issue: dict[str, object] = {
        "state": "open",
        "title": "Tidy",
        "body": LANE_BODY,
        "labels": [],
        "pull_request": {},
    }
    serve_rest(
        gh_server,
        {
            f"repos/{REPOSITORY}": {"default_branch": "main"},
            f"{ISSUES}/12": landing_issue,
            f"{PULLS}/12": CHECKED_PULL_REQUEST,
            f"{PULLS}/12/files": [{"filename": "README.md", "status": "modified"}],
        },
    )

    result = run_cli(["check", "12"], capsys)

    assert (result.status, result.stdout, refused_calls(gh_server)) == (
        0,
        "PR #12 by ada declares No-Item: docs\n",
        [],
    )


BLOCKED_ITEM = OPEN_ITEM | {
    "number": 91,
    "title": "Blocked",
    "state": "open",
    "issue_dependencies_summary": {"total_blocked_by": 1},
}
RATE_LIMIT_SENTENCE = (
    "ERROR: GitHub's GraphQL rate limit is reached; its reset time could not be read"
)


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["board", "--json"], id="a-board-with-a-blocked-item"),
        pytest.param(["check", "91"], id="a-check-of-the-blocked-issue"),
    ],
)
def test_a_read_of_a_relation_refuses_with_the_rate_limit_sentence_while_graphql_is_refused(
    gh_server: FakeGh, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    """BOARD-77."""
    serve_rest(
        gh_server,
        {
            f"{ISSUES}?state=open": [BLOCKED_ITEM],
            f"{ISSUES}?state=closed": [],
            f"{PULLS}?state=open": [],
            f"{ISSUES}/91": BLOCKED_ITEM,
        },
    )

    result = run_cli(command, capsys)

    assert (result.status, result.stderr.strip().splitlines()[-1]) == (2, RATE_LIMIT_SENTENCE)
