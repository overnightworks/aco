"""A `release --merged` whose work item's parent sits in another repository, through the CLI on
real git: the report names what the landing freed and no parent to close."""

import json
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, complete_contract
from cli_fixtures import CliRun, run_cli
from github_fixtures import WORK_ITEM_ISSUE
from merged_release import arrange_merged_pull_request

from aco import body, forge_records, protocol

pytestmark = pytest.mark.integration


PARENT = 79
ANOTHER_REPOSITORY = "example/elsewhere"


def release_a_landing_whose_parent_sits_in(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    clone: Path,
    remote: Path,
    parent_repository: str,
    *output: str,
) -> CliRun:
    landing = arrange_merged_pull_request(
        monkeypatch,
        clone,
        remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=(f"Work-Item: #{WORK_ITEM_ISSUE}",),
        pull_request_body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
    )
    landing.forge.closed_issues.add(WORK_ITEM_ISSUE)
    landing.forge.parents[WORK_ITEM_ISSUE] = forge_records.ParentIssue(
        forge_records.IssueReference(parent_repository, PARENT),
        complete_contract("keiner"),
        body.ItemKind.CONTAINER,
    )
    if parent_repository == REPOSITORY:
        landing.forge.children[PARENT] = (
            forge_records.ChildItem(WORK_ITEM_ISSUE, forge_records.ChildState.CLOSED, "Child"),
        )
    return run_cli(
        ["--repo", REPOSITORY, "release", str(WORK_ITEM_ISSUE), "--merged", "12", *output], capsys
    )


@pytest.mark.parametrize(
    ("parent_repository", "named"),
    [
        pytest.param(REPOSITORY, PARENT, id="a-parent-in-this-repository-is-named"),
        pytest.param(ANOTHER_REPOSITORY, None, id="a-parent-in-another-repository-is-not"),
    ],
)
def test_the_json_report_names_a_parent_only_of_this_repository(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    parent_repository: str,
    named: int | None,
) -> None:
    """Spec: REL-75. The parent's own repository closes it, so no `parent_closable` is named."""
    result = release_a_landing_whose_parent_sits_in(
        monkeypatch, capsys, github_clone, bare_remote, parent_repository, "--json"
    )

    assert (result.status, result.stderr) == (0, "")
    report = json.loads(result.stdout)
    assert (report["parent_closable"], "freed" in report) == (named, True)


def test_the_text_report_of_a_landing_with_a_foreign_parent_names_no_parent_and_no_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: REL-75. The report still prints `freed:`; no parent line, no board-read hint."""
    result = release_a_landing_whose_parent_sits_in(
        monkeypatch, capsys, github_clone, bare_remote, ANOTHER_REPOSITORY
    )

    assert (result.status, result.stderr) == (0, "")
    assert "freed:" in result.stdout
    assert "parent" not in result.stdout
    assert "could not read the board" not in result.stdout
