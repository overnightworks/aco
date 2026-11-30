"""A GitHub listing is read one page at a time, exactly the pages the `Link` header of each
answer names, and a page that fails is classified from `gh`'s own closing message behind the
head block `-i` prints."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fake_gh import FakeGh, Resource
from github_pages import head_block, listing_answer, paged_listing
from rate_limit_fixtures import REST_REFUSAL

from aco import forge, github, github_paging

REPOSITORY = github.repository_id("example/agent-coordination")
LISTING = f"repos/{REPOSITORY}/issues?per_page=100"
SUB_ISSUES_PAGE_TWO = f"repos/{REPOSITORY}/issues/79/sub_issues?per_page=100&page=2"
JQ = ".[]"
ROW = "row"
FIRST_SUB_ISSUES = "sub_issues?per_page=100"
SECOND_SUB_ISSUES = "sub_issues?per_page=100&page=2"
RATE_LIMIT = "rate_limit"

FAILED_PAGE_HEADERS = (
    "Content-Type: application/json; charset=utf-8",
    "Content-Security-Policy: default-src 'none'",
    "X-Oauth-Scopes: repo, workflow",
    "X-Ratelimit-Remaining: 3499",
)
REFUSED_BODY = '{"message":"x"}'
SUB_ISSUES = json.dumps(
    [
        {
            "number": 5,
            "repository_url": f"https://api.github.com/repos/{REPOSITORY}",
            "state": "open",
            "title": "T",
        }
    ]
)


def refused_page(status: str, closing: str) -> Resource:
    """A page `gh api -i` refuses: the head and the body on stdout, then its own message."""
    return Resource(
        failure=(head_block(status, *FAILED_PAGE_HEADERS), f"{REFUSED_BODY}\n{closing}")
    )


def first_sub_issue_page(gh: FakeGh) -> None:
    """The first of two pages of sub-issues, each with one."""
    gh.serve(FIRST_SUB_ISSUES, Resource(SUB_ISSUES, next_path=SUB_ISSUES_PAGE_TWO))
    gh.serve(SECOND_SUB_ISSUES, Resource(SUB_ISSUES))


def run_of(answers: list[str], calls: list[list[str]]) -> Callable[[list[str]], str]:
    pending = iter(answers)

    def run(arguments: list[str]) -> str:
        calls.append(arguments)
        return next(pending)

    return run


def test_a_listing_follows_the_next_link_and_stops_at_the_answer_naming_none() -> None:
    calls: list[list[str]] = []
    run = run_of(
        [
            listing_answer(["-i"], "1\n2", next_path=f"{LISTING}&page=2"),
            listing_answer(["-i"], "3", next_path=f"{LISTING}&page=3"),
            listing_answer(["-i"], "4"),
        ],
        calls,
    )

    values = github_paging.read_pages(run, LISTING, JQ, ROW)

    assert values == (1, 2, 3, 4)
    assert calls == [
        ["api", LISTING, "-i", "--jq", JQ],
        ["api", f"{LISTING}&page=2", "-i", "--jq", JQ],
        ["api", f"{LISTING}&page=3", "-i", "--jq", JQ],
    ]


@pytest.mark.parametrize(
    ("rows", "calls"),
    [
        pytest.param(0, 1, id="empty"),
        pytest.param(1, 1, id="one-row"),
        pytest.param(99, 1, id="a-page-short-of-full"),
        pytest.param(100, 2, id="a-full-last-page-is-read-once-more"),
        pytest.param(101, 2, id="a-page-and-a-row"),
        pytest.param(250, 3, id="two-full-pages-and-a-short-last-page"),
    ],
)
def test_a_listing_costs_one_call_per_hundred_rows_and_one_more_when_its_last_page_is_full(
    rows: int, calls: int
) -> None:
    arguments_seen: list[list[str]] = []
    body = [{"number": number} for number in range(rows)]

    def run(arguments: list[str]) -> str:
        arguments_seen.append(arguments)
        return paged_listing(arguments, body)

    values = github_paging.read_pages(run, LISTING, JQ, ROW)

    assert (len(values), len(arguments_seen)) == (rows, calls)


def test_a_full_last_page_that_gained_a_row_after_it_is_read_again_and_the_walk_goes_on() -> None:
    """Spec: RESPONSES-14."""
    kept_page = [str(number) for number in range(100)]
    calls: list[list[str]] = []
    run = run_of(
        [
            listing_answer(["-i"], "\n".join(kept_page)),
            listing_answer(["-i"], "\n".join(kept_page), next_path=f"{LISTING}&page=2"),
            listing_answer(["-i"], "100"),
        ],
        calls,
    )

    values = github_paging.read_pages(run, LISTING, JQ, ROW)

    assert values == tuple(range(101))
    assert [github_paging.UNCACHED_HEADER in call for call in calls] == [False, True, False]


def test_a_listing_page_naming_no_per_page_is_refused_before_it_is_trusted() -> None:
    """Spec: RESPONSES-15."""
    run = run_of([listing_answer(["-i"], "1")], [])

    with pytest.raises(forge.ForgeMalformedResponseError, match="per_page"):
        github_paging.read_pages(run, f"repos/{REPOSITORY}/issues", JQ, ROW)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(
            head_block("200 OK", 'Link: <https://example.org/issues?page=2>; rel="next"') + "1",
            "outside its API",
            id="next-link-outside-the-api",
        ),
        pytest.param(
            head_block("200 OK", 'Link: <http://api.github.com/issues?page=2>; rel="next"') + "1",
            "outside its API",
            id="next-link-without-tls",
        ),
        pytest.param(
            head_block("200 OK", "Link: https://api.github.com/issues?page=2") + "1",
            "malformed Link",
            id="link-without-angle-brackets",
        ),
        pytest.param(
            head_block("200 OK", 'Link: <https://api.github.com/issues?page=2>; rel="next", junk')
            + "1",
            "malformed Link",
            id="link-with-a-trailing-fragment",
        ),
        pytest.param("1\n2", "without a header", id="body-without-a-head"),
        pytest.param("", "without a header", id="empty-answer"),
        pytest.param(
            'HTTP/2.0 200 OK\n{"number":5}', "malformed header block", id="body-in-the-head"
        ),
        pytest.param(
            head_block("200 OK", "Content-Type: application/json", "[1]"),
            "malformed header block",
            id="header-line-without-a-field-name",
        ),
    ],
)
def test_a_listing_fails_loud_on_a_foreign_or_malformed_link_or_a_missing_or_malformed_head(
    answer: str, message: str
) -> None:
    run = run_of([answer], [])

    with pytest.raises(forge.ForgeMalformedResponseError, match=message):
        github_paging.read_pages(run, LISTING, JQ, ROW)


def test_a_listing_with_a_link_naming_no_next_page_ends_there() -> None:
    last = head_block(
        "200 OK", 'Link: <https://api.github.com/repositories/1/issues?page=1>; rel="prev"'
    )
    calls: list[list[str]] = []

    values = github_paging.read_pages(run_of([last + "7"], calls), LISTING, JQ, ROW)

    assert (values, len(calls)) == ((7,), 1)


def sub_issues_of(client: github.GitHubForge) -> object:
    return client.list_children(79)


@pytest.mark.parametrize(
    ("closing", "status", "error"),
    [
        pytest.param(
            "gh: Not Found (HTTP 404)", "404 Not Found", forge.ForgeNotFoundError, id="not-found"
        ),
        pytest.param(
            "gh: Resource not accessible by integration (HTTP 403)",
            "403 Forbidden",
            forge.ForgePermissionDeniedError,
            id="permission-refused",
        ),
        pytest.param(
            "gh: Server Error (HTTP 502)",
            "502 Bad Gateway",
            forge.ForgeTransientError,
            id="server-error",
        ),
    ],
)
def test_a_failed_page_is_refused_in_the_message_gh_prints_without_the_head_block(
    closing: str, status: str, error: type[forge.ForgeError], gh_server: FakeGh
) -> None:
    first_sub_issue_page(gh_server)
    gh_server.serve(SECOND_SUB_ISSUES, refused_page(status, closing))
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(error) as refusal:
        sub_issues_of(client)

    assert str(refusal.value) == f"{REFUSED_BODY}\n{closing}"


def test_a_rate_limit_on_the_second_page_is_transient_and_names_its_reset(
    gh_server: FakeGh,
) -> None:
    reset = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=30)
    first_sub_issue_page(gh_server)
    gh_server.serve(SECOND_SUB_ISSUES, refused_page("403 Forbidden", REST_REFUSAL))
    reset_answer = {"resources": {"core": {"reset": int(reset.timestamp())}}}
    gh_server.serve(RATE_LIMIT, Resource(json.dumps(reset_answer)))
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeRateLimitedError) as refusal:
        sub_issues_of(client)

    assert refusal.value.resets_at == reset
    assert (len(gh_server.calls_to("sub_issues?per_page=100&page=2")), client.requests) == (1, 3)


def test_an_empty_listing_costs_one_call(gh_server: FakeGh) -> None:
    gh_server.serve(FIRST_SUB_ISSUES, Resource())
    client = github.GitHubForge(REPOSITORY)

    children = client.list_children(79)

    assert (children, len(gh_server.calls())) == ((), 1)


def test_every_page_of_a_listing_counts_as_one_request(gh_server: FakeGh) -> None:
    first_sub_issue_page(gh_server)
    client = github.GitHubForge(REPOSITORY)

    children = client.list_children(79)

    assert (len(children), client.requests, len(gh_server.calls())) == (2, 2, 2)


def test_the_branch_rules_read_still_reads_a_plan_without_rulesets_as_no_rule(
    gh_server: FakeGh,
) -> None:
    message = "Upgrade to GitHub Pro or make this repository public to enable this feature."
    gh_server.serve(
        "rules/branches/main?per_page=100",
        Resource(
            failure=(
                head_block("403 Forbidden", *FAILED_PAGE_HEADERS),
                f"{json.dumps({'message': message})}\ngh: {message} (HTTP 403)",
            )
        ),
    )
    client = github.GitHubForge(REPOSITORY)

    rules = client.merge_rules("main")

    assert rules.merge_methods == ()
