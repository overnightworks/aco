"""Batched GraphQL reads of numbered repository items: one aliased query per block.

The module never runs `gh`: the adapter hands in a callable that performs one
round trip, so every round trip stays counted where the adapter counts them.
"""

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from . import forge, protocol

# GraphQL aliases every number into one query field, so a block this size
# stays one round trip; GitHub's own guidance keeps a query's alias count in
# the 50-100 range rather than one huge query per repository.
GRAPHQL_BATCH_SIZE = 100


# One round trip: the query and what the response is called in a refusal, answering
# `data.repository` as the values `gh` printed.
FetchBlock = Callable[[str, str], tuple[object, ...]]


@dataclass(frozen=True)
class BatchedRead[Value]:
    """One read of every requested number through a single top-level field."""

    field: str
    selection: str
    subject: str
    parse_node: Callable[[object], Value]


def malformed_response(subject: str) -> forge.ForgeMalformedResponseError:
    return forge.ForgeMalformedResponseError(f"GitHub returned a malformed batched {subject}")


def _query[Value](read: BatchedRead[Value], numbers: Sequence[int]) -> str:
    aliases = "\n".join(
        f"n{index}: {read.field}(number: {number}) {{ {read.selection} }}"
        for index, number in enumerate(numbers)
    )
    return (
        "query($owner: String!, $name: String!) { "
        f"repository(owner: $owner, name: $name) {{ {aliases} }} }}"
    )


def _values_from_nodes[Value](
    read: BatchedRead[Value], nodes: Mapping[str, object], numbers: Sequence[int]
) -> dict[int, Value]:
    """Every requested number's parsed value. An omitted alias is a malformed
    response, never read as the explicit `null` GitHub answers for a number it
    cannot resolve."""
    values: dict[int, Value] = {}
    for index, number in enumerate(numbers):
        alias = f"n{index}"
        if alias not in nodes:
            raise malformed_response(read.subject)
        values[number] = read.parse_node(nodes[alias])
    return values


# A NOT_FOUND error's own `path`: `["repository", "nN"]`,
# the field GraphQL walked to reach the alias it could not resolve.
_ERROR_PATH_LENGTH = 2


def _is_recovered_not_found_error(
    error: object, aliases: frozenset[str], repository: Mapping[str, object]
) -> bool:
    """Whether `error` is `NOT_FOUND` on one of this call's own aliases, at the
    alias `repository` already answers `null` for."""
    if not isinstance(error, dict) or error.get("type") != "NOT_FOUND":
        return False
    path = error.get("path")
    if not isinstance(path, list) or len(path) != _ERROR_PATH_LENGTH:
        return False
    section, alias = path
    if not isinstance(section, str) or not isinstance(alias, str):
        return False
    return section == "repository" and alias in aliases and repository.get(alias) is None


def not_found_batch_nodes(message: str, numbers: Sequence[int]) -> Mapping[str, object] | None:
    """`gh api graphql` exits nonzero whenever any alias resolved to nothing,
    even though GraphQL's response already answers `null` for it in `data`;
    the process layer folds that exit into an unclassified `ForgeError`, and
    this reads `message` back as the response it carries.

    Returns the batch's nodes -- `null` exactly at every not-found alias --
    only when `message` parses as JSON of that shape, every one of `errors` is
    a `NOT_FOUND` on one of this call's own aliases, and `data.repository`
    holds every alias asked for. Any other shape returns `None` so the caller
    re-raises its original error instead of guessing at recovery.
    """
    try:
        decoded, _ = json.JSONDecoder().raw_decode(message)
    except json.JSONDecodeError:
        return None
    if not isinstance(decoded, dict):
        return None
    data = decoded.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    errors = decoded.get("errors")
    if not isinstance(repository, dict) or not isinstance(errors, list) or not errors:
        return None
    aliases = frozenset(f"n{index}" for index in range(len(numbers)))
    if not aliases.issubset(repository):
        return None
    recovered = all(_is_recovered_not_found_error(error, aliases, repository) for error in errors)
    return repository if recovered else None


def _read_block[Value](
    read: BatchedRead[Value], numbers: tuple[int, ...], fetch: FetchBlock
) -> dict[int, Value]:
    """One round trip for at most `GRAPHQL_BATCH_SIZE` numbers."""
    try:
        values = fetch(_query(read, numbers), f"batched {read.subject}")
    except forge.ForgeError as error:
        nodes = not_found_batch_nodes(str(error), numbers)
        if nodes is None:
            raise
        return _values_from_nodes(read, nodes, numbers)
    if len(values) != 1 or not isinstance(values[0], dict):
        raise malformed_response(read.subject)
    return _values_from_nodes(read, values[0], numbers)


def read_batched[Value](
    read: BatchedRead[Value], numbers: Iterable[int], *, fetch: FetchBlock, concurrency: int
) -> dict[int, Value]:
    """Every one of `numbers`, in blocks of `GRAPHQL_BATCH_SIZE`
    fetched concurrently, at most `concurrency` at once. Nothing requested costs
    no round trip."""
    ordered = tuple(dict.fromkeys(numbers))
    if not ordered:
        return {}
    blocks = tuple(
        ordered[start : start + GRAPHQL_BATCH_SIZE]
        for start in range(0, len(ordered), GRAPHQL_BATCH_SIZE)
    )
    with ThreadPoolExecutor(max_workers=min(len(blocks), concurrency)) as pool:
        results = list(pool.map(lambda block: _read_block(read, block, fetch), blocks))
    merged: dict[int, Value] = {}
    for result in results:
        merged.update(result)
    return merged


@dataclass(frozen=True)
class BodyRevision:
    """One revision of an item's body from its edit history: the full `text`,
    the `edited_at` time as GitHub gives it, and the editor's login or none."""

    text: str
    edited_at: str
    editor: str | None
    deleted: bool


def is_instant(text: str) -> bool:
    """Whether `text` is an RFC 3339 instant with real calendar and clock values."""
    if protocol.RFC3339_TIMESTAMP_PATTERN.fullmatch(text) is None:
        return False
    try:
        datetime.strptime(text, protocol.RFC3339_TIMESTAMP_FORMAT)
    except ValueError:
        return False
    return True


def _parsed_revision(node: object) -> BodyRevision:
    if not isinstance(node, dict):
        raise malformed_response(_EDIT_HISTORY_SUBJECT)
    text, edited_at = node.get("diff"), node.get("editedAt")
    editor = node.get("editor")
    login = editor.get("login") if isinstance(editor, dict) else None
    if (
        not isinstance(text, str | None)
        or not isinstance(edited_at, str)
        or not is_instant(edited_at)
        or not isinstance(login, str | None)
    ):
        raise malformed_response(_EDIT_HISTORY_SUBJECT)
    return BodyRevision(text or "", edited_at, login, node.get("deletedAt") is not None)


def _parsed_edit_history(node: object) -> tuple[BodyRevision, ...]:
    """An item's newest revisions, newest first (`null` text read as empty).
    A missing item or a revision that is no valid record raises loud."""
    edits = node.get("userContentEdits") if isinstance(node, dict) else None
    nodes = edits.get("nodes") if isinstance(edits, dict) else None
    if not isinstance(nodes, list):
        raise malformed_response(_EDIT_HISTORY_SUBJECT)
    return tuple(_parsed_revision(revision) for revision in nodes)


def _edits_selection(newest: int) -> str:
    nodes = "diff editedAt deletedAt editor { login }"
    return f"userContentEdits(first: {newest}) {{ nodes {{ {nodes} }} }}"


_EDIT_HISTORY_SUBJECT = "edit history"
_EDIT_HISTORY_SELECTION = _edits_selection(2)
EDIT_HISTORY_READ = BatchedRead(
    "issueOrPullRequest",
    f"... on Issue {{ {_EDIT_HISTORY_SELECTION} }} "
    f"... on PullRequest {{ {_EDIT_HISTORY_SELECTION} }}",
    _EDIT_HISTORY_SUBJECT,
    _parsed_edit_history,
)


@dataclass(frozen=True)
class ItemBodyRead:
    """What the read before a body write shows of an item: whether it is an issue (a pull
    request is read as no more), its live `body`, its `newest` revision and the time of its
    last transfer."""

    is_issue: bool
    body: str
    newest: BodyRevision | None
    transferred_at: str | None


_ITEM_BODY_SUBJECT = "item body"
_PULL_REQUEST_TYPE = "PullRequest"
_ISSUE_TYPE = "Issue"


def _parsed_transfer(node: object) -> str | None:
    """The time of the last transfer in an issue's `timelineItems` answer, none when it has
    none."""
    items = node.get("timelineItems") if isinstance(node, dict) else None
    transfers = items.get("nodes") if isinstance(items, dict) else None
    if not isinstance(transfers, list):
        raise malformed_response(_ITEM_BODY_SUBJECT)
    if not transfers:
        return None
    created_at = transfers[-1].get("createdAt") if isinstance(transfers[-1], dict) else None
    if not isinstance(created_at, str) or not is_instant(created_at):
        raise malformed_response(_ITEM_BODY_SUBJECT)
    return created_at


def _parsed_item_body(node: object) -> ItemBodyRead:
    kind = node.get("__typename") if isinstance(node, dict) else None
    if kind == _PULL_REQUEST_TYPE:
        return ItemBodyRead(False, "", None, None)
    body = node.get("body") if isinstance(node, dict) else None
    if kind != _ISSUE_TYPE or not isinstance(body, str | None):
        raise malformed_response(_ITEM_BODY_SUBJECT)
    revisions = _parsed_edit_history(node)
    return ItemBodyRead(
        True, body or "", revisions[0] if revisions else None, _parsed_transfer(node)
    )


ITEM_BODY_READ = BatchedRead(
    "issueOrPullRequest",
    f"__typename ... on Issue {{ body {_edits_selection(1)} "
    "timelineItems(itemTypes: TRANSFERRED_EVENT, last: 1) "
    "{ nodes { ... on TransferredEvent { createdAt } } } }",
    _ITEM_BODY_SUBJECT,
    _parsed_item_body,
)
