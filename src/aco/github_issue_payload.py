"""Decoding of one GitHub issue object: the board listing's issue and the
single-item read, which share the one rule for who counts as a member."""

import json
import re
from collections.abc import Iterable
from typing import TypeIs, cast

from . import forge, forge_records, protocol
from .body import ItemKind
from .untyped_data import is_array, is_table

# The organization's native issue types: casefolded so an org's own casing of
# the type name never matters. An unrecognized type name maps to no kind at
# all -- never guessed from a label -- so a repository whose org renames a type
# loses that item's container/bug rules rather than silently misreading them.
ISSUE_TYPE_KINDS: dict[str, ItemKind] = {
    "container": ItemKind.CONTAINER,
    "bug": ItemKind.BUG,
    "task": ItemKind.TASK,
    "feature": ItemKind.FEATURE,
}
_MEMBER_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")  # tuple: unhashable input is no member
DEPENDENCY_BOT_LOGIN = "app/dependabot"
_MALFORMED_ITEM_REFERENCE = "GitHub returned a malformed issue reference"
_MALFORMED_BOARD_ISSUE = "GitHub returned a malformed board issue"


_PARENT_ISSUE_URL = re.compile(
    rf".*/repos/(?P<repository>{protocol.REPOSITORY_PATTERN.pattern})"
    r"/issues/(?P<number>[1-9][0-9]*)"
)


def parent_reference(value: object) -> forge_records.IssueReference | None:
    """The issue a row's `parent_issue_url` names; GitHub leaves the field out of a parentless
    row, and the `--jq` filters send that as `null`."""
    if value is None:
        return None
    match = _PARENT_ISSUE_URL.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise forge.ForgeMalformedResponseError("GitHub returned a malformed parent issue url")
    return forge_records.IssueReference(match["repository"], int(match["number"]))


def is_member(association: object) -> bool:
    """Whether a GitHub `author_association` names a member of the repository."""
    return association in _MEMBER_ASSOCIATIONS


def is_dependency_bot(login: object) -> bool:
    """Whether a pull request author login is the dependabot app; `gh` prefixes `app/` only for the
    forge's bot actor, and a user login cannot hold a slash."""
    return login == DEPENDENCY_BOT_LOGIN


def issue_kind(value: object) -> ItemKind | None:
    return ISSUE_TYPE_KINDS.get(value.casefold()) if isinstance(value, str) else None


def _is_count(value: object, minimum: int = 0) -> TypeIs[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _is_timestamp(value: object) -> TypeIs[str]:
    return (
        isinstance(value, str) and protocol.RFC3339_TIMESTAMP_PATTERN.fullmatch(value) is not None
    )


def _children_progress(closed: object, total: object) -> tuple[int | None, int | None]:
    """`childrenClosed`/`childrenTotal` (`sub_issues_summary`) must arrive
    both present or both absent -- `ContainerProgress` has no
    representation for "closed known, total unknown", and inventing one
    would let the board show a progress figure the forge never sent.
    `None` for both is preserved as `None`: `0/0` is a real container
    state, never a stand-in for "the forge said nothing"."""
    if closed is None and total is None:
        return None, None
    # SonarCloud does not follow `TypeIs`, so the comparison converts to a type it knows.
    if not _is_count(closed) or not _is_count(total) or int(closed) > int(total):
        raise forge.ForgeMalformedResponseError(_MALFORMED_BOARD_ISSUE)
    return closed, total


def _is_labels(value: object) -> TypeIs[list[str]]:
    # SonarCloud does not follow `TypeIs`, so the iteration needs an `isinstance` it can see.
    return isinstance(value, list) and all(
        isinstance(label, str) for label in cast("list[object]", value)
    )


# The fields `board_issue` reads. No `select` for pull requests: a page must
# report its true raw item count so a short page still signals "no more
# pages" even when some of its items are pull requests, which `board_issues`
# filters out instead.
_BOARD_ISSUE_FIELDS = (
    '{number,title,labels:(.labels | map(.name)),body:(.body // ""),'
    "createdAt:.created_at,updatedAt:.updated_at,"
    'isPullRequest:has("pull_request"),'
    "kind:(.type.name // null),"
    "authorAssociation:(.author_association // null),"
    "parent:(.parent_issue_url // null),"
    "childrenClosed:(.sub_issues_summary.completed // null),"
    "childrenTotal:(.sub_issues_summary.total // null),"
    "blockedByCount:(.issue_dependencies_summary.total_blocked_by // 0),"
    # `blocking` counts open dependents of any repository; `total_blocking` counts closed ones too.
    "openDependents:(.issue_dependencies_summary.blocking // 0)"
)
BOARD_ISSUE_JQ = f".[] | {_BOARD_ISSUE_FIELDS}}}"
# A listing of both states says which each issue is in; the open listing's rows are all open.
LABELLED_ISSUE_JQ = f'.[] | {_BOARD_ISSUE_FIELDS},isOpen:(.state == "open")}}'


def board_issues(values: Iterable[object]) -> tuple[forge_records.Issue, ...]:
    """The issues among `values` read by `BOARD_ISSUE_JQ`, pull requests left out."""
    return tuple(
        board_issue(value)
        for value in values
        if not (is_table(value) and value.get("isPullRequest"))
    )


def board_issue(value: object) -> forge_records.Issue:
    if not is_table(value):
        raise forge.ForgeMalformedResponseError(_MALFORMED_BOARD_ISSUE)
    number = value.get("number")
    title = value.get("title")
    labels = value.get("labels")
    body = value.get("body")
    created_at = value.get("createdAt")
    updated_at = value.get("updatedAt")
    kind_raw = value.get("kind")
    children_closed = value.get("childrenClosed")
    children_total = value.get("childrenTotal")
    blocked_by_count = value.get("blockedByCount")
    open_dependents = value.get("openDependents")
    is_open = value.get("isOpen", True)
    if (
        not _is_count(number, minimum=1)
        or not isinstance(is_open, bool)
        or not isinstance(title, str)
        or not _is_labels(labels)
        or not isinstance(body, str)
        or not _is_timestamp(created_at)
        or not _is_timestamp(updated_at)
        or (kind_raw is not None and not isinstance(kind_raw, str))
        or not _is_count(blocked_by_count)
        or not _is_count(open_dependents)
    ):
        raise forge.ForgeMalformedResponseError(_MALFORMED_BOARD_ISSUE)
    closed, total = _children_progress(children_closed, children_total)
    return forge_records.Issue(
        number,
        title,
        tuple(labels),
        body,
        created_at,
        updated_at,
        issue_kind(kind_raw),
        closed,
        total,
        blocked_by_count,
        open_dependents,
        author_is_member=is_member(value.get("authorAssociation")),
        parent=parent_reference(value.get("parent")),
        is_open=is_open,
    )


def issue_row(values: tuple[object, ...]) -> dict[str, object]:
    """The one row `--jq` selected from the single-item read of an issue or pull request."""
    if len(values) != 1 or not is_table(values[0]):
        raise forge.ForgeMalformedResponseError(_MALFORMED_ITEM_REFERENCE)
    return values[0]


def item_reference(value: dict[str, object]) -> forge.ItemReference:
    """The single-item read of an existing issue or pull request."""
    state = value.get("state")
    title = value.get("title")
    body = value.get("body")
    is_landing = value.get("is_landing")
    labels = value.get("labels")
    kind = value.get("kind")
    if (
        state not in {"open", "closed"}
        or not _is_labels(labels)
        or not isinstance(title, str)
        or (body is not None and not isinstance(body, str))
        or not isinstance(is_landing, bool)
        or (kind is not None and not isinstance(kind, str))
    ):
        raise forge.ForgeMalformedResponseError(_MALFORMED_ITEM_REFERENCE)
    parent = parent_reference(value.get("parent"))
    return forge.ItemReference(
        forge.ItemState.OPEN if state == "open" else forge.ItemState.CLOSED,
        title,
        body or "",
        is_landing,
        author_is_member=is_member(value.get("author_association")),
        labels=tuple(labels),
        parent=parent,
        kind=issue_kind(kind),
    )


def created_issue_number(raw: str, kind: ItemKind, type_name: str) -> int:
    """The number of the issue `raw`, GitHub's answer to a create, names. Raises
    `forge.ForgeMalformedResponseError` unless it is an issue with a number, and
    `forge.ForgeIssueTypeNotSetError` naming the issue and `type_name` unless it
    holds the type of `kind`."""
    try:
        created = json.loads(raw)
    except json.JSONDecodeError as error:
        raise forge.ForgeMalformedResponseError(
            "GitHub returned invalid created-issue JSON"
        ) from error
    number = created.get("number") if is_table(created) else None
    if not _is_count(number, minimum=1):
        raise forge.ForgeMalformedResponseError("GitHub did not return a created issue")
    issue_type = created.get("type")
    if not is_table(issue_type) or issue_kind(issue_type.get("name")) is not kind:
        raise forge.ForgeIssueTypeNotSetError(created=number, type_name=type_name)
    return number


def require_label(raw: str, label: str) -> None:
    """Raises `forge.ForgeMalformedResponseError` unless `raw`, GitHub's answer to a
    label write, is the issue's label list and holds `label`."""
    try:
        listed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise forge.ForgeMalformedResponseError("GitHub returned invalid label JSON") from error
    entries = listed if is_array(listed) else []
    names = [entry.get("name") for entry in entries if is_table(entry)]
    if not forge_records.has_label(tuple(name for name in names if isinstance(name, str)), label):
        raise forge.ForgeMalformedResponseError(f"GitHub did not set the label {label}")
