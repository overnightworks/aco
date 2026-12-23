"""Pull request reads over REST: the requests of the board's merged and open lists, of one pull
request's landing facts and of an item's events, and the mapping of what they answer to the
port's values.

The module never runs `gh`: the adapter performs and counts every round trip, `github_paging`
walks the pages and the adapter hands the parsed rows back, so no read here costs a GraphQL point.
"""

from collections.abc import Callable, Iterable
from datetime import datetime

from . import forge, forge_records, github_issue_payload, protocol

MALFORMED_PULL_REQUEST = "GitHub returned a malformed pull request"
_MALFORMED_BOARD_PULL_REQUEST = "GitHub returned a malformed board pull request"
_MALFORMED_MERGED_BOARD_PULL_REQUEST = "GitHub returned a malformed merged board pull request"
_MALFORMED_EVENT = "GitHub returned a malformed issue event"
_MALFORMED_CLOSED_ISSUE = "GitHub returned a malformed closed issue"
_BOT_TYPE = "Bot"
_BOT_LOGIN_SUFFIX = "[bot]"
# `gh` prints a list's array as one row per line under this filter; no key is mapped by it.
ONE_ROW_PER_LINE = ".[]"

# Resolves a head repository's `OWNER/REPO`, given beside the name the answer gives the base
# repository, to the head's identity, or `None` when either text is no repository; the adapter's
# answer also refuses a repository GitHub has renamed.
SourceRepository = Callable[[str, str], forge.RepositoryId | None]


def closed_issues_path(repository: forge.RepositoryId, since: str, per_page: int) -> str:
    """The issues GitHub reports closed and updated at or after `since`, oldest created first:
    a pull request merged after `since` was updated at its merge. A closure then lands on the
    last page, so every earlier page keeps its answer and reads back as not modified."""
    return (
        f"repos/{repository}/issues?state=closed&sort=created&direction=asc"
        f"&since={since}&per_page={per_page}"
    )


def open_pulls_path(repository: forge.RepositoryId, per_page: int) -> str:
    return f"repos/{repository}/pulls?state=open&per_page={per_page}"


def landing_request(repository: forge.RepositoryId, number: int) -> list[str]:
    return ["api", f"repos/{repository}/pulls/{number}"]


def events_path(repository: forge.RepositoryId, number: int, per_page: int) -> str:
    return f"repos/{repository}/issues/{number}/events?per_page={per_page}"


def _malformed(message: str) -> forge.ForgeMalformedResponseError:
    return forge.ForgeMalformedResponseError(message)


def _object(value: object, message: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _malformed(message)
    return value


def _timestamp(value: object, message: str, calendar_message: str | None = None) -> str:
    """`value`, once it is an RFC 3339 instant with real calendar and clock values. A value of
    the wrong type or shape refuses with `message`, a well-shaped one that is no real instant with
    `calendar_message` (default `message`)."""
    if not isinstance(value, str) or protocol.RFC3339_TIMESTAMP_PATTERN.fullmatch(value) is None:
        raise _malformed(message)
    try:
        datetime.fromisoformat(value)
    except ValueError as error:
        raise _malformed(calendar_message or message) from error
    return value


def _number_title_body(row: dict[str, object], message: str) -> tuple[int, str, str]:
    number, title, body = row.get("number"), row.get("title"), row.get("body")
    text = "" if body is None else body
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or number < 1
        or not isinstance(title, str)
        or not isinstance(text, str)
    ):
        raise _malformed(message)
    return number, title, text


def open_pull_request(value: object) -> forge_records.PullRequest:
    row = _object(value, _MALFORMED_BOARD_PULL_REQUEST)
    number, title, body = _number_title_body(row, _MALFORMED_BOARD_PULL_REQUEST)
    head = row.get("head")
    branch = head.get("ref") if isinstance(head, dict) else None
    if not isinstance(branch, str):
        raise _malformed(_MALFORMED_BOARD_PULL_REQUEST)
    return forge_records.PullRequest(number, title, body, branch)


def open_pull_requests(rows: Iterable[object]) -> tuple[forge_records.PullRequest, ...]:
    return tuple(map(open_pull_request, rows))


def _merge_time_of_issue_row(row: dict[str, object]) -> str | None:
    """The time a closed issue-list row was merged, or `None` for a plain issue and a pull
    request closed unmerged. A pull request row without its `merged_at` key is malformed: it
    never reads as unmerged, and a present `pull_request` that is no object is no plain issue."""
    if "pull_request" not in row:
        return None
    pull_request = row["pull_request"]
    if not isinstance(pull_request, dict) or "merged_at" not in pull_request:
        raise _malformed(_MALFORMED_BOARD_PULL_REQUEST)
    merged_at = pull_request["merged_at"]
    if merged_at is None:
        return None
    return _timestamp(
        merged_at, _MALFORMED_BOARD_PULL_REQUEST, _MALFORMED_MERGED_BOARD_PULL_REQUEST
    )


def _merged_pull_request(value: object, floor: str) -> forge_records.PullRequest | None:
    row = _object(value, _MALFORMED_BOARD_PULL_REQUEST)
    number, title, body = _number_title_body(row, _MALFORMED_BOARD_PULL_REQUEST)
    merged_at = _merge_time_of_issue_row(row)
    # Both times share RFC 3339's fixed UTC `Z` form, so string order is time order. The board
    # reads the branch of an open pull request only.
    if merged_at is None or merged_at < floor:
        return None
    return forge_records.PullRequest(number, title, body, "", merged_at)


def merged_pull_requests(
    rows: Iterable[object], floor: str
) -> tuple[forge_records.PullRequest, ...]:
    """The pull requests among closed-issue `rows` merged at or after `floor`, each number once."""
    merged: dict[int, forge_records.PullRequest] = {}
    for value in rows:
        pull_request = _merged_pull_request(value, floor)
        if pull_request is not None:
            merged.setdefault(pull_request.number, pull_request)
    return tuple(merged.values())


def _author_login(pull: dict[str, object]) -> str:
    user = _object(pull.get("user"), MALFORMED_PULL_REQUEST)
    login = user.get("login")
    if not isinstance(login, str) or not login:
        raise _malformed(MALFORMED_PULL_REQUEST)
    if user.get("type") == _BOT_TYPE and login.endswith(_BOT_LOGIN_SUFFIX):
        return f"app/{login.removesuffix(_BOT_LOGIN_SUFFIX)}"
    return login


def _head_repository_path(head: dict[str, object]) -> str | None:
    repository = head.get("repo")
    name = repository.get("name") if isinstance(repository, dict) else None
    owner = repository.get("owner") if isinstance(repository, dict) else None
    login = owner.get("login") if isinstance(owner, dict) else None
    if not isinstance(name, str) or not isinstance(login, str):
        return None
    return f"{login}/{name}"


def _head(
    pull: dict[str, object], source_repository: SourceRepository, own_name: str
) -> tuple[str, str, forge.RepositoryId]:
    """The head's branch, commit and source repository."""
    head = _object(pull.get("head"), MALFORMED_PULL_REQUEST)
    path = _head_repository_path(head)
    source = None if path is None else source_repository(path, own_name)
    branch, sha = head.get("ref"), head.get("sha")
    if (
        source is None
        or not isinstance(branch, str)
        or not isinstance(sha, str)
        or protocol.COMMIT_PATTERN.fullmatch(sha) is None
    ):
        raise _malformed(MALFORMED_PULL_REQUEST)
    return branch, sha, source


def _merge_commit(pull: dict[str, object]) -> str | None:
    """The merge commit of a merged pull request, `None` for an open or closed one: REST also
    names a test-merge commit there, which is no merge."""
    if "merged_at" not in pull:
        raise _malformed(MALFORMED_PULL_REQUEST)
    if pull["merged_at"] is None:
        return None
    _timestamp(pull["merged_at"], MALFORMED_PULL_REQUEST)
    sha = pull.get("merge_commit_sha")
    if not isinstance(sha, str) or protocol.COMMIT_PATTERN.fullmatch(sha) is None:
        raise _malformed(MALFORMED_PULL_REQUEST)
    return sha


def _changed_files(pull: dict[str, object]) -> int:
    count = pull.get("changed_files")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise _malformed(MALFORMED_PULL_REQUEST)
    return count


def _base(pull: dict[str, object]) -> tuple[str, str, str]:
    """The target branch, and the default branch and name of the base repository."""
    base = _object(pull.get("base"), MALFORMED_PULL_REQUEST)
    repository = _object(base.get("repo"), MALFORMED_PULL_REQUEST)
    target, default_branch = base.get("ref"), repository.get("default_branch")
    own_name = repository.get("full_name")
    if (
        not isinstance(target, str)
        or not isinstance(default_branch, str)
        or not protocol.is_safe_branch_name(default_branch)
        or not isinstance(own_name, str)
    ):
        raise _malformed(MALFORMED_PULL_REQUEST)
    return target, default_branch, own_name


def landing(value: object, source_repository: SourceRepository) -> forge.Landing:
    pull = _object(value, MALFORMED_PULL_REQUEST)
    target, default_branch, own_name = _base(pull)
    branch, head_sha, source = _head(pull, source_repository, own_name)
    number, title, body = _number_title_body(pull, MALFORMED_PULL_REQUEST)
    login = _author_login(pull)
    merge_commit = _merge_commit(pull)
    return forge.Landing(
        number,
        login,
        body,
        source,
        branch,
        target,
        merge_commit,
        title,
        head_sha,
        github_issue_payload.is_dependency_bot(login),
        _changed_files(pull),
        default_branch,
    )


def reopened_at(events: Iterable[object]) -> datetime | None:
    """The newest `reopened` event among an item's `events`, or `None` when it never was."""
    reopened: list[datetime] = []
    for value in events:
        event = _object(value, _MALFORMED_EVENT)
        kind = event.get("event")
        if not isinstance(kind, str):
            raise _malformed(_MALFORMED_EVENT)
        if kind == "reopened":
            reopened.append(
                datetime.fromisoformat(_timestamp(event.get("created_at"), _MALFORMED_EVENT))
            )
    return max(reopened, default=None)


def closed_issue(value: object) -> tuple[forge.ClosedIssue, str] | None:
    """`value` and its own `closed_at`, or `None` for a pull request."""
    row = _object(value, _MALFORMED_CLOSED_ISSUE)
    number = row.get("number")
    title = row.get("title")
    closed_at = row.get("closedAt")
    is_pull_request = row.get("isPullRequest")
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or number < 1
        or not isinstance(title, str)
        or not isinstance(closed_at, str)
        or protocol.RFC3339_TIMESTAMP_PATTERN.fullmatch(closed_at) is None
        or not isinstance(is_pull_request, bool)
    ):
        raise _malformed(_MALFORMED_CLOSED_ISSUE)
    return None if is_pull_request else (forge.ClosedIssue(number, title), closed_at)
