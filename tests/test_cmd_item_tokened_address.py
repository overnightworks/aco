"""`aco item edit` over GitHub refuses a body that holds the board's address with its token
(`docs/specs/output.spec.md` OUT-22). Only the `gh` transport is a fake."""

import json

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, REPOSITORY, block_body
from cli_fixtures import run_cli
from github_fixtures import serve_forge
from issue_on_github import ItemOnGitHub
from item_base import edit_with_base

from aco import board_address, github

ITEM = "72"
STORED = block_body(MINIMAL_BLOCK_TOML)
LEAKED = block_body(MINIMAL_BLOCK_TOML, before=f"Open http://127.0.0.1:8765/#t={'t' * 43} now.\n\n")

pytestmark = [pytest.mark.usefixtures("github_world"), pytest.mark.integration]


@pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
def test_item_edit_refuses_a_tokened_address_and_leaves_the_body(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], as_json: bool
) -> None:
    item = ItemOnGitHub(STORED)
    serve_forge(monkeypatch, github.GitHubForge(github.repository_id(REPOSITORY), run=item.run))
    arguments = edit_with_base(ITEM, capsys)

    result = run_cli([*arguments, *(["--json"] * as_json)], capsys, stdin=LEAKED)

    envelope = {
        "ok": False,
        "reason": "precondition_failed",
        "message": board_address.TOKENED_ADDRESS_REFUSAL,
    }
    assert (result.status, result.stderr, item.patches) == (
        2,
        f"ERROR: {board_address.TOKENED_ADDRESS_REFUSAL}\n",
        [],
    )
    assert result.stdout == (json.dumps(envelope) + "\n" if as_json else "")
