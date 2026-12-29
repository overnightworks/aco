"""A forge serving one raw issue page: the `gh api` rows `GitHubForge` parses."""

import json
import subprocess
from collections.abc import Callable, Sequence
from urllib.parse import parse_qs, urlencode, urlsplit

from board_fixtures import REPOSITORY
from github_fixtures import LANDING_BRANCH, MERGE_COMMIT_SHA

from aco import forge, github, github_paging
from aco.github import GitHubForge

DEFAULT_PER_PAGE = 30


LISTING_HEADERS = ("Content-Type: application/json; charset=utf-8",)
HEAD_END = "\r\n\r\n"


def head_block(status: str, *headers: str) -> str:
    """What `gh api -i` prints before the body: the status line and `headers`, then a blank line."""
    return "\r\n".join([f"HTTP/2.0 {status}", *headers]) + HEAD_END


def listing_head(*headers: str, next_path: str | None = None) -> str:
    """The head `gh api -i` prints for a listing page: 200, the listing's headers, `headers`, and
    a `Link` to `next_path` when one follows."""
    link = (
        [] if next_path is None else [f'Link: <{github_paging.API_ORIGIN}{next_path}>; rel="next"']
    )
    return head_block("200 OK", *LISTING_HEADERS, *headers, *link)


def listing_answer(arguments: list[str], body: str, *, next_path: str | None = None) -> str:
    """What `gh api` prints for one listing page: with `-i`, the status line and headers (a
    `Link` to `next_path` among them) before `body`, else `body` alone."""
    return body if "-i" not in arguments else listing_head(next_path=next_path) + body


def listing_pages(arguments: list[str], pages: Sequence[Sequence[object]]) -> str:
    """What `gh api` prints for the page the request at `arguments[1]` selects with `page` out of
    `pages`, one JSON row per line, with a `Link` to the next page while one follows."""
    location = urlsplit(arguments[1])
    query = parse_qs(location.query)
    page = int(query.get("page", [1])[0])
    rows: Sequence[object] = pages[page - 1] if page <= len(pages) else []
    following = location._replace(query=urlencode({**query, "page": page + 1}, doseq=True))
    return listing_answer(
        arguments,
        "\n".join(json.dumps(row) for row in rows),
        next_path=following.geturl() if page < len(pages) else None,
    )


def paged_listing(arguments: list[str], rows: Sequence[object]) -> str:
    """What `gh api` prints for the page of `rows` the request selects with `per_page` and
    `page`."""
    per_page = int(parse_qs(urlsplit(arguments[1]).query).get("per_page", [DEFAULT_PER_PAGE])[0])
    return listing_pages(
        arguments, [rows[first : first + per_page] for first in range(0, len(rows), per_page)]
    )


def listing_runner(
    run: Callable[..., str],
) -> Callable[..., str]:
    """`run` answering a listing read as `gh api -i` does: its answer behind a head block."""

    def with_head(arguments: list[str], *rest: object, **keywords: object) -> str:
        return listing_answer(arguments, run(arguments, *rest, **keywords))

    return with_head


def board_issue_page_client(*rows: dict[str, object]) -> github.GitHubForge:

    def answer(arguments: list[str], input_data: bytes | None = None) -> str:
        return paged_listing(arguments, rows)

    return github.GitHubForge(github.repository_id(REPOSITORY), run=answer)


def gh_api_prints(arguments: list[str], answer: object) -> str:
    """What `gh api` prints for REST's `answer`: the answer itself, or what the request's own
    `--jq` filter selects from it."""
    if "--jq" not in arguments:
        return json.dumps(answer)
    return subprocess.run(
        ["jq", "-cr", arguments[arguments.index("--jq") + 1]],
        input=json.dumps(answer),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def rest_board_issue_page_client(*rest_rows: dict[str, object]) -> github.GitHubForge:
    """A forge whose `gh api` answers each request by running the request's own `--jq`
    filter over the given REST issue rows, as `gh` does."""

    def answer(arguments: list[str], input_data: bytes | None = None) -> str:
        return listing_answer(arguments, gh_api_prints(arguments, list(rest_rows)))

    return github.GitHubForge(github.repository_id(REPOSITORY), run=answer)


def raw_board_issue(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "number": 1,
        "title": "Title",
        "labels": [],
        "body": "",
        "createdAt": "2026-08-20T00:00:00Z",
        "updatedAt": "2026-08-20T00:00:00Z",
        "isPullRequest": False,
        "kind": None,
        "parent": None,
        "childrenClosed": None,
        "childrenTotal": None,
        "blockedByCount": 0,
        "openDependents": 0,
        "authorAssociation": "MEMBER",
    }
    base.update(overrides)
    return base


def api_head(**overrides: object) -> dict[str, object]:
    """The head of a pull request as REST carries it: a branch of this repository."""
    owner, _, name = REPOSITORY.partition("/")
    return {
        "ref": LANDING_BRANCH,
        "sha": "a" * 40,
        "repo": {"name": name, "owner": {"login": owner}},
    } | overrides


def api_pull_request(**overrides: object) -> dict[str, object]:
    """One pull request as REST's single-pull-request answer carries it."""
    return {
        "number": 12,
        "title": "feat: land the lane",
        "body": "Work-Item: #72",
        "base": {"ref": "main", "repo": {"default_branch": "main", "full_name": REPOSITORY}},
        "head": api_head(),
        "user": {"login": "ada", "type": "User"},
        "merged_at": "2026-09-05T10:00:00Z",
        "merge_commit_sha": MERGE_COMMIT_SHA,
        "changed_files": 1,
    } | overrides


def api_issue(**overrides: object) -> dict[str, object]:
    """One issue as REST's single-issue answer carries it: open, of no kind, with no parent."""
    row: dict[str, object] = {
        "state": "open",
        "title": "Work item",
        "body": "",
        "author_association": "MEMBER",
        "labels": [],
        "type": None,
    }
    return row | overrides


def filtered_issue_row(**overrides: object) -> dict[str, object]:
    """One issue as the adapter's `--jq` filter selects it from the single-issue read: open, of
    no kind, from a stranger, with no parent, and no pull request."""
    row: dict[str, object] = {
        "state": "open",
        "title": "Work",
        "body": "",
        "author_association": None,
        "labels": [],
        "kind": None,
        "parent": None,
        "is_landing": False,
    }
    return row | overrides


def api_issue_url(repository: str, number: int) -> str:
    """The `parent_issue_url` of an issue row whose parent is `repository`#`number`."""
    return f"https://api.github.com/repos/{repository}/issues/{number}"


def open_issues(numbers: range) -> str:
    """One page of the open-issue listing: a row per number."""
    rows: list[dict[str, object]] = [
        {
            "number": number,
            "title": "T",
            "labels": [],
            "body": "",
            "created_at": "2026-08-20T00:00:00Z",
            "updated_at": "2026-08-20T00:00:00Z",
        }
        for number in numbers
    ]
    return json.dumps(rows)


def relation_node(repository: str, number: int, **fields: object) -> dict[str, object]:
    """One issue GitHub names in a relation: a blocker or a sub-issue of `repository`."""
    return {
        "number": number,
        "state": "OPEN",
        "closedAt": None,
        "title": f"Issue {number}",
        "repository": {"nameWithOwner": repository},
    } | fields


def relation_connection(*nodes: dict[str, object], total: int | None = None) -> dict[str, object]:
    """One complete page of a relation: `total` is the node count unless a test says otherwise."""
    return {
        "totalCount": len(nodes) if total is None else total,
        "pageInfo": {"hasNextPage": False},
        "nodes": list(nodes),
    }


def relations_answer(
    blocked_by: dict[str, object] | None = None, sub_issues: dict[str, object] | None = None
) -> str:
    """What `gh api graphql` prints for a relations read of one number: the connections given,
    an empty page for each other."""
    empty = relation_connection()
    return json.dumps({"n0": {"blockedBy": blocked_by or empty, "subIssues": sub_issues or empty}})


def actions_check(run_id: int, name: str, conclusion: str | None, suite: int) -> dict[str, object]:
    """The check run row an Actions job gives: it belongs to the workflow run of `suite`."""
    return {"id": run_id, "name": name, "conclusion": conclusion, "suite": suite}


def other_app_check(run_id: int, name: str, conclusion: str) -> dict[str, object]:
    """The check run row another app gives: it belongs to no workflow run."""
    return {"id": run_id, "name": name, "conclusion": conclusion, "suite": None}


def workflow_run(
    run_id: int, workflow: int, event: str, suite: int, *, status: str = "completed"
) -> dict[str, object]:
    """The workflow run row GitHub lists for a commit; the workflow is named `workflow-<id>`."""
    return {
        "id": run_id,
        "workflow": workflow,
        "name": f"workflow-{workflow}",
        "event": event,
        "status": status,
        "suite": suite,
    }


def checks_client(
    check_runs: Sequence[dict[str, object]],
    workflow_runs: Sequence[dict[str, object]] | forge.ForgeError | str = (),
) -> GitHubForge:
    """The adapter when GitHub answers `check-runs` with `check_runs` and `actions/runs` with
    `workflow_runs` (rows, a raw body, or an error it raises), page by page as the request's
    `per_page` selects, and any other read as pending."""

    def transport(arguments: list[str], *, input_data: bytes | None = None) -> str:
        path = arguments[1]
        if "check-runs" in path:
            return paged_listing(arguments, check_runs)
        if "actions/runs" in path:
            if isinstance(workflow_runs, forge.ForgeError):
                raise workflow_runs
            if isinstance(workflow_runs, str):
                return listing_answer(arguments, workflow_runs)
            return paged_listing(arguments, workflow_runs)
        return json.dumps({"state": "pending", "total": 0})

    return GitHubForge(github.repository_id(REPOSITORY), run=transport)
