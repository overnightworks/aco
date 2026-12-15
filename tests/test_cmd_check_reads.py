"""What `aco check` asks GitHub for a Work-Item pull request whose item has no parent: no read of a
parent, the work item's own answer asked for again with its ETag, and every call of a repeated
check answered 304 (`docs/specs/landing-grammar.spec.md`, LAND-102). The GitHub CLI is the only
fake, serving ETags."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from check_pull_request_fixtures import ITEM_CLAIM
from cli_fixtures import CliRun, run_cli
from fake_gh import FakeGh, Resource
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from github_pages import api_head, api_issue, api_pull_request
from store_fixtures import publish_claims_from_a_second_clone

pytestmark = pytest.mark.integration


ISSUES = f"repos/{REPOSITORY}/issues"
PULLS = f"repos/{REPOSITORY}/pulls"
ACCEPTED = f"PR #12 by ada declares Work-Item: {REPOSITORY}#{WORK_ITEM_ISSUE}\n"


@dataclass(frozen=True)
class Check:
    run: CliRun
    calls: list[list[str]]


def revalidating(calls: list[list[str]]) -> list[bool]:
    """Whether each call asked with the ETag of a kept answer."""
    return [any(argument.startswith("If-None-Match: ") for argument in call) for call in calls]


def serve(gh: FakeGh, path: str, answer: object) -> None:
    gh.serve(path, Resource(json.dumps(answer), etag=f"E-{path}"))


@pytest.fixture
def two_checks(
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> tuple[Check, Check]:
    """`aco check 12` run twice over the same forge: a Work-Item pull request whose item has no
    parent."""
    publish_claims_from_a_second_clone(github_clone, bare_remote, (ITEM_CLAIM,))
    serve(gh_server, f"repos/{REPOSITORY}", {"default_branch": "main"})
    serve(gh_server, f"{ISSUES}/{WORK_ITEM_ISSUE}", api_issue())
    serve(
        gh_server,
        f"{PULLS}/12",
        api_pull_request(
            body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
            head=api_head(ref=LANDING_BRANCH),
            merged_at=None,
        ),
    )
    serve(gh_server, f"{PULLS}/12/files", [{"filename": "README.md", "status": "modified"}])
    first = run_cli(["check", "12"], capsys)
    first_calls = gh_server.calls()
    second = run_cli(["check", "12"], capsys)
    return Check(first, first_calls), Check(second, gh_server.calls()[len(first_calls) :])


def test_a_repeated_check_prints_the_same(two_checks: tuple[Check, Check]) -> None:
    first, second = two_checks

    assert [(check.run.status, check.run.stdout) for check in (first, second)] == [
        (0, ACCEPTED)
    ] * 2


def test_a_check_of_an_item_without_a_parent_asks_for_no_parent(
    gh_server: FakeGh, two_checks: tuple[Check, Check]
) -> None:
    """Spec: LAND-102."""
    assert gh_server.calls_to("/parent") == []


def test_the_work_items_second_read_in_a_check_is_answered_304(
    two_checks: tuple[Check, Check],
) -> None:
    """Spec: LAND-102."""
    first, _second = two_checks
    item_path = f"{ISSUES}/{WORK_ITEM_ISSUE}"
    item_reads = [call for call in first.calls if item_path in call]

    assert revalidating(item_reads) == [False, True]


def test_every_call_of_a_repeated_check_is_answered_304(two_checks: tuple[Check, Check]) -> None:
    _first, second = two_checks

    assert revalidating(second.calls) == [True] * len(second.calls)
