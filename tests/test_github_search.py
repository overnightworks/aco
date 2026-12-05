"""The GitHub adapter of the search for ruling items (`docs/specs/mcp.spec.md`,
MCP-65, MCP-113), driven with a fake command runner."""

import json
from collections.abc import Sequence

import pytest

from aco import forge, github_search

pytestmark = pytest.mark.integration

QUERY = "ruled_on AND (backup) in:body is:issue user:owner"


class _Runner:
    """A command runner that answers the given pages in order, or raises an answer
    that is an exception, and keeps every command it was given."""

    def __init__(self, *answers: str | Exception) -> None:
        self._answers = list(answers)
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], *, purpose: str) -> str:
        assert purpose
        self.commands.append(command)
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def fields(self, call: int) -> dict[str, str]:
        """The `-f key=value` fields of the `call`-th command."""
        command = self.commands[call]
        pairs = (command[index + 1] for index, word in enumerate(command) if word == "-f")
        return {pair.partition("=")[0]: pair.partition("=")[2] for pair in pairs}


def _hit(
    number: int, *, association: str = "MEMBER", repository: str = "owner/a"
) -> dict[str, object]:
    return {
        "number": number,
        "title": f"Titel {number}",
        "body": f"Body {number}",
        "author_association": association,
        "repository_url": f"https://api.github.com/repos/{repository}",
    }


def _page(hits: Sequence[object], *, total: int | None = None, incomplete: bool = False) -> str:
    total_count = len(hits) if total is None else total
    return json.dumps({"total_count": total_count, "incomplete_results": incomplete, "items": hits})


def _read(runner: _Runner) -> forge.RulingHits:
    return github_search.GitHubRulingSearch(runner).read_hits(QUERY)


@pytest.mark.parametrize(
    ("association", "member"),
    [
        ("OWNER", True),
        ("MEMBER", True),
        ("COLLABORATOR", True),
        ("CONTRIBUTOR", False),
        ("NONE", False),
    ],
)
def test_an_item_counts_as_a_members_by_the_author_association(
    association: str, member: bool
) -> None:
    runner = _Runner(_page([_hit(1, association=association)]))

    [item] = _read(runner).items

    assert item == forge.RulingItem("owner/a", 1, "Titel 1", "Body 1", member)


def test_an_item_without_a_body_has_an_empty_one() -> None:
    runner = _Runner(_page([{**_hit(1), "body": None}]))

    [item] = _read(runner).items

    assert item.body == ""


def test_a_failing_runner_fails_the_search_with_its_error() -> None:
    failing = forge.ForgeTransientError("HTTP 502")
    runner = _Runner(failing)

    with pytest.raises(forge.ForgeTransientError, match="HTTP 502"):
        _read(runner)


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param("not json", id="not-json"),
        pytest.param("[]", id="not-an-object"),
        pytest.param(json.dumps({"incomplete_results": False, "items": []}), id="no-total"),
        pytest.param(json.dumps({"total_count": 1, "incomplete_results": False}), id="no-items"),
        pytest.param(
            json.dumps({"total_count": 1, "incomplete_results": "no", "items": [_hit(1)]}),
            id="incomplete-not-a-bool",
        ),
        pytest.param(_page([{**_hit(1), "number": "1"}]), id="number-not-an-integer"),
        pytest.param(_page([{**_hit(1), "body": 5}]), id="body-not-text"),
        pytest.param(
            _page([{**_hit(1), "repository_url": "https://api.github.com/x"}]), id="no-repository"
        ),
        pytest.param(_page(["x"]), id="item-not-an-object"),
    ],
)
def test_an_answer_that_is_no_search_result_is_malformed(answer: str) -> None:
    runner = _Runner(answer)
    with pytest.raises(forge.ForgeMalformedResponseError):
        _read(runner)


def test_the_first_hits_are_read_in_one_request_with_the_grouped_form_enabled_and_the_total() -> (
    None
):
    """Spec: MCP-113, MCP-114"""
    runner = _Runner(_page([_hit(1), _hit(2)], total=250))

    hits = _read(runner)

    [command] = runner.commands
    assert command[:5] == ["gh", "api", "--method", "GET", "search/issues"]
    assert runner.fields(0) == {
        "q": QUERY,
        "per_page": "100",
        "page": "1",
        "advanced_search": "true",
    }
    assert ([item.number for item in hits.items], hits.total, hits.complete) == ([1, 2], 250, True)


def test_the_hits_of_a_result_the_forge_marks_incomplete_are_marked_incomplete() -> None:
    """Spec: MCP-124"""
    runner = _Runner(_page([_hit(1)], incomplete=True))

    hits = _read(runner)

    assert hits.complete is False
