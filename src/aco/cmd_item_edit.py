"""`aco item edit` (`docs/specs/item.spec.md`): the whole-body replacement against `--base`, the
narrow writes of the block fields in `BLOCK_FIELDS` and of `--now-append`, the narrow
`--kind` write and `--restore-revision`."""

import argparse
import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from . import (
    board_read,
    body,
    decide,
    expectation_grammar,
    forge,
    forge_records,
    items,
    protocol,
    report,
    state_board,
    terminal,
)
from .cmd_item_common import (
    ItemReason,
    PartialWriteError,
    body_shape_defects,
    context_of_item,
    label_as_an_attempt,
    names_another_repository,
    refuse_an_unreadable_relative,
    refuse_item_body_invalid,
    refuse_partial_write,
    state_ref_board,
)
from .item_caller import CALLER_KEY, KIND_KEY, CallerKind
from .session import RunContext


def _as_given(value: str) -> str:
    return value


@dataclass(frozen=True)
class BlockField:
    """A block field a flag sets alone, on `item new` and on `item edit`. `key` is the
    block key, the parsed attribute, the flag's name and the `--json` key; `checked` bounds
    the flag's value and gives what is printed; `block_value` is what the block stores."""

    key: str
    noun: str
    new_help: str
    choices: tuple[str, ...] | None = None
    metavar: str | None = None
    checked: Callable[[str], str] = _as_given
    block_value: Callable[[str], object] = _as_given

    @property
    def flag(self) -> str:
        return f"--{self.key}"


BLOCK_FIELDS = (
    BlockField("size", "size class", "this item's size class; default none", tuple(body.Size)),
    BlockField(
        "whole",
        "whole reason",
        "one sentence justifying this item's own wide scope, stored in its body; "
        "claim/start read it as --whole's own fallback when the call itself names none",
        metavar="REASON",
        checked=body.bounded_whole_reason,
    ),
    BlockField(
        CALLER_KEY,
        "caller kind",
        "the kind of caller this item serves; default unknown",
        tuple(CallerKind),
        block_value=lambda kind: {KIND_KEY: kind},
    ),
)


# `--kind`'s targets: an item turns container with its first child and back to task once
# none is open.
_ITEM_EDIT_KINDS = (body.ItemKind.TASK.value, body.ItemKind.CONTAINER.value)
_NOW_APPEND_FLAG = "--now-append"
_RESTORE_FLAG = "--restore-revision"
_RESTORE_COMMAND = f"item edit {_RESTORE_FLAG}"
_NOW_APPEND_ONLY = (
    "item edit writes only --now-append in another repository; "
    "edit {repository}#{number} from that repository's checkout"
)


def add_edit_flags(edit: argparse.ArgumentParser) -> None:
    """The flags of `item edit` that exclude one another: each narrow write's flag (the
    block fields, `--kind`, `--now-append`), `--restore-revision` and `--base`, the
    whole-body replacement's."""
    one_field = edit.add_mutually_exclusive_group()
    refuses_stdin = "reads no stdin; a piped or redirected body is refused"
    for flag, noun, choices, metavar in (
        *((f.flag, f.noun, f.choices, f.metavar) for f in BLOCK_FIELDS),
        ("--kind", "kind", _ITEM_EDIT_KINDS, None),
    ):
        help_text = f"set only this item's {noun} (any storage); {refuses_stdin}"
        one_field.add_argument(flag, choices=choices, metavar=metavar, help=help_text)
    one_field.add_argument(
        _NOW_APPEND_FLAG,
        metavar="TEXT",
        help=f"append one sentence to this item's now (any storage); {refuses_stdin}",
    )
    one_field.add_argument(
        _RESTORE_FLAG,
        action="store_true",
        help=f"write the item's newest edit revision as its whole body (github); {refuses_stdin}",
    )
    one_field.add_argument(
        "--base",
        metavar="HASH",
        type=expectation_grammar.hash_argument,
        help="the body hash item show --json printed; the stdin body then replaces the whole body",
    )


def appended_now(now: str, text: str) -> str:
    """`now` with `text` after one space, an empty `now` taking `text` alone; a `now` that
    already is `text` or ends with a space and `text` stays as it is."""
    if not now:
        return text
    return now if f" {now}".endswith(f" {text}") else f"{now} {text}"


def _refuse_a_body_on_stdin(command: str) -> None:
    """Refuses, before any write, a body `command` would otherwise drop
    unread: it reads no stdin, so a file or pipe there carrying
    one (`report.stdin_carries_a_body`) is a mistake the person must see."""
    if report.stdin_carries_a_body():
        raise protocol.ClaimUnavailableError(f"{command} reads no stdin; drop the redirect")


def _context_of_edit(parsed: argparse.Namespace, context: RunContext) -> RunContext:
    """The context `item edit` writes its item in. Another repository's item takes
    `--now-append` alone, refused before that repository is looked for."""
    target = parsed.item
    if parsed.now_append is None and names_another_repository(context, target):
        raise protocol.ClaimUnavailableError(
            _NOW_APPEND_ONLY.format(repository=target.repository, number=target.number)
        )
    return context_of_item(context, target)


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item edit ITEM`: with a block field's flag (`BLOCK_FIELDS`), `--now-append` or
    `--kind`, a narrow write of only that one field (both storages); with none, the item's
    whole body replaced from stdin against `--base`, the hash `item show --json` printed,
    or with `--restore-revision` its newest edit revision written as its whole body. Every
    refusal is `precondition_failed` except a malformed piped body (`body_invalid`, with
    `check -`'s own `defects`), a stale base (`stale`), a write the forge's check answers
    (ITEM-76) and a written body whose attempt label failed (`partial_write`). An item of
    another repository takes `--now-append` alone (ITEM-111), under that repository's own
    storage, rules and lock."""
    try:
        context = _context_of_edit(parsed, context)
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=parsed.json)
    for field in BLOCK_FIELDS:
        if getattr(parsed, field.key) is not None:
            return _cmd_item_edit_field(parsed, context, field)
    if parsed.now_append is not None:
        return _cmd_item_edit_now_append(parsed, context)
    if parsed.kind is not None:
        return _cmd_item_edit_kind(parsed, context)
    if parsed.restore_revision:
        return _cmd_item_edit_restore(parsed, context)
    return _cmd_item_edit_body(parsed, context)


def _cmd_item_edit_body(parsed: argparse.Namespace, context: RunContext) -> int:
    """The whole-body `item edit` of `run`."""
    as_json = parsed.json
    try:
        number = parsed.item.number
        storage = context.config.storage
        new_body = _read_item_edit_body(number, storage, base=parsed.base)
        defects = body_shape_defects(new_body, storage=storage)
        # An idea's body carries no block; whether the item is one is read with the
        # item, under its lock, so that judgement waits for `_replace_whole_body`.
        awaits_the_idea_label = storage is body.Storage.GITHUB and not body.carries_block(new_body)
        if defects and not awaits_the_idea_label:
            raise _BodyInvalidError(defects)
        replaced = _replace_whole_body(
            context, number, new_body, base=parsed.base, unless_idea=defects
        )
        item_id = items.item_label(number, storage)
        _print_item_edit_result(item_id, number, replaced, as_json=as_json)
        return 0
    except _BodyInvalidError as error:
        return refuse_item_body_invalid(error.defects, as_json=as_json)
    except decide.StaleBodyError as error:
        return report.refuse(ItemReason.STALE, error, as_json=as_json)
    except forge.ForgeBodyCheckError as error:
        return report.refuse_checked_write(error, as_json=as_json)
    except PartialWriteError as error:
        return refuse_partial_write(error, ItemReason.PARTIAL_WRITE, as_json=as_json)
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)


class _BodyInvalidError(Exception):
    """A piped body whose defects only the live item could excuse and did not."""

    def __init__(self, defects: tuple[str, ...]) -> None:
        super().__init__(defects[0])
        self.defects = defects


def _read_item_edit_body(number: int, storage: body.Storage, *, base: str | None) -> str:
    """`item edit`'s new body: refused, unread, without a `--base` (ITEM-73), and
    read only when stdin carries one (`report.stdin_carries_a_body`) -- an idle
    socket, a terminal, `/dev/null` or a closed stdin refuses at once, naming the
    redirect, rather than hanging on a read or replacing the body with nothing."""
    item_id = items.item_label(number, storage)
    item_argument = items.item_argument(number, storage)
    if base is None:
        raise protocol.ClaimUnavailableError(
            f"item edit {item_id} needs --base <hash>; "
            f"aco item show {item_argument} --json prints it"
        )
    if not report.stdin_carries_a_body():
        raise protocol.ClaimUnavailableError(
            f"item edit {item_id} needs the new body on stdin: "
            f"aco item edit {item_argument} --base <hash> < body.md"
        )
    return report.read_piped_body()


@dataclass(frozen=True)
class _WholeBodyEdit:
    """What a whole-body `item edit` left: `outcome` (`EDITED` or `UNCHANGED`), the hash
    of the body now stored and, under state-ref, the written blob's `oid`."""

    outcome: ItemReason
    body_hash: str
    oid: protocol.ObjectId | None = None


def _written_whole_body(
    context: RunContext, number: int, new_body: str, *, replacing: str
) -> _WholeBodyEdit:
    """Writes `new_body` over `replacing`, the body read under the item's lock, as the whole
    body of GitHub item `number`, then labels it as an attempt: `UNCHANGED` when
    the body already was `new_body` and nothing was written."""
    written = decide.write_item_body(context.forge_writer, number, new_body, replacing=replacing)
    label_as_an_attempt(context, number, new_body)
    outcome = ItemReason.EDITED if written else ItemReason.UNCHANGED
    return _WholeBodyEdit(outcome, decide.body_hash(new_body))


def _replace_whole_body(
    context: RunContext,
    number: int,
    new_body: str,
    *,
    base: str,
    unless_idea: tuple[str, ...] = (),
) -> _WholeBodyEdit:
    """Replaces item `number`'s body with `new_body` if it still has the body `base` hashes,
    read afresh under the item's lock (ITEM-72), else refuses `StaleBodyError` and writes
    nothing. The state-ref board is built inside the lock, so the snapshot hashed is the
    one written against, and its write always lands (ITEM-13). `unless_idea` are the
    defects of a body with no aco block: under `github` the live item's own labels
    excuse them when it carries the idea label, else they refuse `body_invalid`."""
    storage = context.config.storage
    item_id = items.item_label(number, storage)
    item_argument = items.item_argument(number, storage)
    with decide.item_lock(context, number, environment=os.environ, home=Path.home()):
        if storage is body.Storage.STATE_REF:
            board = state_ref_board(context)
            if not board.holds(number):
                raise protocol.ClaimUnavailableError(
                    board_read.missing_item_refusal(number, board, storage)
                )
            decide.require_current(
                base, board.stored_body_hash(number), item_id=item_id, item_argument=item_argument
            )
            try:
                board.update_item_body(number, new_body, replacing="")
            except protocol.ItemWrittenSinceReadError as error:
                raise decide.StaleBodyError(str(error)) from error
            stored = board.item_reference(number).body or ""
            return _WholeBodyEdit(
                ItemReason.EDITED, decide.body_hash(stored), board.item_oid(number)
            )
        client = context.forge_writer
        reference = board_read.item_or_refuse(client, number, command="item edit", storage=storage)
        if unless_idea and not forge_records.has_label(reference.labels, context.config.idea_label):
            raise _BodyInvalidError(unless_idea)
        current = reference.body or ""
        decide.require_current(
            base, decide.body_hash(current), item_id=item_id, item_argument=item_argument
        )
        return _written_whole_body(context, number, new_body, replacing=current)


def _cmd_item_edit_restore(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item edit ITEM --restore-revision`: the item's newest edit revision written as
    its whole body. Reads no stdin. Every refusal is `precondition_failed` except a write
    the forge's check answers."""
    as_json = parsed.json
    try:
        number = parsed.item.number
        storage = context.config.storage
        if storage is body.Storage.STATE_REF:
            raise protocol.ClaimUnavailableError(
                f"{_RESTORE_FLAG} reads GitHub's edit history; this board's storage is state-ref"
            )
        _refuse_a_body_on_stdin(_RESTORE_COMMAND)
        restored = _restore_newest_revision(context, number)
        _print_item_edit_result(
            items.item_label(number, storage), number, restored, as_json=as_json
        )
        return 0
    except forge.ForgeBodyCheckError as error:
        return report.refuse_checked_write(error, as_json=as_json)
    except PartialWriteError as error:
        return refuse_partial_write(error, ItemReason.PARTIAL_WRITE, as_json=as_json)
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)


def _restore_newest_revision(context: RunContext, number: int) -> _WholeBodyEdit:
    """Writes item `number`'s newest edit revision as its body, under the item's lock, the
    body read afresh as the text the write replaces. Refuses, writing nothing, an item with
    no usable revision and one transferred after it: GitHub rewrote its references then,
    and the revision predates that."""
    storage = context.config.storage
    item_id = items.item_label(number, storage)
    with decide.item_lock(context, number, environment=os.environ, home=Path.home()):
        client = context.forge_writer
        reference = board_read.item_or_refuse(client, number, command="item edit", storage=storage)
        newest = cast(forge.BodyRevisionReader, client).newest_body_revision(number)
        if newest.text is None:
            raise protocol.ClaimUnavailableError(f"{item_id} has no edit revision to restore")
        if newest.transferred_after:
            raise protocol.ClaimUnavailableError(
                f"{item_id} was transferred after its newest revision; "
                "restoring it would re-point its references"
            )
        return _written_whole_body(context, number, newest.text, replacing=reference.body or "")


@dataclass(frozen=True)
class _NarrowWrite:
    """One narrow `item edit` flag: `value` is the checked argument, read before the item
    when `checked_before_read` and inside its turn otherwise; `changed` gives, from the
    fresh block data and that value, what the block stores under `key` and what is
    printed."""

    flag: str
    key: str
    value: Callable[[], str]
    checked_before_read: bool
    changed: Callable[[dict[str, object], str], tuple[object, str]]


def _cmd_item_edit_field(parsed: argparse.Namespace, context: RunContext, field: BlockField) -> int:
    """`aco item edit ITEM --size S|M|L`, `--whole REASON` or `--caller KIND`: the one
    block-field write."""
    return _cmd_item_edit_narrow(
        parsed,
        context,
        _NarrowWrite(
            field.flag,
            field.key,
            lambda: field.checked(getattr(parsed, field.key)),
            False,
            lambda _data, value: (field.block_value(value), value),
        ),
    )


def _cmd_item_edit_now_append(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item edit ITEM --now-append TEXT`: `TEXT` joins the block's `now` (ITEM-90)."""

    def appended(data: dict[str, object], text: str) -> tuple[object, str]:
        now = appended_now(str(data["now"]), text)
        return now, now

    return _cmd_item_edit_narrow(
        parsed,
        context,
        _NarrowWrite(
            _NOW_APPEND_FLAG,
            "now",
            lambda: protocol.outbound_text(
                parsed.now_append, _NOW_APPEND_FLAG, maximum=protocol.REASON_MAX_LENGTH
            ),
            True,
            appended,
        ),
    )


def _cmd_item_edit_narrow(
    parsed: argparse.Namespace, context: RunContext, narrow: _NarrowWrite
) -> int:
    """The one narrow block write, over the generic `ForgeWriter.update_item_body` both
    `github` and `state-ref` already implement -- unlike the whole-body `item edit`
    above, this works under `storage = "github"` too, since it patches only
    the block's own top-level key (never `[record]`, a
    `state-ref`-only table BODY-15 refuses under `github`) and leaves every
    other byte untouched. Every refusal reports through the shared envelope
    as `precondition_failed`, except a write the forge's check answers (ITEM-66), which
    reports `overwritten` or `not_verified`."""
    as_json = parsed.json
    command = f"item edit {narrow.flag}"
    try:
        _refuse_a_body_on_stdin(command)
        number = parsed.item.number
        early = narrow.value() if narrow.checked_before_read else None
        with _item_turn(context, number, command) as fresh:
            value = early if early is not None else narrow.value()
            stored, printed = narrow.changed(fresh.located.data, value)
            new_data = {**fresh.located.data, narrow.key: stored}
            outcome = write_block_data(context.forge_writer, fresh, new_data)
        _print_item_edit_field_result(
            number, {narrow.key: printed}, fresh.storage, outcome, as_json=as_json
        )
        return 0
    except forge.ForgeBodyCheckError as error:
        return report.refuse_checked_write(error, as_json=as_json)
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)


def _item_turn(
    context: RunContext, number: int, command: str
) -> AbstractContextManager[decide.FreshItem]:
    """The item's turn (ITEM-65) for a narrow `item edit`, refusing as `command`."""
    return decide.turn(context, number, command=command, environment=os.environ, home=Path.home())


def write_block_data(
    client: forge.ForgeWriter, fresh: decide.FreshItem, new_data: dict[str, object]
) -> ItemReason:
    """Writes `new_data` as item `number`'s block, every other byte
    untouched, or nothing at all when the block already carries it,
    so a repeated narrow edit leaves no empty write behind."""
    if new_data == fresh.located.data:
        return ItemReason.UNCHANGED
    new_body = body.replace_block(fresh.body, fresh.located, new_data)
    decide.write_item_body(client, fresh.number, new_body, replacing=fresh.body)
    return ItemReason.EDITED


def _narrow_edit_word(outcome: ItemReason) -> str:
    """The first word a narrow `item edit` prints: `EDITED` or `UNCHANGED`."""
    return outcome.value.upper()


def _print_item_edit_field_result(
    number: int,
    written: dict[str, str],
    storage: body.Storage,
    outcome: ItemReason,
    *,
    as_json: bool,
) -> None:
    if as_json:
        report.emit_json(True, outcome, item=number, **written)
    else:
        fields = " ".join(
            f"{key}={protocol.terminal_text(value)}" for key, value in written.items()
        )
        terminal.say(f"{_narrow_edit_word(outcome)} {items.item_label(number, storage)} {fields}")


_ITEM_EDIT_KIND_COMMAND = "item edit --kind"


def _cmd_item_edit_kind(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item edit ITEM --kind task|container`: the one
    retype a person runs, over the `ForgeWriter.set_item_kind` both storages
    implement. Reads no stdin, and refuses a body piped or redirected there
    before any write, so it is never silently dropped.
    A container with an open child stays one, since a Task never has
    children to claim through. Every refusal reports through the shared
    envelope as `precondition_failed`."""
    as_json = parsed.json
    try:
        _refuse_a_body_on_stdin(_ITEM_EDIT_KIND_COMMAND)
        client = context.forge_writer
        storage = context.config.storage
        number = parsed.item.number
        kind = body.ItemKind(parsed.kind)
        # Under state-ref the retype reads its item alone (ITEM-37/38);
        # the forge answers only through its open-issue list.
        if isinstance(client, state_board.StateRefBoard):
            target = client.open_issue(number)
        else:
            target = next(
                (issue for issue in client.list_open_board_issues() if issue.number == number),
                None,
            )
        label = items.item_label(number, storage)
        if target is None:
            raise protocol.ClaimUnavailableError(f"{label} is not an open item")
        # The retype decides with the item and its children alone,
        # and holds the store it read through its write, so a child
        # written since refuses it rather than being guessed past.
        if isinstance(client, state_board.StateRefBoard):
            refuse_an_unreadable_relative(client, number, with_parent=False)
            client.hold_items()
        if kind is body.ItemKind.TASK and target.has_open_child:
            raise protocol.ClaimUnavailableError(
                f"{label} has an open child; a container with open children stays a container"
            )
        outcome = ItemReason.UNCHANGED if target.kind is kind else ItemReason.EDITED
        if outcome is ItemReason.EDITED:
            client.set_item_kind(number, kind)
        _print_item_edit_kind_result(number, kind, storage, outcome, as_json=as_json)
        return 0
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)


def _print_item_edit_kind_result(
    number: int, kind: body.ItemKind, storage: body.Storage, outcome: ItemReason, *, as_json: bool
) -> None:
    label = items.item_label(number, storage)
    if as_json:
        report.emit_json(True, outcome, item=label, number=number, kind=kind.value)
    else:
        terminal.say(f"{_narrow_edit_word(outcome)} {label} kind={kind.value}")


def _print_item_edit_result(
    item_id: str, number: int, replaced: _WholeBodyEdit, *, as_json: bool
) -> None:
    if as_json:
        oid = {} if replaced.oid is None else {"oid": replaced.oid}
        report.emit_json(
            True, replaced.outcome, item=item_id, number=number, body_hash=replaced.body_hash, **oid
        )
    else:
        terminal.say(f"{_narrow_edit_word(replaced.outcome)} {item_id}")
