"""The blockers and sub-issues of numbered issues, read over GraphQL: one aliased read per block
of items.

GitHub lists at most 100 sub-issues under a parent, so one page of each connection is complete;
a connection that says otherwise, or whose count differs from the nodes it holds, is refused.

While GitHub refuses GraphQL under its own rate limit, the same relations are read per item over
REST and parsed as the GraphQL nodes are, so both reads answer equal relations.
"""

from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

from . import forge, github_failure, github_graphql, protocol, workboard

SUBJECT = "relations"
PAGE_SIZE = 100
# GraphQL's issue states, as the values the board's own state enums carry.
_STATES = {"OPEN": "open", "CLOSED": "closed"}


def _connection(name: str, extra_field: str) -> str:
    return (
        f"{name}(first: {PAGE_SIZE}) {{ totalCount pageInfo {{ hasNextPage }} "
        f"nodes {{ number state {extra_field} repository {{ nameWithOwner }} }} }}"
    )


_SELECTION = f"{_connection('blockedBy', 'closedAt')} {_connection('subIssues', 'title')}"
# The REST read runs at most this many items' listings at a time.
REST_CONCURRENCY = 4
_REPOSITORY_URL_INFIX = "/repos/"
_BLOCKERS_PATH = "repos/{repository}/issues/{number}/dependencies/blocked_by?per_page={page}"
_BLOCKERS_JQ = ".[] | {number,state,closedAt:.closed_at,repository:.repository.full_name}"
_CHILDREN_PATH = "repos/{repository}/issues/{number}/sub_issues?per_page={page}"
_CHILDREN_JQ = ".[] | {number,repository:.repository_url,state,title}"


def _malformed() -> forge.ForgeMalformedResponseError:
    return github_graphql.malformed_response(SUBJECT)


def _nodes(connection: object) -> list[dict[str, object]]:
    """The one complete page of `connection`, each node a record."""
    if not isinstance(connection, dict):
        raise _malformed()
    nodes, total = connection.get("nodes"), connection.get("totalCount")
    page = connection.get("pageInfo")
    if (
        not isinstance(nodes, list)
        or not all(isinstance(node, dict) for node in nodes)
        or isinstance(total, bool)
        or total != len(nodes)
        or not isinstance(page, dict)
        or page.get("hasNextPage") is not False
    ):
        raise _malformed()
    return nodes


def _reference_and_state(node: dict[str, object]) -> tuple[workboard.IssueReference, str]:
    number, state, repository = node.get("number"), node.get("state"), node.get("repository")
    path = repository.get("nameWithOwner") if isinstance(repository, dict) else None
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
    return workboard.IssueReference(path, number), _STATES[state]


def _closed_at(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str) or not github_graphql.is_instant(value):
        raise _malformed()
    return datetime.fromisoformat(value).astimezone(UTC)


def _blocker(node: dict[str, object]) -> workboard.IssueDependency:
    reference, state = _reference_and_state(node)
    blocker_state, closed_at = workboard.BlockerState(state), _closed_at(node.get("closedAt"))
    if blocker_state is workboard.BlockerState.CLOSED and closed_at is None:
        raise _malformed()
    return workboard.IssueDependency(reference, blocker_state, closed_at)


def _child(
    node: dict[str, object], repository: str
) -> workboard.ChildItem | workboard.ForeignChild:
    reference, state = _reference_and_state(node)
    title = node.get("title")
    if not isinstance(title, str):
        raise _malformed()
    if reference.repository != repository:
        return workboard.ForeignChild(reference, workboard.ChildState(state))
    return workboard.ChildItem(reference.number, workboard.ChildState(state), title)


def _relations_of(repository: str) -> Callable[[object], forge.ItemRelations | None]:
    """The parser of one answered item of `repository`: `None` for the `null` GitHub answers
    for a number that is no issue."""

    def parse(node: object) -> forge.ItemRelations | None:
        if node is None:
            return None
        if not isinstance(node, dict):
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
            if isinstance(child, workboard.ForeignChild)
        )
    return named


def _as_node(row: object, repository_path: Callable[[str], str]) -> dict[str, object]:
    """One REST row (the fields the request's `--jq` selects) as the GraphQL node of the same
    issue, so both reads share one parser."""
    if not isinstance(row, dict):
        raise _malformed()
    state, repository = row.get("state"), row.get("repository")
    return row | {
        "state": state.upper() if isinstance(state, str) else state,
        "repository": {
            "nameWithOwner": repository_path(repository) if isinstance(repository, str) else None
        },
    }


def _from_repository_url(url: str) -> str:
    return url.rpartition(_REPOSITORY_URL_INFIX)[2]


@dataclass(frozen=True)
class Reads:
    """The adapter's round trips a relations read goes through, so the adapter counts each one:
    a GraphQL block, a REST listing, and the check of a repository name against a rename of the
    run's own."""

    graphql_block: github_graphql.FetchBlock
    rest_listing: Callable[[str, str, str], tuple[object, ...]]
    require_current_name: Callable[[str], None]
    concurrency: int


def _read_rest(
    repository: forge.RepositoryId, numbers: tuple[int, ...], reads: Reads
) -> dict[int, forge.ItemRelations]:
    """The relations of `numbers`, each read with one REST listing of its blockers and one of its
    sub-issues."""

    def relations(number: int) -> forge.ItemRelations:
        blockers = reads.rest_listing(
            _BLOCKERS_PATH.format(repository=repository, number=number, page=PAGE_SIZE),
            _BLOCKERS_JQ,
            "board dependency",
        )
        children = reads.rest_listing(
            _CHILDREN_PATH.format(repository=repository, number=number, page=PAGE_SIZE),
            _CHILDREN_JQ,
            "sub-issue",
        )
        return forge.ItemRelations(
            tuple(_blocker(_as_node(row, str)) for row in blockers),
            tuple(_child(_as_node(row, _from_repository_url), repository.path) for row in children),
        )

    if not numbers:
        return {}
    with ThreadPoolExecutor(max_workers=min(len(numbers), REST_CONCURRENCY)) as pool:
        return dict(zip(numbers, pool.map(relations, numbers), strict=True))


def _read_graphql(
    repository: forge.RepositoryId, numbers: tuple[int, ...], reads: Reads
) -> dict[int, forge.ItemRelations]:
    read = github_graphql.BatchedRead("issue", _SELECTION, SUBJECT, _relations_of(repository.path))
    answered = github_graphql.read_batched(
        read, numbers, fetch=reads.graphql_block, concurrency=reads.concurrency
    )
    found: dict[int, forge.ItemRelations] = {}
    for number, relations in answered.items():
        if relations is None:
            raise forge.ForgeNotFoundError(f"#{number} does not exist in {repository.path}")
        found[number] = relations
    return found


def read_relations(
    repository: forge.RepositoryId, numbers: Iterable[int], reads: Reads
) -> Mapping[int, forge.ItemRelations]:
    """The blockers and sub-issues of every one of `numbers`. A number GitHub resolves to no
    issue raises `ForgeNotFoundError` naming it; every repository the answer names is checked
    against a rename of the run's own. Only a refusal under GitHub's GraphQL rate limit reads the
    relations over REST instead; every other failure propagates."""
    asked = tuple(dict.fromkeys(numbers))
    try:
        found = _read_graphql(repository, asked, reads)
    except github_failure.RateLimitedError as refusal:
        if refusal.limit is not github_failure.RateLimit.GRAPHQL:
            raise
        found = _read_rest(repository, asked, reads)
    for path in sorted(_named_repositories(found.values())):
        reads.require_current_name(path)
    return found
