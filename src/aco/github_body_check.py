"""Writing one item's body on GitHub: the read before the write refuses an issue body
GitHub changed, and the edit history read after it checks the write."""

import json
from dataclasses import dataclass
from datetime import datetime

from . import forge, github_body_write, github_graphql, protocol
from .protocol import ClaimError
from .untyped_data import is_table

_FEWER_THAN_TWO = "the edit history holds fewer than two revisions"
_DELETED = "a revision in the edit history was deleted"
_NOT_SHOWN = "the edit history does not show this write"


def _same_text(first: str, second: str) -> bool:
    """Whether two reads of one body agree; REST and GraphQL differ in line endings alone."""
    return first.replace("\r\n", "\n") == second.replace("\r\n", "\n")


def _usable_newest(read: github_graphql.ItemBodyRead) -> github_graphql.BodyRevision | None:
    """The newest revision of `read`, none when the item has none or it was deleted."""
    newest = read.newest
    return None if newest is None or newest.deleted else newest


def _transferred_after(
    read: github_graphql.ItemBodyRead, newest: github_graphql.BodyRevision
) -> bool:
    """Whether the item was transferred after `newest`: GitHub rewrote its body then and
    recorded no revision."""
    if read.transferred_at is None:
        return False
    return datetime.strptime(read.transferred_at, protocol.RFC3339_TIMESTAMP_FORMAT) > (
        datetime.strptime(newest.edited_at, protocol.RFC3339_TIMESTAMP_FORMAT)
    )


def _changed(
    number: int, newest: github_graphql.BodyRevision | None, *, recorded: bool
) -> forge.ForgeBodyChangedError:
    if newest is None:
        return forge.ForgeBodyChangedError(number, None, None, recorded=recorded)
    return forge.ForgeBodyChangedError(number, newest.edited_at, newest.editor, recorded=recorded)


def check_before_write(
    number: int, read: github_graphql.ItemBodyRead, replacing: str, body: str
) -> forge.ForgeBodyChangedError | None:
    """What the read before a write of `body` over `replacing` shows: `None` to write, the
    refusal to raise otherwise. A pull request body is written. An issue body is refused
    when it is not the one aco read (`replacing`), or when it differs from its newest
    revision with no transfer after it, unless `body` is that revision."""
    if not read.is_issue:
        return None
    newest = _usable_newest(read)
    if not _same_text(read.body, replacing):
        return _changed(number, newest, recorded=True)
    if (
        newest is None
        or _same_text(read.body, newest.text)
        or _same_text(body, newest.text)
        or _transferred_after(read, newest)
    ):
        return None
    return _changed(number, newest, recorded=False)


def read_before_write(fetch: github_graphql.FetchBlock, number: int) -> github_graphql.ItemBodyRead:
    """The one read before a write: item `number`'s body, newest revision and last transfer.
    A failed read is `ForgeBodyUnreadError`; nothing was written."""
    try:
        return github_graphql.read_batched(
            github_graphql.ITEM_BODY_READ, [number], fetch=fetch, concurrency=1
        )[number]
    except ClaimError as error:
        raise forge.ForgeBodyUnreadError(number, str(error)) from error


def read_newest_revision(fetch: github_graphql.FetchBlock, number: int) -> forge.NewestRevision:
    """Item `number`'s newest usable revision, for `item edit --restore-revision`."""
    read = read_before_write(fetch, number)
    newest = _usable_newest(read)
    if newest is None:
        return forge.NewestRevision(None, transferred_after=False)
    return forge.NewestRevision(newest.text, _transferred_after(read, newest))


def _judged_by_the_write(
    number: int,
    written: str,
    newest: github_graphql.BodyRevision,
    earlier: github_graphql.BodyRevision | None,
) -> forge.ForgeBodyWrittenError | None:
    """The write judged by itself: it must be the newest revision, else the one before it."""
    if newest.text == written:
        return None
    if earlier is not None and earlier.text == written:
        return forge.ForgeBodyOverwrittenError(number, newest.edited_at, newest.editor, kept=False)
    return forge.ForgeBodyNotVerifiedError(number, _NOT_SHOWN)


def _written_over_a_change(earlier: github_graphql.BodyRevision, before: str | None) -> bool:
    """Whether `earlier`, the revision before the write, is a change aco had not read: one
    that differs from `before`, or any live one when the newest revision read was deleted."""
    return not earlier.deleted and (before is None or not _same_text(earlier.text, before))


def judge_write(
    number: int,
    written: str,
    before: str | None,
    revisions: tuple[github_graphql.BodyRevision, ...],
) -> forge.ForgeBodyWrittenError | None:
    """What the newest two `revisions` (newest first) show of the write that answered
    `written` over an item whose newest revision held `before`, none when that revision was
    deleted (the body aco read stands for an item with no revision): `None` when the write is
    the newest and replaced `before`; otherwise the answer to raise."""
    if not revisions:
        return forge.ForgeBodyNotVerifiedError(number, _FEWER_THAN_TWO)
    newest = revisions[0]
    earlier = revisions[1] if len(revisions) > 1 else None
    if newest.deleted:
        return forge.ForgeBodyNotVerifiedError(number, _DELETED)
    if before is not None:
        if earlier is None:
            return forge.ForgeBodyNotVerifiedError(number, _FEWER_THAN_TWO)
        if earlier.deleted:
            return forge.ForgeBodyNotVerifiedError(number, _DELETED)
    if newest.text == written and earlier is not None and _written_over_a_change(earlier, before):
        return forge.ForgeBodyOverwrittenError(number, earlier.edited_at, earlier.editor, kept=True)
    return _judged_by_the_write(number, written, newest, earlier)


def _written_body(answer: str) -> str:
    """The `body` the PATCH answered, `null` read as empty."""
    try:
        value = json.loads(answer)
    except json.JSONDecodeError as error:
        raise forge.ForgeMalformedResponseError(
            "GitHub returned invalid body write answer JSON"
        ) from error
    if not is_table(value) or "body" not in value:
        raise forge.ForgeMalformedResponseError("GitHub returned a malformed body write answer")
    body = value["body"]
    if not isinstance(body, str | None):
        raise forge.ForgeMalformedResponseError("GitHub returned a malformed body write answer")
    return body or ""


def _before_the_write(read: github_graphql.ItemBodyRead, replacing: str) -> str | None:
    """The text the item held before the write: its newest revision's, `replacing` for a pull
    request or an issue with no revision (GitHub records the body it replaces as the first
    revision), none when the newest revision was deleted."""
    if not read.is_issue or read.newest is None:
        return replacing
    newest = _usable_newest(read)
    return None if newest is None else newest.text


@dataclass(frozen=True)
class BodyEdit:
    """One edit of item `number` of `repository`: the `body` written over the text `replacing`."""

    repository: forge.RepositoryId
    number: int
    body: str
    replacing: str


def write_body_checked(
    run: github_body_write.GitHubRunner, fetch: github_graphql.FetchBlock, edit: BodyEdit
) -> None:
    """Read the item once through `fetch` and raise `check_before_write`'s refusal; else
    send the edit's body through `run`, read the edit history once through `fetch` and
    raise what it shows of the write over its `replacing` (`judge_write`). Anything
    that fails after the PATCH landed is `ForgeBodyNotVerifiedError`."""
    number = edit.number
    read = read_before_write(fetch, number)
    refusal = check_before_write(number, read, edit.replacing, edit.body)
    if refusal is not None:
        raise refusal
    answer = github_body_write.patch_item_body(run, edit.repository, number, edit.body)
    try:
        written = _written_body(answer)
        history = github_graphql.read_batched(
            github_graphql.EDIT_HISTORY_READ, [number], fetch=fetch, concurrency=1
        )
    except ClaimError as error:
        raise forge.ForgeBodyNotVerifiedError(number, str(error)) from error
    judgement = judge_write(
        number, written, _before_the_write(read, edit.replacing), history[number]
    )
    if judgement is not None:
        raise judgement
