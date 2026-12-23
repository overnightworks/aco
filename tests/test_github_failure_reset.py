"""A call GitHub refuses under a rate limit names the reset its own response states, and no
further call reads one. The GitHub CLI is the only fake: a `gh` on `PATH` that refuses every call
with the head the test chose and would answer a read of the rate limit with another time."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fake_gh import FakeGh, Resource
from rate_limit_fixtures import GRAPHQL_REFUSAL, REST_REFUSAL, SECONDARY_REFUSAL

from aco import forge, github, github_probe

pytestmark = pytest.mark.imports_adapter


REPOSITORY = github.repository_id("example/agent-coordination")
SEARCH = ["gh", "api", "search/issues"]
PATCH = ["gh", "api", "--method", "PATCH", f"repos/{REPOSITORY}/issues/7", "--input", "-"]


def refusing_gh(gh: FakeGh, refusal: str, *headers: str) -> None:
    """Every call of `gh` is refused with `refusal` behind a head of `headers`."""
    gh.refuse("", "403 Forbidden", refusal, *headers)


def reset_in(delta: timedelta) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) + delta


def reset_header(moment: datetime) -> str:
    return f"X-RateLimit-Reset: {int(moment.timestamp())}"


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def merge_settings(client: github.GitHubForge) -> object:
    return client.allowed_merge_methods()


def merge_queue(client: github.GitHubForge) -> object:
    return client.merge_queue_state(7)


def search(_client: github.GitHubForge) -> object:
    return github.bounded_command(SEARCH, purpose="the ruling search")


@pytest.mark.parametrize(
    ("limit", "refusal", "refused_call"),
    [
        pytest.param("REST", REST_REFUSAL, merge_settings, id="rest"),
        pytest.param("GraphQL", GRAPHQL_REFUSAL, merge_queue, id="graphql"),
        pytest.param("search", REST_REFUSAL, search, id="search"),
    ],
)
def test_a_refusal_names_the_reset_of_its_own_response_and_reads_no_other(
    gh_server: FakeGh,
    limit: str,
    refusal: str,
    refused_call: Callable[[github.GitHubForge], object],
) -> None:
    """Spec: OUT-14 -- the reset is the refused response's own `X-RateLimit-Reset`; the call
    that was refused is the only one made, though a read of the rate limit would answer
    another time."""
    reset = reset_in(timedelta(minutes=30))
    later = int(reset_in(timedelta(minutes=60)).timestamp())
    refusing_gh(gh_server, refusal, reset_header(reset))
    gh_server.serve("rate_limit", Resource(json.dumps({"resources": {"core": {"reset": later}}})))
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeRateLimitedError) as caught:
        refused_call(client)

    sentence = f"GitHub's {limit} rate limit is reached; it resets at {iso(reset)}"
    assert (str(caught.value), caught.value.resets_at, len(gh_server.calls())) == (
        sentence,
        reset,
        1,
    )


def test_a_refused_write_names_the_reset_of_its_own_response(gh_server: FakeGh) -> None:
    """Spec: OUT-14 -- a write's refusal carries the head too, though it never asked for it."""
    reset = reset_in(timedelta(minutes=20))
    refusing_gh(gh_server, REST_REFUSAL, reset_header(reset))

    with pytest.raises(forge.ForgeRateLimitedError) as caught:
        github.bounded_command(PATCH, purpose="a body write", input_data=b"{}")

    assert (caught.value.resets_at, len(gh_server.calls())) == (reset, 1)


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param([], id="absent"),
        pytest.param(["X-RateLimit-Reset: soon"], id="malformed"),
        pytest.param([reset_header(reset_in(timedelta(hours=3)))], id="more-than-two-hours-ahead"),
    ],
)
def test_a_refusal_whose_response_names_no_usable_reset_says_so_and_reads_none(
    gh_server: FakeGh, headers: list[str]
) -> None:
    """Spec: OUT-14."""
    refusing_gh(gh_server, REST_REFUSAL, *headers)
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeRateLimitedError) as caught:
        client.allowed_merge_methods()

    sentence = "GitHub's REST rate limit is reached; its reset time could not be read"
    assert (str(caught.value), caught.value.resets_at, len(gh_server.calls())) == (
        sentence,
        None,
        1,
    )


def test_a_secondary_limit_names_no_reset(gh_server: FakeGh) -> None:
    """Spec: OUT-13 -- a secondary limit names no reset."""
    refusing_gh(gh_server, SECONDARY_REFUSAL, reset_header(reset_in(timedelta(hours=1))))
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeRateLimitedError) as caught:
        client.allowed_merge_methods()

    sentence = "GitHub's secondary rate limit is reached; try again in a minute"
    assert (str(caught.value), len(gh_server.calls())) == (sentence, 1)


def test_the_conditional_probe_names_the_reset_of_its_own_response(gh_server: FakeGh) -> None:
    """Spec: WAIT-22 -- the probe's rate limit carries the reset of its own response."""
    reset = reset_in(timedelta(minutes=30))
    refusing_gh(gh_server, REST_REFUSAL, reset_header(reset))
    probe = github_probe.GitHubBoardProbe(github.response_command)
    target = forge.ProbeTarget(str(REPOSITORY))

    with pytest.raises(forge.ForgeRateLimitedError) as caught:
        probe.changed_since(target, None)

    assert (caught.value.resets_at, len(gh_server.calls())) == (reset, 1)
