"""Pure codec for one state-ref item file's `[record]` table.

An item file (`items/<id>.md` in the tree of `refs/aco/state`) is a
work-item body in the same `aco`-block grammar `body.py` already
reads and writes, extended with a nested `[record]` table that exists only
under `storage = "state-ref"`: the identity and relations a GitHub issue
would otherwise carry through its native type, sub-issue, and blocked-by
relations. `body.py`'s schema (`parse_body`/`_block_record_defects`)
already validates that table's shape before this module ever sees it; this
module turns the validated raw values into `ItemRecord`, and turns an item
file's own name into its id and number.

This module also owns how an item is named: `parse_item_reference`, the
`item_label`/`item_argument`/`item_json_reference` storage switch,
`names_no_item`/`NAMES_NO_ITEM`, and the `located_block_or_refuse`/
`refuse_malformed_block` gate.

This module sits above `body.py` and below `workboard.py` in the Layers contract
(`items` may import `body`, never `workboard`, and never the reverse of either).
`state_board.py`, the adapter that assembles `forge_records.Issue`/`IssueDependency`/
`ChildItem`/`ParentIssue` from several `ItemRecord`s at once, sits above all
three.
"""

import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import NoReturn, cast

from .body import (
    BLOCK_FENCE_INFO,
    ORIGIN_GRAMMAR_HINT,
    ORIGIN_PATTERN,
    BodyReadState,
    LocatedBlock,
    RecordState,
    Storage,
    body_defect_text,
    locate_block,
    parse_body,
)
from .protocol import (
    ITEM_ID_PATTERN,
    RFC3339_TIMESTAMP_FORMAT,
    ClaimUnavailableError,
    ItemLabel,
    MalformedStateTreeError,
    decimal_number_or_none,
    forge_item_label,
    item_id_of_filename,
)

# Refuse rather than silently widen: an id
# never grows a seventh hex character just because the id space (16.7
# million values per repository) is filling up. Three tries against real
# randomness is already astronomically unlikely to collide even once; a
# fourth would only mask a broken randomness source.
_MAX_MINT_ATTEMPTS = 3
# `cast`'s type argument for every `ItemRecord` field `body.py`'s schema
# leaves optional: named once as a real type, not a repeated string literal,
# so the four call sites below share one owner.
type _OptionalStr = str | None


class MalformedItemError(MalformedStateTreeError):
    """The refusal of one malformed item (ITEM-38), carrying `body_hash`, the base its
    repairing `item edit` names (ITEM-73)."""

    def __init__(self, message: str, *, body_hash: str) -> None:
        super().__init__(message)
        self.body_hash = body_hash


@dataclass(frozen=True)
class ItemRecord:
    """One state-ref item's `[record]` table, decoded and typed.

    `number` is read from the item's file name, never a block key: the id's hex suffix read as an
    integer -- deterministic,
    reversible, and never a counter -- so this record fits
    `forge_records.Issue.number` and every other port type keyed by `int` without
    widening them. The id itself has exactly one owner, the file name
    (`state_board.py` keys its items by it); this record never carries a
    second copy.
    """

    number: int
    title: str
    state: RecordState
    kind: str | None
    labels: tuple[str, ...]
    blocked_by: tuple[str, ...]
    parent: str | None
    origin: str | None
    created_at: str
    updated_at: str
    closed_at: str | None

    @property
    def parent_number(self) -> int | None:
        """The number of the record's parent, named without reading it."""
        return None if self.parent is None else item_number(self.parent)


def open_dependents(records: Iterable[ItemRecord], item_id: str) -> int:
    """How many of `records` are open and name `item_id` in their `blocked_by`."""
    return sum(
        record.state is RecordState.OPEN and item_id in record.blocked_by for record in records
    )


def item_number(item_id: str) -> int:
    """`item_id`'s hex suffix, read as an integer -- the value every port
    type keyed by `int` (`forge_records.Issue.number`, `forge_records.IssueReference.number`,
    ...) uses for a state-ref item. Raises `MalformedStateTreeError` for
    anything that is not a well-formed `aco-` id: called only for an item
    file's own name (`parse_item_record`'s `number` field below), never for
    a `blocked_by`/`parent` reference -- those stay opaque item-id strings,
    resolved by dictionary lookup against the already-parsed item set
    (`state_board.py`), and only that other item's own already-computed
    `number` is ever exposed."""
    if ITEM_ID_PATTERN.fullmatch(item_id) is None:
        raise MalformedStateTreeError(f"{item_id!r} is not a valid item id")
    return int(item_id.removeprefix("aco-"), 16)


def format_item_id(number: int) -> str:
    """`number`, encoded the way `item_number` decodes it back: the one display id `aco item show`'s
    header prints under every
    storage pin, `github` included -- so an id this tool prints is always a
    valid reference back into `parse_item_reference`, regardless of
    which forge actually owns the number (an id is identity, not just
    display)."""
    return f"aco-{number:06x}"


def is_item_number(number: int) -> bool:
    """Whether `number` lies in the id space: `format_item_id` renders it as
    an id `ITEM_ID_PATTERN` accepts back. A `#16777216` in free
    text names no item, since six hex digits end at 16777215."""
    return ITEM_ID_PATTERN.fullmatch(format_item_id(number)) is not None


def item_id_from_filename(filename: str) -> str:
    """The item id `filename` names, or a loud refusal: every file directly
    under `items/` must be `aco-<six hex>.md`, never anything else (a broken tree is
    corrupt state). Which name is an item
    is `protocol.item_id_of_filename`'s to answer; this is the refusal a
    whole-board read raises beside a foreign entry (PIN-13)."""
    item_id = item_id_of_filename(filename)
    if item_id is None:
        raise MalformedStateTreeError(f"items/{filename} is not a valid item file name")
    return item_id


def parse_origin(value: str) -> str:
    """`--origin`'s argparse `type=`: `value` unchanged when it
    matches `ORIGIN_PATTERN`, a loud refusal before any write otherwise --
    the same `protocol.ClaimError` `parse_item_reference` already
    raises from an argparse `type=`, so `main`'s existing `parse_args` guard
    catches this one too without a second exception class to catch."""
    if ORIGIN_PATTERN.fullmatch(value) is None:
        raise ClaimUnavailableError(f"{value!r} is not an origin; use {ORIGIN_GRAMMAR_HINT}")
    return value


def parse_item_record(item_id: str, record: Mapping[str, object]) -> ItemRecord:
    """`record` (already validated by `body.py`'s schema: `parse_body`
    returned `BodyReadState.VALID` and this is its `.record`) turned into a
    typed `ItemRecord`. Trusts every field's shape -- it never re-validates
    what the caller already checked."""
    labels = tuple(cast("list[str]", record.get("labels", [])))
    blocked_by = tuple(cast("list[str]", record.get("blocked_by", [])))
    return ItemRecord(
        number=item_number(item_id),
        title=cast(str, record["title"]).strip(),
        state=RecordState(cast(str, record["state"])),
        kind=cast(_OptionalStr, record.get("kind")),
        labels=labels,
        blocked_by=blocked_by,
        parent=cast(_OptionalStr, record.get("parent")),
        origin=cast(_OptionalStr, record.get("origin")),
        created_at=cast(str, record["created_at"]),
        updated_at=cast(str, record["updated_at"]),
        closed_at=cast(_OptionalStr, record.get("closed_at")),
    )


def _random_hex_suffix() -> str:
    return secrets.token_hex(3)


def mint_item_id(
    existing: Iterable[str], *, random_hex: Callable[[], str] = _random_hex_suffix
) -> str:
    """A fresh, unpredictable item id: `aco-` plus six
    lowercase hex characters from `random_hex` (`secrets.token_hex` by
    default) -- never a counter, never reused. Refuses by name after
    `_MAX_MINT_ATTEMPTS` collisions against `existing`'s ids rather than
    retrying forever or silently widening. `random_hex` is the one seam a
    test injects a collision stub through; production never overrides it.
    """
    known = frozenset(existing)
    for _attempt in range(_MAX_MINT_ATTEMPTS):
        candidate = f"aco-{random_hex()}"
        if candidate not in known:
            return candidate
    raise ClaimUnavailableError(
        f"could not mint a fresh item id in {_MAX_MINT_ATTEMPTS} attempts; retry"
    )


def format_record_timestamp(moment: datetime) -> str:
    """`moment`, in the RFC 3339 UTC second-precision shape every `[record]`
    timestamp field uses (`protocol.RFC3339_TIMESTAMP_PATTERN`'s
    write-side format)."""
    return moment.astimezone(UTC).strftime(RFC3339_TIMESTAMP_FORMAT)


def record_table(record: ItemRecord) -> dict[str, object]:
    """`record`, turned back into the `[record]` table's TOML-ready dict
    shape `body.render_block` (its internal `_render_record`) expects: the write-side
    mirror of `parse_item_record`, so the two directions share one field
    list and one owner for what an optional field's absence means (omitted
    entirely, never written empty)."""
    table: dict[str, object] = {
        "title": record.title,
        "state": record.state.value,
        "labels": list(record.labels),
        "blocked_by": list(record.blocked_by),
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }
    if record.kind is not None:
        table["kind"] = record.kind
    if record.parent is not None:
        table["parent"] = record.parent
    if record.origin is not None:
        table["origin"] = record.origin
    if record.closed_at is not None:
        table["closed_at"] = record.closed_at
    return table


def parse_item_reference(value: str) -> int:
    """One item reference -- `aco-xxxxxx` (`item_number`'s own hex
    decode), `#n`, or the bare integer `n` -- parsed to the number every
    forge port keys by (an id is identity, not just
    display, so a fresh id `item new` prints is something every other
    command can claim right back). The one owner for both every argparse
    slot that means an item (`cli`'s `type=`) and a trunk commit's
    `Work-Item:` trailer value (`trunk_commit_classification`) --
    a git trailer never carries the `OWNER/REPO#n` form `WORK_ITEM_VALUE_PATTERN`
    accepts for a pull request body, since a commit is always local to the
    repository whose history it lands on."""
    if ITEM_ID_PATTERN.fullmatch(value) is not None:
        return item_number(value)
    number = decimal_number_or_none(value.removeprefix("#"))
    if number is not None:
        return number
    raise ClaimUnavailableError(
        f"{value!r} is not an item reference; use aco-xxxxxx, #n, or the bare number n"
    )


# The forge form an item takes under `GITHUB`: text for a label or a
# command argument, a bare number for a `--json` field.
def _storage_item_name[ForgeName: (int, str)](
    number: int, storage: Storage, forge_name: ForgeName
) -> str | ForgeName:
    """The one storage switch every item name below asks: under
    `storage = STATE_REF` `format_item_id`'s `aco-xxxxxx` -- an id
    `parse_item_reference` accepts right back, so what a command prints is
    what the next command takes -- and under `GITHUB` the caller's own
    forge form, byte-identical to the name the forge prints.
    A number past `aco-ffffff` (`names_no_item`) -- a stored claim may
    still carry one -- keeps the forge form under either pin, since no id
    names it and a dressed-up `aco-1000000` would not parse back."""
    if storage is Storage.STATE_REF and not names_no_item(number, storage):
        return format_item_id(number)
    return forge_name


def item_label(number: int, storage: Storage) -> str:
    """The display form of `number` any narrative output prints under
    `storage`: `#n` under `GITHUB`."""
    return _storage_item_name(number, storage, forge_item_label(number))


def item_labeller(storage: Storage) -> ItemLabel:
    """`item_label` under `storage` -- the form a claim-ledger refusal from
    `protocol` is named in (`protocol.ClaimError.named`)."""
    return partial(item_label, storage=storage)


def located_block_or_refuse(
    number: int, raw_body: str, *, command: str, storage: Storage = Storage.GITHUB
) -> LocatedBlock:
    """`raw_body`'s located `aco` block, or a by-name refusal before
    any write: `cut`, `rescope`, `rule`, `ask`, and `item edit --size` /
    `--whole` need a body `parse_body` reads as VALID before they rewrite
    its block, and share this one gate so their refusal has one shape.
    `storage` is forwarded to `parse_body` unchanged: a state-ref item's own `[record]`
    table must read as a known key, not a malformed one."""
    parsed = parse_body(raw_body, storage=storage)
    if parsed.read_state is BodyReadState.MALFORMED:
        refuse_malformed_block(
            number, body_defect_text(parsed.contract.defects[0]), command, storage
        )
    return locate_block(raw_body)


def refuse_malformed_block(
    number: int, defect_text: str, command: str, storage: Storage
) -> NoReturn:
    raise ClaimUnavailableError(
        f"{item_label(number, storage)} {defect_text}; "
        f"{command} needs a valid {BLOCK_FENCE_INFO} block"
    )


NAMES_NO_ITEM = "names no state-ref item; an item id ends at aco-ffffff"


def names_no_item(number: int, storage: Storage) -> bool:
    """Whether `number` names no item under `storage`: under
    `storage = STATE_REF` a number past `aco-ffffff`, whose `item_label`
    would be an id `parse_item_reference` refuses back; under `GITHUB` every
    number stays a forge number. `NAMES_NO_ITEM` is the refusal's tail."""
    return storage is Storage.STATE_REF and not is_item_number(number)


def item_argument(number: int, storage: Storage) -> str:
    """`number` as a bare item reference -- a printed command's positional
    argument or a string-typed `--json` field: the bare number
    under `storage = GITHUB`, byte-identical to every such value before the
    state-ref pin existed, and `item_label`'s own id under `STATE_REF`, so
    a person or agent can paste it back in."""
    return _storage_item_name(number, storage, str(number))


def item_json_reference(number: int, storage: Storage) -> int | str:
    """`number` as a `--json` item field: `item_label`'s own id
    under `storage = STATE_REF`, the form the text beside it prints rather
    than the internal integer behind it, and the bare number under
    `GITHUB`, unchanged."""
    return _storage_item_name(number, storage, number)
