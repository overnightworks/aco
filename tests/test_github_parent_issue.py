"""The parent of a work item is read from the work item's own issue answer and the parent's own
issue answer, through the response store (`docs/specs/landing-grammar.spec.md`, LAND-102). The
GitHub CLI is the only fake, serving ETags."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_gh import FakeGh, Resource, conditions_of
from github_pages import api_issue, api_issue_url
from rate_limit_fixtures import REST_REFUSAL

from aco import forge, forge_records, github, github_responses
from aco.body import ItemKind

pytestmark = pytest.mark.integration


REPOSITORY = github.repository_id("example/agent-coordination")
FOREIGN = "overnightworks/other-repo"
CHILD = 72
PARENT = 79
PARENT_BODY = "## Next\nCut."


def issue_read(number: int, repository: str = str(REPOSITORY)) -> str:
    return f"repos/{repository}/issues/{number}"


@pytest.fixture(autouse=True)
def _kept_answers(tmp_path: Path) -> Iterator[None]:
    with github_responses.keeping(tmp_path / "kept"):
        yield


def serve_child(gh: FakeGh, **overrides: object) -> None:
    gh.serve(issue_read(CHILD), Resource(json.dumps(api_issue(**overrides)), etag="C1"))


def serve_parent(gh: FakeGh, repository: str = str(REPOSITORY), **overrides: object) -> None:
    row = api_issue(**({"body": PARENT_BODY, "type": {"name": "Container"}} | overrides))
    gh.serve(issue_read(PARENT, repository), Resource(json.dumps(row), etag="P1"))


def parent_url(repository: str = str(REPOSITORY)) -> dict[str, object]:
    return {"parent_issue_url": api_issue_url(repository, PARENT)}


def requested(gh: FakeGh) -> list[str]:
    """The path of every call, in order."""
    return [argument for call in gh.calls() for argument in call if argument.startswith("repos/")]


def test_a_work_item_without_a_parent_costs_the_one_read_of_its_own_answer(
    gh_server: FakeGh,
) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server)

    parent = github.GitHubForge(REPOSITORY).parent_issue(CHILD)

    assert (parent, requested(gh_server)) == (None, [issue_read(CHILD)])


def test_the_parent_read_revalidates_the_answer_the_work_items_own_read_kept(
    gh_server: FakeGh,
) -> None:
    """Spec: LAND-102 -- one stored answer serves both reads."""
    serve_child(gh_server)
    client = github.GitHubForge(REPOSITORY)

    client.item_reference(CHILD)
    client.parent_issue(CHILD)

    assert conditions_of(gh_server.calls()) == [False, True]


@pytest.mark.parametrize(
    ("parent_type", "kind"),
    [
        pytest.param({"name": "Container"}, ItemKind.CONTAINER, id="container-parent"),
        pytest.param(None, None, id="parent-of-no-kind"),
    ],
)
def test_the_parent_is_the_issue_the_work_items_answer_names_with_its_own_body_and_kind(
    gh_server: FakeGh, parent_type: dict[str, str] | None, kind: ItemKind | None
) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, **parent_url())
    serve_parent(gh_server, type=parent_type)

    parent = github.GitHubForge(REPOSITORY).parent_issue(CHILD)

    assert parent == forge_records.ParentIssue(
        forge_records.IssueReference(str(REPOSITORY), PARENT), PARENT_BODY, kind
    )


def test_the_parents_answer_is_the_one_stored_for_a_read_of_the_parent_itself(
    gh_server: FakeGh,
) -> None:
    """Spec: LAND-102 -- the parent's row is the single-issue read, not a read of its own."""
    serve_child(gh_server, **parent_url())
    serve_parent(gh_server)
    client = github.GitHubForge(REPOSITORY)

    client.parent_issue(CHILD)
    client.item_reference(PARENT)

    assert (requested(gh_server)[-2:], conditions_of(gh_server.calls())[-1]) == (
        [issue_read(PARENT)] * 2,
        True,
    )


def test_a_parent_in_another_repository_is_read_there_after_the_one_name_lookup(
    gh_server: FakeGh,
) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, **parent_url(FOREIGN))
    serve_parent(gh_server, FOREIGN)
    gh_server.serve(f"repos/{REPOSITORY}", Resource(json.dumps({"full_name": str(REPOSITORY)})))

    parent = github.GitHubForge(REPOSITORY).parent_issue(CHILD)

    assert (parent, requested(gh_server)) == (
        forge_records.ParentIssue(
            forge_records.IssueReference(FOREIGN, PARENT), PARENT_BODY, ItemKind.CONTAINER
        ),
        [issue_read(CHILD), f"repos/{REPOSITORY}", issue_read(PARENT, FOREIGN)],
    )


def test_a_work_item_that_does_not_exist_has_no_parent(gh_server: FakeGh) -> None:
    """Spec: LAND-102."""
    parent = github.GitHubForge(REPOSITORY).parent_issue(CHILD)

    assert (parent, requested(gh_server)) == (None, [issue_read(CHILD)])


def test_a_parent_url_that_names_no_issue_fails_loud(gh_server: FakeGh) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, parent_issue_url="https://api.github.com/not-an-issue")
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed parent issue url"):
        client.parent_issue(CHILD)


def test_a_parent_the_work_item_names_but_that_does_not_exist_fails_loud(
    gh_server: FakeGh,
) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, **parent_url())
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed parent issue"):
        client.parent_issue(CHILD)


def test_a_parent_answer_whose_body_is_not_text_fails_loud(gh_server: FakeGh) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, **parent_url())
    serve_parent(gh_server, body=5)
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed issue reference"):
        client.parent_issue(CHILD)


@pytest.mark.parametrize(
    ("closing", "status", "error"),
    [
        pytest.param(
            "gh: Server Error (HTTP 502)", "502 Bad Gateway", forge.ForgeTransientError, id="5xx"
        ),
        pytest.param(REST_REFUSAL, "403 Forbidden", forge.ForgeRateLimitedError, id="rate-limited"),
    ],
)
def test_a_refused_read_of_the_parent_is_the_forges_failure_of_that_refusal(
    gh_server: FakeGh, closing: str, status: str, error: type[forge.ForgeError]
) -> None:
    """Spec: LAND-102."""
    serve_child(gh_server, **parent_url())
    gh_server.refuse(issue_read(PARENT), status, closing)
    client = github.GitHubForge(REPOSITORY)

    with pytest.raises(error):
        client.parent_issue(CHILD)
