"""What the `item` subcommands and `cut` share (`docs/specs/item.spec.md`): the `--json` `reason`
vocabulary and the refusals and reads more than one subcommand makes."""

import re
import shlex
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import cast

from . import (
    body,
    forge,
    forge_records,
    inbox,
    item_attempt,
    item_target,
    items,
    protocol,
    report,
    state_board,
)
from .session import RunContext


class ItemReason(StrEnum):
    """`aco item`'s own `--json` `reason` vocabulary, shared across its four
    subcommands (`docs/specs/item.spec.md`): `created`/`edited`/
    `closed`/`shown` name each subcommand's own success; `unchanged`, an
    `item edit` whose value or body is already stored, which writes nothing;
    `stale`, a whole-body `item edit` whose `--base` is no longer the item's
    body hash. `body_invalid` covers only `item new`'s and `item edit`'s own piped-body shape check
    (`body_shape_defects`, the same check `check -` runs), carrying
    `defects` the same way (`cmd_check._CheckReason`); `partial_write`
    only a GitHub issue `item new` created but could not type or record under
    its `--parent`, or a written issue whose label was not set, `cut`'s own shape.
    Every other refusal -- a
    `storage = "github"` command, a missing item or parent, a possible twin,
    a pull request target, or a live claim still
    on the item -- is `precondition_failed`, this command family's single
    generic bucket."""

    CREATED = "created"
    EDITED = "edited"
    UNCHANGED = "unchanged"
    CLOSED = "closed"
    SHOWN = "shown"
    PRECONDITION_FAILED = "precondition_failed"
    STALE = "stale"
    BODY_INVALID = "body_invalid"
    PARTIAL_WRITE = "partial_write"


def refuse_item_body_invalid(defects: tuple[str, ...], *, as_json: bool) -> int:
    return report.refuse(
        ItemReason.BODY_INVALID, defects[0], as_json=as_json, defects=list(defects)
    )


def body_shape_defects(
    raw_body: str, *, storage: body.Storage = body.Storage.GITHUB
) -> tuple[str, ...]:
    """`item edit`'s own accessor onto `body.body_shape_check`:
    only the defect sentences, never the verdict `check
    <item>` and `check -` read for their own `--json` `reason`."""
    return body.body_shape_check(raw_body, storage=storage).defects


def context_of_repository(context: RunContext, repository: forge.RepositoryId | None) -> RunContext:
    """Where an item of `repository` is created, read or written: this checkout, or, when
    `repository` is another one, that repository's checkout on this machine, found by the
    discovery the MCP tools use, under its own storage and rules."""
    if repository is None or repository.path == context.remote_repository_id.path:
        return context
    return inbox.context_in_checkout_of(inbox.discovered(), repository.path)


def names_another_repository(context: RunContext, target: item_target.ItemTarget) -> bool:
    """Whether `target` sits outside the repository the command runs in. Asking it of a
    qualified name reads that repository first, which judges `--repo` for this checkout."""
    return target.repository is not None and target.repository.path != context.repository_id.path


def context_of_item(context: RunContext, target: item_target.ItemTarget) -> RunContext:
    """The context `target` is read and written in: `context` for an item of the repository
    the command runs in, else `context_of_repository`'s."""
    if not names_another_repository(context, target):
        return context
    return context_of_repository(context, target.repository)


def state_ref_board(context: RunContext) -> state_board.StateRefBoard:
    """`context`'s own forge as the state-ref board, for an item command
    that has already refused every other storage pin: under `state-ref`
    `session.build_forge` builds exactly `session._state_ref_forge`'s board, so the cast is
    honest, not a suppression -- the same narrowing `RunContext.forge_writer`
    performs for the generic writing surface."""
    return cast(state_board.StateRefBoard, context.forge)


def refuse_an_unreadable_relative(
    client: state_board.StateRefBoard, number: int, *, with_parent: bool
) -> None:
    """Refuses by the lowest id while one of `number`'s children -- the same
    children the board counts, an unreadable item that may be one included
    (ITEM-54) -- or, `with_parent`, its parent does not read
    (ITEM-53): a single-item write decides with those alone, so
    each is read through the one narrow `item_references` read, and an
    unrelated malformed item never blocks the write. `parent_number` refuses
    a parent `items/` lacks (PIN-16) here too, before the write rather than
    after it."""
    children = forge_records.local_children(forge.item_relations(client, number).children)
    relatives = {child.number for child in children}
    parent = client.parent_number(number) if with_parent else None
    if parent is not None:
        relatives.add(parent)
    client.item_references(sorted(relatives))


class PartialWriteError(protocol.ClaimError):
    """A write that stands but did not finish, carrying `partial_write`'s own structured
    `--json` shape (`written`, `failed`) without a caller parsing the prose
    (mirrors `ask`/`rule`'s own `decide.InvalidTargetError`); `recovery` is the
    caller's own way to finish it."""

    def __init__(self, message: str, *, written: int, failed: str, recovery: str) -> None:
        self.written = written
        self.failed = failed
        super().__init__(f"{message}; {recovery}")

    @classmethod
    def after_forge(
        cls, error: forge.ForgePartialCreationError, *, recovery: str
    ) -> PartialWriteError:
        """The error `cut` and `item new` raise for an issue the forge created but
        did not finish."""
        return cls(str(error), written=error.created, failed=error.step, recovery=recovery)


def refuse_partial_write(error: PartialWriteError, reason: StrEnum, *, as_json: bool) -> int:
    return report.refuse(reason, error, as_json=as_json, written=error.written, failed=error.failed)


def label_command(number: int, *labels: str) -> str:
    """The command that sets `labels` on issue `number` by hand."""
    flags = " ".join(f"--add-label {shlex.quote(label)}" for label in labels)
    return f"gh issue edit {number} {flags}"


def add_item_labels(writer: forge.ForgeWriter, number: int, labels: Sequence[str]) -> None:
    """Sets `labels` in order on issue `number`, which is already written; a failure raises
    `PartialWriteError` naming every label still unset."""
    for index, label in enumerate(labels):
        try:
            writer.add_label(number, label)
        except protocol.ClaimError as error:
            unset = labels[index:]
            if len(unset) == 1:
                noun, verb, pronoun = "label", "was", "it"
            else:
                noun, verb, pronoun = "labels", "were", "them"
            named = f"{noun} {' and '.join(unset)}"
            raise PartialWriteError(
                f"#{number} is written, but the {named} {verb} not set: {error}",
                written=number,
                failed=f"set the {named} on #{number}",
                recovery=f"set {pronoun} with {label_command(number, *unset)}",
            ) from error


def attempt_labels(storage: body.Storage, stored_body: str) -> list[str]:
    """The `attempt` label when a write of `stored_body` calls for it, the view of its
    `attempt` table the read across boards lists by. A body without the table, and a
    `state-ref` item, which carries no forge label, call for none."""
    if storage is not body.Storage.GITHUB or not body.carries_block(stored_body):
        return []
    if item_attempt.attempt_table(body.locate_block(stored_body).data) is None:
        return []
    return [item_attempt.ATTEMPT_LABEL]


def label_as_an_attempt(context: RunContext, number: int, stored_body: str) -> None:
    """Sets the `attempt` label on item `number` after a write of `stored_body` that calls
    for it (`attempt_labels`). A failure raises `PartialWriteError`, the write standing."""
    labels = attempt_labels(context.config.storage, stored_body)
    if labels:
        add_item_labels(context.forge_writer, number, labels)


_CONTAINER_KINDS = frozenset({body.ItemKind.CONTAINER})


def open_container(
    open_issues: Iterable[forge_records.Issue],
    number: int,
    storage: body.Storage,
    accepted_kinds: frozenset[body.ItemKind] = _CONTAINER_KINDS,
) -> forge_records.Issue:
    """`number`'s open issue when its type is one of `accepted_kinds` --
    `cut`'s own target and `item new --parent` -- or why it is
    not."""
    target = next((issue for issue in open_issues if issue.number == number), None)
    if target is None:
        raise protocol.ClaimUnavailableError(
            f"{items.item_label(number, storage)} is not an open container"
        )
    if target.kind not in accepted_kinds:
        raise protocol.ClaimUnavailableError(
            f"{items.item_label(number, storage)} is not a container"
        )
    return target


def requested_body_scope(raw: list[str] | None) -> tuple[str, ...] | None:
    """A repeated `--scope` flag's canonical value, or `None` when it was
    never given -- `item new` and `cut` both take an optional
    `--scope`, so this is the one place either turns the raw flag list into
    the same canonical form `protocol.valid_scope` produces for `claim`."""
    return None if raw is None else protocol.valid_scope(raw)


# How far back a closed issue still counts for the twin search:
# a duplicate usually repeats an item closed weeks, not months, ago.
_TWIN_SEARCH_CLOSED_WINDOW = timedelta(days=30)


# Two titles are possible twins when at least this share of their combined
# distinct casefolded words appears in both.
_TWIN_TITLE_WORD_OVERLAP = 0.6


_TITLE_WORD = re.compile(r"\w+")


def _title_words(title: str) -> frozenset[str]:
    return frozenset(_TITLE_WORD.findall(title.casefold()))


def _title_overlap(title: str, other: str) -> float:
    """The share of both titles' combined distinct words they have in
    common; an identical title overlaps fully even without a single word,
    so a re-run is always named as its own earlier run's twin."""
    if other == title:
        return 1.0
    first, second = _title_words(title), _title_words(other)
    combined = first | second
    return len(first & second) / len(combined) if combined else 0.0


def numbered_titles(issues: Iterable[forge_records.Issue]) -> tuple[tuple[int, str], ...]:
    return tuple((issue.number, issue.title) for issue in issues)


def _possible_twin(title: str, candidates: Iterable[tuple[int, str]]) -> int | None:
    """The candidate whose title overlaps `title` most, at least
    `_TWIN_TITLE_WORD_OVERLAP`, the lower number on a tie; `None` when no
    candidate reaches it."""
    hits = [
        (overlap, number)
        for number, other in candidates
        if (overlap := _title_overlap(title, other)) >= _TWIN_TITLE_WORD_OVERLAP
    ]
    return min(hits, key=lambda hit: (-hit[0], hit[1]))[1] if hits else None


def refuse_possible_twin(
    client: forge.ForgeReader,
    title: str,
    open_titles: Iterable[tuple[int, str]],
    *,
    parent: int | None,
    storage: body.Storage,
) -> None:
    """The one twin search `item new` and `cut` run before they create an
    issue: `open_titles` -- every open issue's number and title
    -- and the titles of every issue closed within `_TWIN_SEARCH_CLOSED_WINDOW`,
    never the new issue's own `parent`. A hit refuses by number;
    `--not-a-twin` is the caller's way past it."""
    since = datetime.now(UTC) - _TWIN_SEARCH_CLOSED_WINDOW
    candidates = [
        *open_titles,
        *((issue.number, issue.title) for issue in client.list_recently_closed_issues(since)),
    ]
    twin = _possible_twin(title, (entry for entry in candidates if entry[0] != parent))
    if twin is not None:
        raise protocol.ClaimUnavailableError(
            f"possible twin {items.item_label(twin, storage)}; pass --not-a-twin"
        )
