"""`aco board --json` read twice against one forge that did not change: the same board, and the
second read's REST calls all answered 304 (`docs/specs/github-responses.spec.md`)."""

import json
from pathlib import Path

import pytest
from board_fixtures import complete_contract
from cli_fixtures import freeze_cli_now, run_cli
from fake_gh import FakeGh, Resource
from github_pages import head_block
from rate_limit_fixtures import GRAPHQL_REFUSAL

from aco import github_calls, github_failure

pytestmark = pytest.mark.imports_adapter


OPEN_ITEM: dict[str, object] = {
    "number": 90,
    "title": "Open item",
    "body": complete_contract("Do it."),
    "labels": [],
    "created_at": "2026-08-01T00:00:00Z",
    "updated_at": "2026-08-20T00:00:00Z",
    "author_association": "MEMBER",
}


@pytest.fixture(autouse=True)
def _freeze_clock(monkeypatch: pytest.MonkeyPatch, github_world: Path) -> None:
    freeze_cli_now(monkeypatch)


def serve_board(gh: FakeGh) -> None:
    """The forge's REST answers for the board, each under a tag, with GraphQL refused."""
    gh.serve("issues?state=open", Resource(json.dumps([OPEN_ITEM]), etag="open"))
    gh.serve("issues?state=closed", Resource("[]", etag="closed"))
    gh.serve("pulls?state=open", Resource("[]", etag="pulls"))
    gh.serve("graphql", Resource(failure=(head_block("403 Forbidden"), GRAPHQL_REFUSAL)))


def core_outcomes(state_home: Path) -> list[github_calls.Outcome]:
    """The outcome of every REST core call the call record holds, in order."""
    record = state_home / "aco" / github_calls.RECORD_FILE
    lines = [json.loads(line) for line in record.read_text().splitlines()]
    return [
        github_calls.Outcome(line["outcome"])
        for line in lines
        if line["quota"] == github_failure.Quota.CORE
    ]


def test_a_second_board_read_of_an_unchanged_forge_is_the_same_board_answered_by_304s(
    gh_server: FakeGh, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Spec: RESPONSES-04."""
    serve_board(gh_server)

    first = run_cli(["board", "--json"], capsys)
    after_first = core_outcomes(tmp_path / "state")
    second = run_cli(["board", "--json"], capsys)
    after_second = core_outcomes(tmp_path / "state")

    assert (first.status, second.status) == (0, 0)
    assert second.stdout == first.stdout
    assert [item["number"] for item in json.loads(first.stdout)["items"]] == [OPEN_ITEM["number"]]
    assert set(after_first) == {github_calls.Outcome.ANSWERED}
    assert set(after_second[len(after_first) :]) == {github_calls.Outcome.NOT_MODIFIED}
    assert len(after_second) == 2 * len(after_first)
