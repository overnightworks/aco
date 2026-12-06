"""What the `item` subcommands share (`docs/specs/item.spec.md`): the `--json` `reason`
vocabulary and the refusals and reads more than one subcommand makes."""

from enum import StrEnum
from typing import cast

from . import body, forge, forge_records, item_attempt, protocol, report, state_board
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
    its `--parent`, `cut`'s own shape. Every other refusal -- a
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


def label_as_an_attempt(context: RunContext, number: int, stored_body: str) -> None:
    """Sets the `attempt` label on item `number` after a write of `stored_body`, the view of
    its `attempt` table the read across boards lists by. A body without the table, and
    a `state-ref` item, which carries no forge label, set none. A failure
    raises `PartialWriteError`, the write standing."""
    if context.config.storage is not body.Storage.GITHUB or not body.carries_block(stored_body):
        return
    if item_attempt.attempt_table(body.locate_block(stored_body).data) is None:
        return
    label = item_attempt.ATTEMPT_LABEL
    try:
        context.forge_writer.add_label(number, label)
    except protocol.ClaimError as error:
        raise PartialWriteError(
            f"#{number} is written, but the label {label} was not set: {error}",
            written=number,
            failed=f"set the label {label} on #{number}",
            recovery=f"set it with gh issue edit {number} --add-label {label}",
        ) from error
