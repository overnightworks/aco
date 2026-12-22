"""No GitHub write carries the board's address with its token (`docs/specs/output.spec.md`
OUT-22). Only the `gh` transport is a fake: reads are answered, writes are recorded."""

import re
from collections.abc import Callable

import pytest
from board_fixtures import REPOSITORY
from issue_on_github import ItemOnGitHub

from aco import board_address, board_config, github, protocol
from aco.body import ItemKind

pytestmark = pytest.mark.integration

LEAKED = f"Open http://127.0.0.1:8765/#t={'t' * 43} now."


@pytest.mark.parametrize(
    "write",
    [
        pytest.param(
            lambda client: client.create_issue(title="Slice", body=LEAKED, kind=ItemKind.TASK),
            id="a-new-issue",
        ),
        pytest.param(
            lambda client: client.update_item_body(72, LEAKED, replacing="Stored."),
            id="a-pull-request-or-issue-body",
        ),
        pytest.param(
            lambda client: client.merge_landing(
                72,
                head_sha="0" * 40,
                method=board_config.MergeMethod.SQUASH,
                title="Land",
                body=LEAKED,
            ),
            id="a-merge-message",
        ),
    ],
)
def test_no_write_carrying_a_tokened_address_reaches_github(
    write: Callable[[github.GitHubForge], object],
) -> None:
    item = ItemOnGitHub("Stored.")
    sent: list[bytes] = []

    def run(arguments: list[str], *, input_data: bytes | None = None) -> str:
        if input_data is None:
            return item.run(arguments)
        sent.append(input_data)
        return ""

    client = github.GitHubForge(github.repository_id(REPOSITORY), run=run)

    with pytest.raises(
        protocol.ClaimError, match=f"^{re.escape(board_address.TOKENED_ADDRESS_REFUSAL)}$"
    ):
        write(client)

    assert sent == []
