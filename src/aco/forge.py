"""The forge port: repository identity, typed failures, and the read/write surface.

`ForgeReader`/`ForgeWriter` are the contract that `github.GitHubForge` and
`state_board.StateRefBoard` both implement. An adapter that cannot perform an
operation raises `ForgeUnsupportedError`. `RulingSearch` is a port apart from
them: it searches ruling items across the owners a query names, where they are
bound to one repository. `BoardProbe` is the other: it tells whether an issue,
or a repository's newest one, changed since a token. `cmd_land` depends on `GitHubForge`
directly, `cmd_item` on `StateRefBoard`, and `claim_release` on both, so a
further forge needs its own contract for them first.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from . import board_config, forge_records, items
from .body import ItemKind, Storage
from .protocol import ClaimError, terminal_text


class ForgeError(ClaimError):
    """An unclassified forge failure."""


class ForgeUnsupportedError(ForgeError):
    """The forge cannot perform this operation at all."""


class ForgePermissionDeniedError(ForgeError):
    """The forge refused the operation as an authorization failure."""


class ForgeNotFoundError(ForgeError):
    """The forge reports that the named subject does not exist."""


class ForgeTransientError(ForgeError):
    """The forge failed in a way a retry might not."""


class ForgeRateLimitedError(ForgeTransientError):
    """The forge refused the call under a rate limit; its message says which and when it
    ends. `resets_at` is that time, `None` when none was read."""

    def __init__(self, message: str, resets_at: datetime | None = None) -> None:
        super().__init__(message)
        self.resets_at = resets_at


class ForgeMalformedResponseError(ForgeError):
    """The forge's response could not be parsed into the expected shape."""


class ForgeRepositoryRenamedError(ForgeError):
    """An answer names the run's repository by the name GitHub now gives it,
    so the canonical remote still spells the old one."""

    def __init__(self, stale: str, current: str) -> None:
        super().__init__(
            f"GitHub renamed {stale} to {current}; point the canonical remote at {current}"
        )


class ForgeMergeConflictError(ForgeError):
    """`merge_landing` refused a pinned merge because the pull request
    changed since its head sha was read (HTTP 409): `aco land`'s own
    preflight already proved every other precondition, so a caller re-reads
    and re-runs rather than merging a commit it never actually validated."""


class ForgeMergeRefusedError(ForgeError):
    """`merge_landing`'s pinned merge was refused outright (HTTP 405)
    -- a rule, a required review, an unmergeable state: the forge's
    own message is the reason, kept apart from a moved head, whose repair
    is a re-run."""


class ForgeMergeInProgressError(ForgeError):
    """`merge_landing`'s pinned merge was refused because GitHub is still
    performing an earlier one (HTTP 405, "Merge already in progress"): the
    pull request will merge on its own, and a re-run finishes the landing."""


class ForgeMergeUnansweredError(ForgeError):
    """`merge_landing`'s pinned merge failed with a server error (HTTP 5xx):
    GitHub may have merged the pull request anyway, which only a read of the
    pull request tells."""


class ForgeEnqueueHeadMovedError(ForgeError):
    """`enqueue_pull_request` was refused because the pull request's head is no
    longer the commit the caller pinned: the caller re-reads and decides again
    rather than queueing a commit it never validated."""


class ForgePartialCreationError(ForgeError):
    """The forge created issue `created`, but `step` did not finish it.

    The issue already exists, so a caller's refusal must name it and what is
    left rather than read as "nothing created". `step` is the
    failed step as a verb phrase, `partial_write`'s own `failed` value.
    """

    def __init__(self, message: str, *, created: int, step: str) -> None:
        self.created = created
        self.step = step
        super().__init__(message)


class ForgeIssueTypeNotSetError(ForgePartialCreationError):
    """GitHub created issue `created` without the organization's issue type
    `type_name` it was asked for: its REST create drops the type silently
    when the caller lacks push access."""

    def __init__(self, *, created: int, type_name: str) -> None:
        self.type_name = type_name
        super().__init__(
            f"created #{created} but GitHub did not set its type {type_name}",
            created=created,
            step=f"set #{created}'s type {type_name}",
        )


class ForgePartialChildCreationError(ForgePartialCreationError):
    """`cut` created `created` under `parent`, but `step` failed to finish
    recording it there.

    Not atomic across `create_child`'s own two writes (the issue and its
    sub-issue relation), nor across `create_child` and the later block
    rewrite -- but a repeat is safe: re-run the same cut and it
    adopts the child -- an orphan open issue with no recorded parent, exactly
    what a failed relation write leaves behind -- instead of risking a
    second one, finishing whichever `step` failed. Raised by the GitHub
    adapter when its own relation write fails, and reused by
    `cmd_cut.run` when the later block rewrite fails -- one type, so both
    failures recover the same way. `item new --parent` meets the same error
    through `create_child` but reports a by-hand recovery (ITEM-32), never
    a re-run.
    """

    def __init__(
        self,
        *,
        child: int,
        parent: int,
        step: str,
        cause: Exception,
        storage: Storage = Storage.GITHUB,
    ) -> None:
        self.parent = parent
        self.cause = cause
        super().__init__(
            f"created {items.item_label(child, storage)} but failed to {step}: {cause}",
            created=child,
            step=step,
        )


_UNKNOWN_EDITOR = "an unknown editor"
_UNKNOWN_TIME = "an unknown time"
_FOREIGN_TEXT_LIMIT = 80


def _shown(foreign_text: str) -> str:
    """`foreign_text` -- a login, a time, a failure's words -- as one bounded
    printable piece of a sentence: escaped as `terminal_text` shows it, then cut."""
    printable = terminal_text(foreign_text)
    if len(printable) <= _FOREIGN_TEXT_LIMIT:
        return printable
    return printable[: _FOREIGN_TEXT_LIMIT - 1] + "…"


class ForgeBodyCheckError(ForgeError):
    """The forge's check of a body write answers something other than a clean write:
    `ForgeBodyWrittenError` after the write, `ForgeBodyNotWrittenError` before it."""


class ForgeBodyWrittenError(ForgeBodyCheckError):
    """The forge wrote the item's body, and the check after the write found
    this: the answer names what the edit history shows of the write."""


class ForgeBodyNotWrittenError(ForgeBodyCheckError):
    """The forge's check before the write stopped it: nothing was written."""

    def __init__(self, number: int, message: str) -> None:
        self.number = number
        super().__init__(f"#{number} body not written: {message}")


class ForgeBodyChangedError(ForgeBodyNotWrittenError):
    """The body is not the one aco read, or differs from its newest edit revision with no
    transfer after it. `recorded` is true when the change is a revision aco had not read,
    false when GitHub changed the body without recording one; `edited_at` and `editor`
    belong to the newest revision, as GitHub gives them."""

    def __init__(
        self, number: int, edited_at: str | None, editor: str | None, *, recorded: bool
    ) -> None:
        self.edited_at: str = edited_at if edited_at is not None else _UNKNOWN_TIME
        self.editor: str = editor if editor is not None else _UNKNOWN_EDITOR
        self.recorded = recorded
        foreign = f"{_shown(self.editor)} at {_shown(self.edited_at)}"
        if recorded:
            message = f"changed by {foreign} after aco read it; read it again and repeat the change"
        else:
            message = (
                f"it differs from its newest revision by {foreign} without a revision of its own; "
                f"restore that revision first: aco item edit {number} --restore-revision"
            )
        super().__init__(number, message)


class ForgeBodyUnreadError(ForgeBodyNotWrittenError):
    """The edit history, read before the write, could not be read; `cause` says why."""

    def __init__(self, number: int, cause: str) -> None:
        self.cause = cause
        super().__init__(number, f"its edit history could not be read ({_shown(cause)})")


class ForgeBodyOverwrittenError(ForgeBodyWrittenError):
    """The edit history shows a change this write did not read: after it
    (`kept` false, this write lost) or before it (`kept` true, this write
    stands and the change is only in the history). `edited_at` and `editor`
    belong to that foreign revision, as GitHub gives them."""

    def __init__(self, number: int, edited_at: str, editor: str | None, *, kept: bool) -> None:
        self.number = number
        self.edited_at = edited_at
        self.editor: str = editor if editor is not None else _UNKNOWN_EDITOR
        self.kept = kept
        foreign = f"{_shown(self.editor)} at {_shown(edited_at)}"
        if kept:
            message = (
                f"#{number} body written over a change by {foreign} "
                "aco had not read; that change is only in the edit history"
            )
        else:
            message = f"#{number} body written, but overwritten in the meantime by {foreign}"
        super().__init__(message)


class ForgeBodyNotVerifiedError(ForgeBodyWrittenError):
    """The body was written, and the edit history does not show whether it
    stands; `cause` says why."""

    def __init__(self, number: int, cause: str) -> None:
        self.number = number
        self.cause = cause
        super().__init__(f"#{number} body written, not verified ({_shown(cause)})")


@dataclass(frozen=True)
class RepositoryId:
    """A repository's identity: the port owns this shape, an adapter owns its syntax."""

    host: str
    namespace: tuple[str, ...]
    name: str

    @property
    def path(self) -> str:
        return "/".join((*self.namespace, self.name))

    def __str__(self) -> str:
        return self.path


class ItemState(StrEnum):
    """A referenced work item's state, as seen from one repository."""

    OPEN = "open"
    CLOSED = "closed"
    MISSING = "missing"


@dataclass(frozen=True)
class ItemReference:
    """One referenced number, read once.

    `is_landing` says whether that number is a pull request rather than a
    plain issue, so a caller that must tell the two apart (`check`)
    distributes on this single read instead of probing with `landing`, which
    fails unclassified for an issue number. A number that does not exist is
    `MISSING` and no landing. `origin` is the foreign issue this item binds
    to (`FORGE#N`): populated from `record.origin`
    under `state-ref`, always `None` under `github` -- a GitHub issue is
    never itself bound to another forge's issue.
    `author_is_member` says whether a member of the repository wrote the item,
    by the same rule as the board listing; the default is a stranger's.
    `labels` are the item's label names under `github`; state-ref keeps them in
    its block's `[record]`, so it leaves them empty.
    `parent` is the item's parent, in whichever repository it sits, as the same read carries it.
    `kind` is the item's issue type under `github`, `None` when it has none.
    """

    state: ItemState
    title: str | None = None
    body: str | None = None
    is_landing: bool = False
    origin: str | None = None
    author_is_member: bool = False
    labels: tuple[str, ...] = ()
    parent: forge_records.IssueReference | None = None
    kind: ItemKind | None = None


@dataclass(frozen=True)
class ClosedIssue:
    """One issue closed at or after a caller's cutoff: only the number and
    title `item new`'s and `cut`'s twin search compares."""

    number: int
    title: str


@dataclass(frozen=True)
class RulingItem:
    """One issue, open or closed, that a search for rulings found, with the
    body as the forge's index holds it; `repository` is `OWNER/REPO`."""

    repository: str
    number: int
    title: str
    body: str
    author_is_member: bool


@dataclass(frozen=True)
class RulingHits:
    """The first hits of a search for rulings, in the forge's best-match order,
    and the `total` the forge counts for the query. `complete` is False when the
    forge marked the result incomplete."""

    items: tuple[RulingItem, ...]
    total: int
    complete: bool


class RulingSearch(Protocol):
    """A search for ruling items across the owners a query names, apart from
    `ForgeReader`, which is bound to one repository."""

    def read_hits(self, query: str) -> RulingHits:
        """The first hundred hits of `query`, which may use the forge's grouped
        form, in one request. Raises `ForgeError` when the forge cannot answer."""
        ...


@dataclass(frozen=True)
class ProbeTarget:
    """What `BoardProbe` asks about: issue `number` of `repository` (`OWNER/REPO`),
    or, with no `number`, the repository's most recently updated issue."""

    repository: str
    number: int | None = None


@dataclass(frozen=True)
class ProbeAnswer:
    """`changed` is whether the target differs from the one `token` stood for;
    `token` stands for the target as it is now, to hand back as it is. `closed` is
    whether the answered issue is closed; a repository target never is."""

    changed: bool
    token: str
    closed: bool = False


class BoardProbe(Protocol):
    """A cheap question whether anything changed since a token, apart from
    `ForgeReader`: it spans the repositories a board's items are blocked by."""

    def changed_since(self, target: ProbeTarget, token: str | None) -> ProbeAnswer:
        """The forge's answer for `target`; without a `token` the answer is
        changed. Raises `ForgeError` when the forge cannot answer."""
        ...


@dataclass(frozen=True)
class ChangedFile:
    path: str
    previous_path: str | None


@dataclass(frozen=True)
class ListingReading:
    head_sha: str
    changed_files: int


@dataclass(frozen=True)
class PullRequestChanges:
    before: ListingReading
    after: ListingReading
    files: tuple[ChangedFile, ...]


@dataclass(frozen=True)
class Landing:
    """One pull/merge request read for its own sake, not for the board's stages.

    `merge_commit` is the sha GitHub itself recorded as the merge (`None` until the pull request is
    `merged`, which is whether it is set): `release --merged`'s own authority for what
    this landing closes is that commit's own trailer block,
    never this same read's mutable `body` -- a fixer can (and once did,
    Befund 41) edit the body after the merge without touching what actually
    landed. `title` heads the squash commit `aco land` composes.
    `head_sha` is the pull request's head commit; once `merged`, the
    forge keeps it at the head that landed, the one tip a squashed lane is
    cleaned up by. `changed_files` is the count of changed files it reports and
    `default_branch` the default branch of its base repository.
    """

    number: int
    author: str
    body: str
    source_repository: RepositoryId
    source_branch: str
    target_branch: str
    merge_commit: str | None
    title: str
    head_sha: str
    author_is_dependency_bot: bool
    changed_files: int
    default_branch: str

    @property
    def merged(self) -> bool:
        return self.merge_commit is not None

    @property
    def targets_default_branch(self) -> bool:
        return self.target_branch == self.default_branch

    @property
    def listing_reading(self) -> ListingReading:
        return ListingReading(self.head_sha, self.changed_files)


@dataclass(frozen=True)
class MergedPullRequest:
    """A pull request the forge merged, through the merge queue or not."""

    merge_commit: str


@dataclass(frozen=True)
class QueuedPullRequest:
    """An open pull request with an entry in the merge queue."""


@dataclass(frozen=True)
class UnqueuedPullRequest:
    """An open pull request with no queue entry. `removal_reason` is GitHub's own
    reason (`failed_checks`, ...) for the latest queue removal on its timeline,
    `None` where none is recorded: never queued, or dropped without an event."""

    removal_reason: str | None


@dataclass(frozen=True)
class ClosedPullRequest:
    """A pull request closed without a merge, `removal_reason` as for `UnqueuedPullRequest`."""

    removal_reason: str | None


MergeQueueState = MergedPullRequest | QueuedPullRequest | UnqueuedPullRequest | ClosedPullRequest


@dataclass(frozen=True)
class BranchMergeRules:
    """What the rules applying to one branch say about merging into it, read once:
    whether a `merge_queue` rule applies, and the merge methods each other rule allows,
    one set per rule."""

    requires_merge_queue: bool
    merge_methods: tuple[frozenset[board_config.MergeMethod], ...]


# GitHub's own open vocabularies for a pull request's `mergeable_state` and a
# completed check run's `conclusion` (`aco land`'s preflight):
# each is owned by GitHub, can grow a new value without this tool's notice,
# and every value but the one this tool branches on is only ever echoed
# verbatim into a refusal -- never enumerated as a closed `StrEnum`, which
# would refuse a legitimate answer this tool has simply never seen before.
MERGEABLE_STATE_CLEAN = "clean"
MERGEABLE_STATE_UNKNOWN = "unknown"
CHECK_CONCLUSION_SUCCESS = "success"
CHECK_CONCLUSION_SKIPPED = "skipped"
CHECK_CONCLUSIONS_PASSING = frozenset({CHECK_CONCLUSION_SUCCESS, CHECK_CONCLUSION_SKIPPED})
CHECK_CONCLUSIONS_NOT_FAILED = CHECK_CONCLUSIONS_PASSING | {"neutral"}


@dataclass(frozen=True)
class CheckRun:
    """One CI check GitHub reports against a commit (`commit_checks`):
    `conclusion` is `None` while
    the check has not reached `status: "completed"`, GitHub's own
    conclusion string (`CHECK_CONCLUSION_SUCCESS` or another) once it has."""

    name: str
    conclusion: str | None


@dataclass(frozen=True)
class LandingReadiness:
    """Every fact `aco land`'s preflight judges before its first write,
    read once so a race between this read and the merge
    itself is caught by the pinned `head_sha` rather than assumed away.
    `mergeable_state` is GitHub's own string (compare against
    `MERGEABLE_STATE_CLEAN`)."""

    number: int
    open: bool
    draft: bool
    head_sha: str
    mergeable_state: str
    checks: tuple[CheckRun, ...]


@dataclass(frozen=True)
class ItemRelations:
    """The relations the forge records around one item: the issues that block it and its
    sub-issues, open or closed, in this repository or another. An adapter may hold the refusal
    of a stored blocker list it cannot read in place of the list, so a reader of the children
    alone never meets it (the state-ref adapter does) and no reader of the blockers sees an
    empty list in its place; a malformed forge answer refuses the whole read."""

    _blockers: tuple[forge_records.IssueDependency, ...] | ClaimError = ()
    children: forge_records.ChildList = ()

    def blockers(self) -> tuple[forge_records.IssueDependency, ...]:
        if isinstance(self._blockers, ClaimError):
            raise self._blockers
        return self._blockers


class BoardSource(Protocol):
    """The read surface `board_read.build_board` actually calls: the repository identity, whether
    it lists pull requests, and the board list operations, not every
    `ForgeReader` operation. Every `ForgeReader` already satisfies it
    structurally; a board-only fake needs nothing more.
    """

    @property
    def repository(self) -> RepositoryId: ...

    @property
    def requests(self) -> int:
        """Every call this adapter has made so far through its one counted
        chokepoint (`GitHubForge._run`; a fake's own equivalent) -- read once
        a `board` run's reads are all in, never reset mid-run, so it always
        answers "how many round trips did this cost"."""
        ...

    @property
    def lists_pull_requests(self) -> bool:
        """This adapter can list open and merged pull requests; a source that
        cannot has no landed signal for a board row."""
        ...

    def list_open_board_issues(self) -> tuple[forge_records.Issue, ...]: ...

    def list_open_board_pull_requests(self) -> tuple[forge_records.PullRequest, ...]: ...

    def list_recent_merged_board_pull_requests(
        self, since: datetime
    ) -> tuple[forge_records.PullRequest, ...]: ...

    def board_relations(self, numbers: Iterable[int]) -> Mapping[int, ItemRelations]:
        """The blockers and sub-issues of each of `numbers`; every number is answered, none
        dropped silently. Nothing asked costs no round trip."""
        ...

    def reopened_at(self, numbers: Iterable[int]) -> Mapping[int, datetime | None]:
        """When each of `numbers` was last reopened, `None` for one never
        reopened; every number is answered, none dropped silently. Nothing
        asked costs no round trip."""
        ...


class ForgeReader(BoardSource, Protocol):
    def item_reference(self, number: int) -> ItemReference: ...

    def landing(self, number: int) -> Landing: ...

    def find_landing(self, number: int) -> Landing | None:
        """The pull request numbered `number`, `None` when the repository has none (an issue, or
        no such number)."""
        ...

    def pull_request_changes(self, detail: Landing) -> PullRequestChanges: ...

    def parent_issue(self, number: int) -> forge_records.ParentIssue | None: ...

    def file_at_commit(self, path: Path, sha: str) -> str | None:
        """The text of repository-relative `path` at commit `sha`, `None` when that commit
        carries no such file."""
        ...

    def list_recently_closed_issues(self, since: datetime) -> tuple[ClosedIssue, ...]:
        """Every issue closed at or after `since`, never a pull request --
        the closed half of the twin search."""
        ...

    def newest_labelled_issues(self, label: str) -> tuple[forge_records.Issue, ...]:
        """The newest issues carrying `label`, open or closed, newest first, never a
        pull request; one page of them, the newest hundred under `github`. Each carries its
        open state (`is_open`), which `recurring_audit`'s verdict reads."""
        ...


class ItemBodyWriter(Protocol):
    """The write of one item's body, which an adapter of the forge writer port overrides by name."""

    def update_item_body(self, number: int, body: str, *, replacing: str) -> None:
        """Writes `body` as item `number`'s body; `replacing` is the text the write
        replaces, as the caller read it."""
        ...


class ForgeWriter(ForgeReader, ItemBodyWriter, Protocol):
    """`ForgeReader` plus every operation that mutates forge state."""

    def link_child(self, parent: int, child: int) -> None: ...

    def create_issue(self, *, title: str, body: str, kind: ItemKind) -> int:
        """A fresh issue of `kind`, linked to no parent (`item new`);
        `create_child` is the same write plus the parent relation."""
        ...

    def create_child(self, *, parent: int, title: str, body: str, kind: ItemKind) -> int: ...

    def add_label(self, number: int, label: str) -> None:
        """Sets `label` on item `number`, creating it when the repository lacks
        it; raises when the forge's answer does not show it set."""
        ...

    def remove_label(self, number: int, label: str) -> None:
        """Takes `label` off item `number`; a label the item does not hold is
        already removed."""
        ...

    def set_item_kind(self, number: int, kind: ItemKind) -> None:
        """Retype existing item `number` to `kind` -- `item new --parent`
        turning the Task it is about to give a first child into a Container,
        and `item edit --kind`; raises when the forge did not
        take the type."""
        ...


@dataclass(frozen=True)
class NewestRevision:
    """What an item's edit history gives `item edit --restore-revision`: the `text` of its
    newest revision, none when it has none or that one was deleted, and whether the item was
    transferred after it."""

    text: str | None
    transferred_after: bool


class BodyRevisionReader(Protocol):
    """The port of a forge that keeps an edit history; `ForgeWriter` stays without it, since
    `state-ref` keeps none."""

    def newest_body_revision(self, number: int) -> NewestRevision:
        """Reads item `number`'s newest edit revision."""
        ...


def item_relations(source: BoardSource, number: int) -> ItemRelations:
    """The relations of the one item `number`, read as a board read of one."""
    return source.board_relations([number])[number]
