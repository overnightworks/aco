"""What a failed `gh` call means: a rate limit apart from a permission refusal, a missing
subject and a server failure, and the reset time GitHub names for a limit."""

from datetime import UTC, datetime

import pytest
from fake_gh import CUT_SHORT
from github_pages import head_block
from rate_limit_fixtures import GRAPHQL_REFUSAL, REST_REFUSAL, SECONDARY_REFUSAL

from aco import forge, github_failure
from aco.github_failure import Quota

pytestmark = pytest.mark.imports_adapter


NOW = int(datetime.now(UTC).timestamp())
A_MINUTE_AGO = NOW - 60
AN_HOUR_AHEAD = NOW + 3600
THREE_HOURS_AHEAD = NOW + 3 * 3600
REST_429 = REST_REFUSAL.replace("(HTTP 403)", "(HTTP 429)")
SECONDARY_429 = SECONDARY_REFUSAL.replace("(HTTP 403)", "(HTTP 429)")
PHRASE_IN_BODY = '{"body":"gh: API rate limit already exceeded for user ID 1."}'
GRAPHQL_REACHED = "GitHub's GraphQL rate limit is reached; its reset time could not be read"
REST_REACHED = "GitHub's REST rate limit is reached; its reset time could not be read"
SEARCH_REACHED = "GitHub's search rate limit is reached; its reset time could not be read"
SECONDARY_REACHED = "GitHub's secondary rate limit is reached; try again in a minute"


def classified(text: str, quota: Quota = Quota.CORE) -> forge.ForgeError:
    return github_failure.nonzero_exit_failure(text, 1, "a test call", quota=quota)


@pytest.mark.parametrize(
    ("text", "requested", "sentence"),
    [
        pytest.param(GRAPHQL_REFUSAL, Quota.GRAPHQL, GRAPHQL_REACHED, id="recorded-graphql"),
        pytest.param(GRAPHQL_REFUSAL, Quota.CORE, REST_REACHED, id="the-requests-own-limit"),
        pytest.param(REST_REFUSAL, Quota.CORE, REST_REACHED, id="rest-403"),
        pytest.param(REST_429, Quota.CORE, REST_REACHED, id="rest-429"),
        pytest.param(REST_REFUSAL, Quota.SEARCH, SEARCH_REACHED, id="search-403"),
        pytest.param(REST_429, Quota.GRAPHQL, GRAPHQL_REACHED, id="rest-429-graphql"),
        pytest.param(SECONDARY_REFUSAL, Quota.GRAPHQL, SECONDARY_REACHED, id="secondary-403"),
        pytest.param(SECONDARY_429, Quota.CORE, SECONDARY_REACHED, id="secondary-429"),
        pytest.param(
            "gh: Too Many Requests (HTTP 429)", Quota.CORE, SECONDARY_REACHED, id="bare-429"
        ),
        pytest.param(
            "gh: Too Many Requests (HTTP 429)",
            Quota.GRAPHQL,
            SECONDARY_REACHED,
            id="bare-429-graphql",
        ),
    ],
)
def test_a_rate_limit_is_a_transient_error_naming_the_limit_and_no_reset(
    text: str, requested: Quota, sentence: str
) -> None:
    """Spec: OUT-13, OUT-12 -- gh's closing message or an HTTP 429 marks a rate limit; it is
    secondary when gh says so or when only a 429 is known, else the request's own limit."""
    error = classified(text, requested)

    assert isinstance(error, forge.ForgeRateLimitedError)
    assert (str(error), error.resets_at) == (sentence, None)
    assert isinstance(error, forge.ForgeTransientError)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "gh: Resource not accessible by integration (HTTP 403)",
            forge.ForgePermissionDeniedError,
            id="permission-integration",
        ),
        pytest.param(
            "gh: Upgrade to GitHub Pro or make this repository public (HTTP 403)",
            forge.ForgePermissionDeniedError,
            id="permission-plan",
        ),
        pytest.param(
            f"{PHRASE_IN_BODY}gh: Not Found (HTTP 404)",
            forge.ForgeNotFoundError,
            id="phrase-in-json-then-404",
        ),
        pytest.param(
            f"{PHRASE_IN_BODY}gh: Bad Gateway (HTTP 502)",
            forge.ForgeTransientError,
            id="phrase-in-json-then-502",
        ),
        pytest.param(
            '{"message":"gh: API rate limit exceeded for user ID 1."}\n'
            "gh: Resource not accessible by integration (HTTP 403)",
            forge.ForgePermissionDeniedError,
            id="phrase-in-json-then-403",
        ),
        pytest.param(PHRASE_IN_BODY, forge.ForgeError, id="phrase-in-json"),
        pytest.param(
            '{"errors":[{"message":"gh: You have exceeded a secondary rate limit"}]}',
            forge.ForgeError,
            id="whole-gh-message-quoted-in-json",
        ),
        pytest.param(
            "gh: API rate limit exceeded for user ID 1.\ndiff --git a/f b/f",
            forge.ForgeError,
            id="phrase-then-a-line-break",
        ),
        pytest.param("gh: the secondary rate limit", forge.ForgeError, id="other-words"),
        pytest.param("", forge.ForgeError, id="no-output"),
    ],
)
def test_text_that_is_not_gh_closing_a_rate_limit_keeps_its_type(
    text: str, expected: type[forge.ForgeError]
) -> None:
    """Spec: OUT-13 -- a body, a diff, a JSON answer or a 403 that names no rate limit is
    never read as one."""
    error = classified(text)

    assert type(error) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("unexpected end of JSON input", forge.ForgeTransientError, id="bare"),
        pytest.param("unexpected end of file", forge.ForgeError, id="other-words"),
    ],
)
def test_an_answer_cut_short_is_transient_and_similar_text_keeps_its_type(
    text: str, expected: type[forge.ForgeError]
) -> None:
    """Spec: WAIT-29 -- gh's `unexpected end of JSON input` is a failed call a retry may cure."""
    error = classified(text)

    assert type(error) is expected


def head_naming(reset: str) -> str:
    """The head `gh api -i` prints before a refusal that names `reset` as the limit's reset."""
    return head_block("403 Forbidden", f"X-RateLimit-Reset: {reset}")


@pytest.mark.parametrize(
    ("reset", "expected"),
    [
        pytest.param(AN_HOUR_AHEAD, datetime.fromtimestamp(AN_HOUR_AHEAD, UTC), id="epoch"),
        pytest.param(A_MINUTE_AGO, datetime.fromtimestamp(A_MINUTE_AGO, UTC), id="past"),
        pytest.param("soon", None, id="malformed"),
        pytest.param("", None, id="empty"),
        pytest.param("-5", None, id="negative"),
        pytest.param("1795118883.5", None, id="fractional"),
        pytest.param("99999999999999999999", None, id="out-of-range"),
        pytest.param(THREE_HOURS_AHEAD, None, id="more-than-two-hours-ahead"),
    ],
)
def test_a_primary_limits_reset_is_the_epoch_time_of_the_refused_responses_head(
    reset: str | int, expected: datetime | None
) -> None:
    """Spec: OUT-14 -- a malformed or implausible reset leaves the reset unknown; one already
    past is kept."""
    error = classified(head_naming(str(reset)) + REST_REFUSAL)

    assert isinstance(error, forge.ForgeRateLimitedError)
    assert error.resets_at == expected


def test_a_refusal_whose_head_names_no_reset_leaves_it_unknown() -> None:
    """Spec: OUT-14."""
    error = classified(head_block("403 Forbidden", "X-RateLimit-Remaining: 0") + REST_REFUSAL)

    assert isinstance(error, forge.ForgeRateLimitedError)
    assert error.resets_at is None


def test_a_secondary_limit_names_no_reset_whatever_its_head_says() -> None:
    """Spec: OUT-13 -- a secondary limit has no reset time."""
    error = classified(head_naming(str(AN_HOUR_AHEAD)) + SECONDARY_REFUSAL)

    assert isinstance(error, forge.ForgeRateLimitedError)
    assert (str(error), error.resets_at) == (SECONDARY_REACHED, None)


@pytest.mark.parametrize(
    ("command", "quota"),
    [
        pytest.param(["gh", "api", "graphql", "-f", "query={x}"], Quota.GRAPHQL, id="graphql"),
        pytest.param(["gh", "repo", "view", "--json", "nameWithOwner"], Quota.GRAPHQL, id="view"),
        pytest.param(["gh", "api", "search/issues?q=x"], Quota.SEARCH, id="search"),
        pytest.param(["gh", "api", "-i", "search/issues", "--jq", "."], Quota.SEARCH, id="paged"),
        pytest.param(["gh", "api", "repos/o/r/issues/1"], Quota.CORE, id="core"),
    ],
)
def test_the_quota_a_call_spends_is_read_from_its_command_line(
    command: list[str], quota: Quota
) -> None:
    assert github_failure.quota_of(command) is quota


@pytest.mark.parametrize(
    ("status_line", "text", "expected", "sentence"),
    [
        pytest.param(
            "502 Bad Gateway",
            CUT_SHORT,
            forge.ForgeTransientError,
            f"GitHub answered HTTP 502: {CUT_SHORT}",
            id="a-status-gh-leaves-out-is-named",
        ),
        pytest.param(
            "422 Unprocessable Entity",
            CUT_SHORT,
            forge.ForgeTransientError,
            f"GitHub answered HTTP 422: {CUT_SHORT}",
            id="a-client-error-status-is-named",
        ),
        pytest.param(
            "500 Internal Server Error",
            "",
            forge.ForgeError,
            "GitHub answered HTTP 500: a test call failed with exit 1",
            id="a-call-with-no-text-names-the-status",
        ),
        pytest.param(
            "502 Bad Gateway",
            "gh: Server Error (HTTP 502)",
            forge.ForgeTransientError,
            "gh: Server Error (HTTP 502)",
            id="a-status-gh-names-is-not-repeated",
        ),
        pytest.param(
            "200 OK",
            "gh: Could not resolve to a Repository",
            forge.ForgeError,
            "gh: Could not resolve to a Repository",
            id="an-answer-without-an-error-status-is-as-gh-words-it",
        ),
    ],
)
def test_a_failed_call_names_an_error_status_its_text_leaves_out(
    status_line: str, text: str, expected: type[forge.ForgeError], sentence: str
) -> None:
    """Spec: OUT-23 -- the type is read from the text as gh words it."""
    error = classified(head_block(status_line) + text)

    assert (type(error), str(error)) == (expected, sentence)
