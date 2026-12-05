"""`GitHubForge.close_issue` (`docs/specs/mcp.spec.md`): the one request it sends, through a `run`
that answers as `gh` would."""

import json

import pytest
from board_fixtures import REPOSITORY

from aco import github

pytestmark = pytest.mark.integration


@pytest.fixture
def requests() -> list[tuple[list[str], bytes | None]]:
    return []


def _forge_answering(
    requests: list[tuple[list[str], bytes | None]],
) -> github.GitHubForge:
    def run(arguments: list[str], *, input_data: bytes | None = None) -> str:
        requests.append((arguments, input_data))
        return "{}"

    return github.GitHubForge(github.repository_id(REPOSITORY), run=run)


def test_the_issue_is_closed_by_one_patch_of_its_state(
    requests: list[tuple[list[str], bytes | None]],
) -> None:
    """Spec: MCP-133"""
    client = _forge_answering(requests)

    client.close_issue(484)

    assert requests == [
        (
            ["api", "--method", "PATCH", f"repos/{REPOSITORY}/issues/484", "--input", "-"],
            json.dumps({"state": "closed"}).encode("utf-8"),
        )
    ]
