"""`item close --json` of an item whose parent sits in another repository names no parent."""

import json
from pathlib import Path

import pytest
from board_fixtures import complete_contract, write_repository_config
from cli_fixtures import real_git, stub_board_config_tracked
from github_fixtures import WORK_ITEM_ISSUE, FakeForge
from merged_release import arrange_merged_pull_request, seed_open_item

from aco import body, forge, items, session, workboard
from aco import cli as issue_claim

CLOSED_ITEM = WORK_ITEM_ISSUE
PARENT = 79
CLOSED_AT = "2026-09-16T12:00:00Z"


@pytest.mark.parametrize(
    ("parent_in_this_repository", "named"),
    [
        pytest.param(True, PARENT, id="a-parent-in-this-repository-is-named"),
        pytest.param(False, None, id="a-parent-in-another-repository-is-not"),
    ],
)
def test_item_close_json_names_a_parent_only_of_this_repository(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    parent_in_this_repository: bool,
    named: int | None,
) -> None:
    """Spec: ITEM-83. The parent's own repository closes it, so no `parent_closable` is named."""
    arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=None,
        trailers=(),
        pull_request_body="",
    )
    seed_open_item(github_clone, bare_remote)
    real_git(github_clone, "pull", "-q", "--ff-only", "origin", "main")
    write_repository_config(github_clone, 'storage = "state-ref"\n')
    stub_board_config_tracked(monkeypatch)
    monkeypatch.chdir(github_clone)
    client = FakeForge(repository=forge.RepositoryId("file", (), str(github_clone)))
    client.issue_references[CLOSED_ITEM] = forge.ItemReference(
        forge.ItemState.OPEN, "Title", "Body text.\n", False
    )
    client.issue_references[PARENT] = forge.ItemReference(
        forge.ItemState.OPEN, "Parent", "Body text.\n", False
    )
    client.parents[CLOSED_ITEM] = workboard.ParentIssue(
        workboard.IssueReference(
            client.repository.path if parent_in_this_repository else "example/elsewhere", PARENT
        ),
        complete_contract("keiner"),
        body.ItemKind.CONTAINER,
    )
    client.children[PARENT] = (
        workboard.ChildItem(CLOSED_ITEM, workboard.ChildState.CLOSED, "Child"),
    )
    monkeypatch.setattr(client, "close_item", lambda _number: CLOSED_AT, raising=False)
    monkeypatch.setattr(client, "unplaced_child_numbers", lambda _number: (), raising=False)
    monkeypatch.setattr(session, "_state_ref_forge", lambda _context: client)

    status = issue_claim.main(["item", "close", str(CLOSED_ITEM), "--json"])

    assert status == 0
    printed = json.loads(capsys.readouterr().out)
    assert (printed["item"], printed["parent_closable"]) == (
        items.format_item_id(CLOSED_ITEM),
        named,
    )
