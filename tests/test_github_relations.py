"""The blockers and sub-issues of numbered issues are read over GraphQL, one aliased round trip
per block of numbers, and an answer that cannot be read as a complete relation is refused."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from fake_gh import FakeGh, Resource
from fixed_answers import FixedAnswer
from github_pages import head_block, relation_connection, relation_node, relations_answer
from rate_limit_fixtures import GRAPHQL_REFUSAL

from aco import forge, forge_records, github, github_graphql

pytestmark = pytest.mark.imports_adapter


REPOSITORY = "example/agent-coordination"
OTHER = "example/elsewhere"
NUMBER = 72
EMPTY = relation_connection()


@dataclass
class ScriptedGraphql:
    """A `gh` that answers a relations query with `nodes`, which maps each alias the query
    names to its node (every alias to an item without relations by default), and records the
    queries."""

    nodes: Callable[[list[str]], dict[str, object]] | None = None
    queries: list[str] = field(default_factory=list[str])

    def __call__(self, arguments: list[str], *, input_data: bytes | None = None) -> str:
        if arguments[-2:] == ["--jq", ".full_name"]:
            return REPOSITORY
        query = next(argument for argument in arguments if argument.startswith("query="))
        self.queries.append(query)
        aliases = re.findall(r"\bn\d+(?=: issue)", query)
        if self.nodes is None:
            return json.dumps(
                {alias: {"blockedBy": EMPTY, "subIssues": EMPTY} for alias in aliases}
            )
        return json.dumps(self.nodes(aliases))


def forge_over(gh: ScriptedGraphql) -> github.GitHubForge:
    return github.GitHubForge(github.repository_id(REPOSITORY), run=gh)


def relations_of_one(node: object) -> ScriptedGraphql:
    return ScriptedGraphql(FixedAnswer({"n0": node}))


def answered(blocked_by: dict[str, object], sub_issues: dict[str, object]) -> object:
    return json.loads(relations_answer(blocked_by, sub_issues))["n0"]


def blocker_of_one(blocker: dict[str, object]) -> object:
    return answered(relation_connection(blocker), EMPTY)


def test_the_blockers_and_children_of_an_issue_are_read_as_the_board_holds_them() -> None:
    node = answered(
        relation_connection(
            relation_node(REPOSITORY, 7),
            relation_node(OTHER, 8),
            relation_node(REPOSITORY, 9, state="CLOSED", closedAt="2026-09-05T00:00:00Z"),
        ),
        relation_connection(
            relation_node(REPOSITORY, 10, title="Local"),
            relation_node(OTHER, 11, state="CLOSED"),
        ),
    )
    client = forge_over(relations_of_one(node))

    relations = client.board_relations([NUMBER])[NUMBER]

    assert relations == forge.ItemRelations(
        (
            forge_records.IssueDependency(
                forge_records.IssueReference(REPOSITORY, 7), forge_records.BlockerState.OPEN
            ),
            forge_records.IssueDependency(
                forge_records.IssueReference(OTHER, 8), forge_records.BlockerState.OPEN
            ),
            forge_records.IssueDependency(
                forge_records.IssueReference(REPOSITORY, 9),
                forge_records.BlockerState.CLOSED,
                datetime(2026, 9, 5, tzinfo=UTC),
            ),
        ),
        (
            forge_records.ChildItem(10, forge_records.ChildState.OPEN, "Local"),
            forge_records.ForeignChild(
                forge_records.IssueReference(OTHER, 11), forge_records.ChildState.CLOSED
            ),
        ),
    )


def test_an_issue_without_relations_reads_as_having_none() -> None:
    client = forge_over(ScriptedGraphql())

    relations = client.board_relations([NUMBER])[NUMBER]

    assert relations == forge.ItemRelations()


MALFORMED_NODES = {
    "count-short-of-the-nodes": answered(
        relation_connection(relation_node(REPOSITORY, 7), total=2), EMPTY
    ),
    "another-page-follows": answered(
        EMPTY, {**relation_connection(), "pageInfo": {"hasNextPage": True}}
    ),
    "state-unknown": blocker_of_one(relation_node(REPOSITORY, 7, state="MERGED")),
    "closed-without-a-time": blocker_of_one(relation_node(REPOSITORY, 7, state="CLOSED")),
    "time-not-rfc3339": blocker_of_one(
        relation_node(REPOSITORY, 7, state="CLOSED", closedAt="yesterday")
    ),
    "time-not-on-the-calendar": blocker_of_one(
        relation_node(REPOSITORY, 7, state="CLOSED", closedAt="9999-99-99T00:00:00Z")
    ),
    "repository-not-a-name": blocker_of_one(relation_node("not a repository", 7)),
    "number-not-an-integer": blocker_of_one(relation_node(REPOSITORY, True)),
    "child-title-not-text": answered(
        EMPTY, relation_connection(relation_node(REPOSITORY, 7, title=5))
    ),
    "connection-missing": {"blockedBy": EMPTY},
    "node-not-an-object": "5",
}


@pytest.mark.parametrize("node", MALFORMED_NODES.values(), ids=MALFORMED_NODES.keys())
def test_an_answer_that_is_no_complete_relation_is_refused(node: object) -> None:
    client = forge_over(relations_of_one(node))

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed batched relations read"):
        client.board_relations([NUMBER])


def test_an_omitted_alias_is_refused_rather_than_read_as_no_relations() -> None:
    client = forge_over(ScriptedGraphql(FixedAnswer(dict[str, object]())))

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed batched relations read"):
        client.board_relations([NUMBER])


def test_a_number_that_is_no_issue_is_refused_naming_it() -> None:
    gh = ScriptedGraphql(lambda aliases: {alias: None for alias in aliases})
    client = forge_over(gh)

    with pytest.raises(forge.ForgeNotFoundError, match=f"#{NUMBER} does not exist"):
        client.board_relations([NUMBER])


def test_nothing_asked_costs_no_round_trip() -> None:
    gh = ScriptedGraphql()
    client = forge_over(gh)

    relations = client.board_relations([])

    assert (relations, gh.queries, client.requests) == ({}, [], 0)


def test_more_than_one_block_of_numbers_costs_one_round_trip_per_block() -> None:
    """BOARD-77."""
    gh = ScriptedGraphql()
    client = forge_over(gh)
    numbers = range(1, github_graphql.GRAPHQL_BATCH_SIZE + 2)

    relations = client.board_relations(numbers)

    assert (set(relations), len(gh.queries)) == (set(numbers), 2)


def test_a_graphql_rate_limit_refuses_the_relations_read_as_transient_with_the_graphql_sentence(
    gh_server: FakeGh,
) -> None:
    """BOARD-77."""
    gh_server.serve("graphql", Resource(failure=(head_block("403 Forbidden"), GRAPHQL_REFUSAL)))
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    with pytest.raises(forge.ForgeRateLimitedError) as refusal:
        client.board_relations([NUMBER])

    assert str(refusal.value).startswith("GitHub's GraphQL rate limit is reached")
