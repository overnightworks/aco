"""The blockers and sub-issues of numbered issues are read over GraphQL, one aliased round trip
per block of numbers, and an answer that cannot be read as a complete relation is refused."""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from fake_gh import FakeGh, Resource
from github_pages import (
    relation_connection,
    relation_node,
    relations_answer,
    rest_blocker,
    rest_sub_issue,
)
from rate_limit_fixtures import GRAPHQL_REFUSAL, REST_REFUSAL, SECONDARY_REFUSAL

from aco import forge, github, github_graphql, workboard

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
    queries: list[str] = field(default_factory=list)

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
    return ScriptedGraphql(lambda _aliases: {"n0": node})


def answered(blocked_by: dict[str, object], sub_issues: dict[str, object]) -> object:
    return json.loads(relations_answer(blocked_by, sub_issues))["n0"]


def blocker_of_one(blocker: dict[str, object]) -> object:
    return answered(relation_connection(blocker), EMPTY)


RELATIONS = forge.ItemRelations(
    (
        workboard.IssueDependency(
            workboard.IssueReference(REPOSITORY, 7), workboard.BlockerState.OPEN
        ),
        workboard.IssueDependency(workboard.IssueReference(OTHER, 8), workboard.BlockerState.OPEN),
        workboard.IssueDependency(
            workboard.IssueReference(REPOSITORY, 9),
            workboard.BlockerState.CLOSED,
            datetime(2026, 9, 5, tzinfo=UTC),
        ),
    ),
    (
        workboard.ChildItem(10, workboard.ChildState.OPEN, "Local"),
        workboard.ForeignChild(workboard.IssueReference(OTHER, 11), workboard.ChildState.CLOSED),
    ),
)
GRAPHQL_RELATIONS = answered(
    relation_connection(
        relation_node(REPOSITORY, 7),
        relation_node(OTHER, 8),
        relation_node(REPOSITORY, 9, state="CLOSED", closedAt="2026-09-05T00:00:00Z"),
    ),
    relation_connection(
        relation_node(REPOSITORY, 10, title="Local"), relation_node(OTHER, 11, state="CLOSED")
    ),
)
REST_BLOCKERS = [
    rest_blocker(REPOSITORY, 7),
    rest_blocker(OTHER, 8),
    rest_blocker(REPOSITORY, 9, state="closed", closed_at="2026-09-05T00:00:00Z"),
]
REST_SUB_ISSUES = [
    rest_sub_issue(REPOSITORY, 10, title="Local"),
    rest_sub_issue(OTHER, 11, state="closed"),
]
BLOCKERS = f"repos/{REPOSITORY}/issues/{NUMBER}/dependencies/blocked_by"
SUB_ISSUES = f"repos/{REPOSITORY}/issues/{NUMBER}/sub_issues"


def test_the_blockers_and_children_of_an_issue_are_read_as_the_board_holds_them() -> None:
    client = forge_over(relations_of_one(GRAPHQL_RELATIONS))

    assert client.board_relations([NUMBER])[NUMBER] == RELATIONS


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

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed batched relations"):
        client.board_relations([NUMBER])


def test_an_omitted_alias_is_refused_rather_than_read_as_no_relations() -> None:
    client = forge_over(ScriptedGraphql(lambda _aliases: {}))

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed batched relations"):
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


def serve_rest_relations(
    gh: FakeGh, blockers: Sequence[object], sub_issues: Sequence[object]
) -> None:
    """The REST routes of `NUMBER`'s relations, and the name lookup of the run's repository."""
    gh.serve(f"repos/{REPOSITORY}", Resource(json.dumps({"full_name": REPOSITORY})))
    gh.serve(BLOCKERS, Resource(json.dumps(blockers)))
    gh.serve(SUB_ISSUES, Resource(json.dumps(sub_issues)))


def test_a_graphql_rate_limit_reads_the_relations_over_rest_as_graphql_reads_them(
    gh_server: FakeGh,
) -> None:
    """BOARD-78."""
    gh_server.refuse("graphql", "403 Forbidden", GRAPHQL_REFUSAL)
    serve_rest_relations(gh_server, REST_BLOCKERS, REST_SUB_ISSUES)
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    assert client.board_relations([NUMBER])[NUMBER] == RELATIONS


def test_the_rest_and_the_graphql_read_answer_equal_relations(gh_server: FakeGh) -> None:
    """BOARD-78."""
    through_graphql = forge_over(relations_of_one(GRAPHQL_RELATIONS)).board_relations([NUMBER])
    gh_server.refuse("graphql", "403 Forbidden", GRAPHQL_REFUSAL)
    serve_rest_relations(gh_server, REST_BLOCKERS, REST_SUB_ISSUES)

    through_rest = github.GitHubForge(github.repository_id(REPOSITORY)).board_relations([NUMBER])

    assert through_rest == through_graphql


def test_a_secondary_rate_limit_does_not_read_the_relations_over_rest(gh_server: FakeGh) -> None:
    """BOARD-78."""
    gh_server.refuse("graphql", "403 Forbidden", SECONDARY_REFUSAL)
    serve_rest_relations(gh_server, REST_BLOCKERS, REST_SUB_ISSUES)
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    with pytest.raises(forge.ForgeRateLimitedError, match="secondary rate limit"):
        client.board_relations([NUMBER])

    assert gh_server.calls_to(BLOCKERS) == gh_server.calls_to(SUB_ISSUES) == []


REST_ROWS = {
    "blocker-state-unknown": ([rest_blocker(REPOSITORY, 7, state="merged")], []),
    "blocker-closed-without-a-time": ([rest_blocker(REPOSITORY, 7, state="closed")], []),
    "blocker-repository-not-a-name": ([rest_blocker("not a repository", 7)], []),
    "blocker-time-not-on-the-calendar": (
        [rest_blocker(REPOSITORY, 7, state="closed", closed_at="9999-99-99T00:00:00Z")],
        [],
    ),
    "child-state-missing": (
        [],
        [{key: value for key, value in rest_sub_issue(REPOSITORY, 7).items() if key != "state"}],
    ),
    "child-state-unknown": ([], [rest_sub_issue(REPOSITORY, 7, state="archived")]),
    "child-title-not-text": ([], [rest_sub_issue(REPOSITORY, 7, title=5)]),
}


@pytest.mark.parametrize("rows", REST_ROWS.values(), ids=REST_ROWS.keys())
def test_a_rest_answer_that_is_no_complete_relation_is_refused(
    rows: tuple[Sequence[object], Sequence[object]], gh_server: FakeGh
) -> None:
    gh_server.refuse("graphql", "403 Forbidden", GRAPHQL_REFUSAL)
    serve_rest_relations(gh_server, *rows)
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed batched relations"):
        client.board_relations([NUMBER])


def test_a_graphql_rate_limit_refuses_the_relations_read_when_rest_is_refused_too(
    gh_server: FakeGh,
) -> None:
    gh_server.refuse("graphql", "403 Forbidden", GRAPHQL_REFUSAL)
    gh_server.refuse(BLOCKERS, "403 Forbidden", REST_REFUSAL)
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    with pytest.raises(forge.ForgeRateLimitedError) as refusal:
        client.board_relations([NUMBER])

    assert str(refusal.value).startswith("GitHub's REST rate limit is reached")
