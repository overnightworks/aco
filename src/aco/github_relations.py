"""The blockers and sub-issues of numbered issues, read over GraphQL: one aliased read per block
of items.

GitHub lists at most 100 sub-issues under a parent, so one page of each connection is complete;
a connection that says otherwise, or whose count differs from the nodes it holds, is refused.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import TypeIs, cast

from . import forge, forge_records, github_graphql, protocol
from .untyped_data import is_table

SUBJECT = "relations read"
PAGE_SIZE = 100
# GraphQL's issue states, as the values the board's own state enums carry.
_STATES = {"OPEN": "open", "CLOSED": "closed"}


def _connection(name: str, extra_field: str) -> str:
    return (
        f"{name}(first: {PAGE_SIZE}) {{ totalCount pageInfo {{ hasNextPage }} "
        f"nodes {{ number state {extra_field} repository {{ nameWithOwner }} }} }}"
    )


_SELECTION = f"{_connection('blockedBy', 'closedAt')} {_connection('subIssues', 'title')}"


def _malformed() -> forge.ForgeMalformedResponseError:
    return github_graphql.malformed_response(SUBJECT)


def _is_records(value: object) -> TypeIs[list[dict[str, object]]]:
    # SonarCloud does not follow `TypeIs`, so the iteration needs an `isinstance` it can see.
    return isinstance(value, list) and all(is_table(item) for item in cast("list[object]", value))


def _nodes(connection: object) -> list[dict[str, object]]:
    """The one complete page of `connection`, each node a record."""
    if not is_table(connection):
        raise _malformed()
    nodes, total = connection.get("nodes"), connection.get("totalCount")
    page = connection.get("pageInfo")
    if (
        not _is_records(nodes)
        or isinstance(total, bool)
        or total != len(nodes)
        or not is_table(page)
        or page.get("hasNextPage") is not False
    ):
        raise _malformed()
    return nodes


def _reference_and_state(node: dict[str, object]) -> tuple[forge_records.IssueReference, str]:
    number, state, repository = node.get("number"), node.get("state"), node.get("repository")
    path = repository.get("nameWithOwner") if is_table(repository) else None
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or number < 1
        or not isinstance(state, str)
        or state not in _STATES
        or not isinstance(path, str)
        or protocol.REPOSITORY_PATTERN.fullmatch(path) is None
    ):
        raise _malformed()
    return forge_records.IssueReference(path, number), _STATES[state]


def _closed_at(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str) or not github_graphql.is_instant(value):
        raise _malformed()
    return datetime.fromisoformat(value).astimezone(UTC)


def _blocker(node: dict[str, object]) -> forge_records.IssueDependency:
    reference, state = _reference_and_state(node)
    blocker_state, closed_at = forge_records.BlockerState(state), _closed_at(node.get("closedAt"))
    if blocker_state is forge_records.BlockerState.CLOSED and closed_at is None:
        raise _malformed()
    return forge_records.IssueDependency(reference, blocker_state, closed_at)


def _child(
    node: dict[str, object], repository: str
) -> forge_records.ChildItem | forge_records.ForeignChild:
    reference, state = _reference_and_state(node)
    title = node.get("title")
    if not isinstance(title, str):
        raise _malformed()
    if reference.repository != repository:
        return forge_records.ForeignChild(reference, forge_records.ChildState(state))
    return forge_records.ChildItem(reference.number, forge_records.ChildState(state), title)


def _relations_of(repository: str) -> Callable[[object], forge.ItemRelations | None]:
    """The parser of one answered item of `repository`: `None` for the `null` GitHub answers
    for a number that is no issue."""

    def parse(node: object) -> forge.ItemRelations | None:
        if node is None:
            return None
        if not is_table(node):
            raise _malformed()
        return forge.ItemRelations(
            tuple(_blocker(blocker) for blocker in _nodes(node.get("blockedBy"))),
            tuple(_child(child, repository) for child in _nodes(node.get("subIssues"))),
        )

    return parse


def _named_repositories(relations: Iterable[forge.ItemRelations]) -> set[str]:
    """Every repository the relations' blockers and foreign children sit in."""
    named: set[str] = set()
    for item in relations:
        named.update(dependency.reference.repository for dependency in item.blockers())
        named.update(
            child.reference.repository
            for child in item.children
            if isinstance(child, forge_records.ForeignChild)
        )
    return named


def read_relations(
    repository: forge.RepositoryId,
    numbers: Iterable[int],
    *,
    fetch: github_graphql.FetchBlock,
    concurrency: int,
    require_current_name: Callable[[str], None],
) -> Mapping[int, forge.ItemRelations]:
    """The blockers and sub-issues of every one of `numbers`. A number GitHub resolves to no
    issue raises `ForgeNotFoundError` naming it; `require_current_name` checks every repository
    the answer names against a rename of the run's own."""
    read = github_graphql.BatchedRead("issue", _SELECTION, SUBJECT, _relations_of(repository.path))
    answered = github_graphql.read_batched(read, numbers, fetch=fetch, concurrency=concurrency)
    found: dict[int, forge.ItemRelations] = {}
    for number, relations in answered.items():
        if relations is None:
            raise forge.ForgeNotFoundError(f"#{number} does not exist in {repository.path}")
        found[number] = relations
    for path in sorted(_named_repositories(found.values())):
        require_current_name(path)
    return found
