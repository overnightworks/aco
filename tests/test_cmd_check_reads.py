"""What `aco check` asks GitHub for a Work-Item pull request whose item has no parent: no read of a
parent, the work item's own answer asked for again with its ETag, and every call of a repeated
check answered 304 (`docs/specs/landing-grammar.spec.md`, LAND-102). The GitHub CLI is the only
fake, serving ETags."""

from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from check_pull_request_fixtures import (
    WORK_ITEM_PULL_REQUEST_ACCEPTED,
    serve_json,
    serve_work_item_pull_request,
)
from cli_fixtures import CliRun, run_cli
from fake_gh import FakeGh, conditions_of
from github_fixtures import WORK_ITEM_ISSUE
from github_pages import api_issue, api_issue_url
from landing_over_gh import repository_reads

pytestmark = pytest.mark.integration

FOREIGN_REPOSITORY = "example/other-repository"


@dataclass(frozen=True)
class Check:
    run: CliRun
    calls: list[list[str]]


@pytest.fixture
def two_checks(
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> tuple[Check, Check]:
    """`aco check 12` run twice over the same forge: a Work-Item pull request whose item has no
    parent."""
    serve_work_item_pull_request(gh_server, github_clone, bare_remote)
    first = run_cli(["check", "12"], capsys)
    first_calls = gh_server.calls()
    second = run_cli(["check", "12"], capsys)
    return Check(first, first_calls), Check(second, gh_server.calls()[len(first_calls) :])


def test_a_repeated_check_prints_the_same(two_checks: tuple[Check, Check]) -> None:
    first, second = two_checks

    assert [(check.run.status, check.run.stdout) for check in (first, second)] == [
        (0, WORK_ITEM_PULL_REQUEST_ACCEPTED)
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
    item_path = f"repos/{REPOSITORY}/issues/{WORK_ITEM_ISSUE}"
    item_reads = [call for call in first.calls if item_path in call]

    assert conditions_of(item_reads) == [False, True]


def test_every_call_of_a_repeated_check_is_answered_304(two_checks: tuple[Check, Check]) -> None:
    _first, second = two_checks

    assert conditions_of(second.calls) == [True] * len(second.calls)


def test_a_check_judges_a_foreign_parent_without_reading_its_repository(
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    tmp_path: Path,
) -> None:
    """The pull request's own answer already names the repository a parent is judged against."""
    serve_work_item_pull_request(gh_server, github_clone, bare_remote)
    serve_json(gh_server, f"repos/{REPOSITORY}", {"full_name": REPOSITORY})
    parent_url = api_issue_url(FOREIGN_REPOSITORY, 79)
    item_path = f"repos/{REPOSITORY}/issues/{WORK_ITEM_ISSUE}"
    serve_json(gh_server, item_path, api_issue(parent_issue_url=parent_url))
    serve_json(gh_server, f"repos/{FOREIGN_REPOSITORY}/issues/79", api_issue())

    result = run_cli(["check", "12"], capsys)

    assert (result.status, result.stdout) == (0, WORK_ITEM_PULL_REQUEST_ACCEPTED)
    assert repository_reads(tmp_path) == 0
