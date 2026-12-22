"""The `item` command (`docs/specs/item.spec.md`)."""

import argparse
from dataclasses import dataclass

from . import (
    board_read,
    body,
    claim_names,
    cmd_item_edit,
    decide,
    forge,
    forge_records,
    inbox,
    items,
    landing_grammar,
    protocol,
    recurring_audit,
    report,
    state_board,
    terminal,
)
from .cmd_item_common import (
    ItemReason,
    PartialWriteError,
    add_item_labels,
    attempt_labels,
    body_shape_defects,
    label_command,
    numbered_titles,
    open_container,
    refuse_an_unreadable_relative,
    refuse_item_body_invalid,
    refuse_partial_write,
    refuse_possible_twin,
    requested_body_scope,
    state_ref_board,
)
from .session import RunContext

# `item new`'s own projection flags, keyed by the block key
# each one writes.
ITEM_NEW_PROJECTION_FLAGS = (
    ("now", "the block's now: where the item stands"),
    ("next", "the block's next: the one concrete next step"),
    ("done_when", "the block's done_when: the checkable finish"),
)


_ITEM_NEW_ORIGIN_ON_GITHUB_REFUSAL = '--origin needs storage = "state-ref"'


def _context_of_item_new(context: RunContext) -> RunContext:
    """Where `item new` creates its item: this checkout, or, when `--repo` names
    another repository, that repository's checkout on this machine, found by
    the discovery the MCP tools use, under its own storage and rules."""
    if context.repo is None or context.repo.path == context.remote_repository_id.path:
        return context
    return inbox.context_in_checkout_of(inbox.discovered(), context.repo.path)


def _cmd_item_new(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item new`: one fresh item under
    either storage pin, each through its own adapter's write
    (`_item_new_on_github`, `_item_new_on_state_ref`), both behind the same
    twin search `cut` runs (`refuse_possible_twin`). Every refusal but a
    malformed piped body or a partial GitHub write reports through the
    shared envelope as `precondition_failed`."""
    as_json = parsed.json
    try:
        context = _context_of_item_new(context)
        audit_label = (
            None
            if parsed.audit is None
            else recurring_audit.audit_label(context.config.audit, parsed.audit)
        )
        if context.config.storage is body.Storage.GITHUB:
            return _item_new_on_github(parsed, context, audit_label)
        return _item_new_on_state_ref(parsed, context, audit_label)
    except _ItemBodyInvalidError as error:
        return refuse_item_body_invalid(error.defects, as_json=as_json)
    except PartialWriteError as error:
        return refuse_partial_write(error, ItemReason.PARTIAL_WRITE, as_json=as_json)
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)


class _ItemBodyInvalidError(protocol.ClaimError):
    """`item new`'s piped body refused before anything is created, carrying
    every defect sentence for `body_invalid`'s own `defects` list."""

    def __init__(self, defects: tuple[str, ...]) -> None:
        self.defects = defects
        super().__init__(defects[0])


def _read_item_new_input() -> str:
    """`item new`'s piped body under either storage, or `""` when stdin
    carries none (`report.stdin_carries_a_body`)."""
    return report.read_piped_body() if report.stdin_carries_a_body() else ""


def _item_new_block_fields(parsed: argparse.Namespace) -> dict[str, object]:
    """Every block field `item new`'s own flags name, keyed as the block
    writes it -- only the flags given."""
    scope = requested_body_scope(parsed.scope)
    requested: dict[str, object | None] = {
        **{key: getattr(parsed, key) for key, _meaning in ITEM_NEW_PROJECTION_FLAGS},
        "scope": None if scope is None else list(scope),
    }
    requested.update(
        {
            field.key: field.block_value(field.checked(given))
            for field in cmd_item_edit.BLOCK_FIELDS
            if (given := getattr(parsed, field.key)) is not None
        }
    )
    return {key: value for key, value in requested.items() if value is not None}


def _item_new_body(parsed: argparse.Namespace, storage: body.Storage) -> str:
    """The body `item new` stores under either storage: the
    piped one, its block given each flag it lacks and refused when a flag
    contradicts it; or, piped without a block, the prose above a block the
    flags build -- a container's own skeleton prose when nothing was piped."""
    piped = _read_item_new_input()
    fields = _item_new_block_fields(parsed)
    if not body.carries_block(piped):
        default_prose = (
            body.CONTAINER_SKELETON_PROSE if parsed.kind == body.ItemKind.CONTAINER else ""
        )
        return body.prose_above_fresh_block(piped if piped.strip() else default_prose, fields)
    shape = body.body_shape_check(piped, storage=storage)
    if shape.verdict is body.BodyShapeVerdict.MALFORMED:
        raise _ItemBodyInvalidError(shape.defects)
    conflicts = body.block_field_conflicts(piped, fields)
    if conflicts:
        raise _ItemBodyInvalidError(conflicts)
    return body.body_with_block_fields(piped, fields)


def _item_new_on_github(
    parsed: argparse.Namespace, context: RunContext, audit_label: str | None
) -> int:
    """`item new` under `storage = "github"`: the body it
    stores (`_item_new_body`) passes the same shape check `aco check <n>`
    applies before
    anything else is read or written, so an invalid body creates nothing;
    `--parent` must name an open container or Task (a Task is retyped once
    the twin search passes, `_retype_task_parent`); then the twin search, the only
    guard against a second run: the issue an earlier run created carries
    the same title, so the search names it. Then one issue of the
    organization's type for `--kind`, recorded under `--parent` when given
    (`create_child`, else `create_issue`); a type or relation write that
    fails after the create refuses naming the issue and what is left to do
    by hand, never a re-run. `--origin` binds a state-ref item only: a
    GitHub issue binds to no foreign one."""
    if parsed.origin is not None:
        raise protocol.ClaimUnavailableError(_ITEM_NEW_ORIGIN_ON_GITHUB_REFUSAL)
    new_body = _item_new_body(parsed, body.Storage.GITHUB)
    defects = body_shape_defects(new_body)
    if defects:
        raise _ItemBodyInvalidError(defects)
    client = context.forge_writer
    open_issues = client.list_open_board_issues()
    storage = context.config.storage
    parent = (
        None
        if parsed.parent is None
        else open_container(open_issues, parsed.parent, storage, _ITEM_PARENT_KINDS)
    )
    if not parsed.not_a_twin:
        refuse_possible_twin(
            client,
            parsed.title,
            numbered_titles(open_issues),
            parent=parsed.parent,
            storage=storage,
        )
    _retype_task_parent(client, parent, storage)
    number = _create_github_item(client, parsed, new_body, audit_label)
    audit_labels = () if audit_label is None else (audit_label,)
    add_item_labels(client, number, [*audit_labels, *attempt_labels(storage, new_body)])
    _print_item_new_result(
        items.item_label(number, body.Storage.GITHUB), number, as_json=parsed.json
    )
    return 0


def _create_github_item(
    client: forge.ForgeWriter,
    parsed: argparse.Namespace,
    new_body: str,
    audit_label: str | None,
) -> int:
    """The GitHub issue `item new` creates, under `--parent` when given; a type or relation
    write that fails after the create refuses naming the issue and what is left to do by hand,
    the `--audit` label it never reached included."""
    kind = body.ItemKind(parsed.kind)
    try:
        return (
            client.create_issue(title=parsed.title, body=new_body, kind=kind)
            if parsed.parent is None
            else client.create_child(
                parent=parsed.parent, title=parsed.title, body=new_body, kind=kind
            )
        )
    except forge.ForgeIssueTypeNotSetError as error:
        relation = "" if parsed.parent is None else f" and record it under #{parsed.parent}"
        recovery = f"set that type{relation} on the forge by hand"
        raise _partial_creation(error, recovery, audit_label) from error
    except forge.ForgePartialChildCreationError as error:
        recovery = "record that sub-issue relation on the forge by hand"
        raise _partial_creation(error, recovery, audit_label) from error


def _partial_creation(
    error: forge.ForgePartialCreationError, recovery: str, audit_label: str | None
) -> PartialWriteError:
    if audit_label is not None:
        command = label_command(error.created, audit_label)
        recovery = f"{recovery}; the label {audit_label} was not set, set it with {command}"
    return PartialWriteError.after_forge(error, recovery=recovery)


def _retype_task_parent(
    client: forge.ForgeWriter, parent: forge_records.Issue | None, storage: body.Storage
) -> None:
    """Retype an open Task `--parent` to Container before it gets its first
    child, under either storage, and say so on stderr, leaving
    stdout and `--json` the created item's alone; any other parent keeps
    its kind."""
    if parent is None or parent.kind is not body.ItemKind.TASK:
        return
    client.set_item_kind(parent.number, body.ItemKind.CONTAINER)
    label = items.item_label(parent.number, storage)
    terminal.warn(f"retyped {label} to Container for its first child")


def _item_new_on_state_ref(
    parsed: argparse.Namespace, context: RunContext, audit_label: str | None
) -> int:
    """`item new` under `storage = "state-ref"`: the one
    write path for a fresh state-ref item -- `StateRefBoard.compose_item`
    then `create_item`, the same CAS write `cut`'s own `create_child`
    performs, generalized to an optional parent and origin -- so this
    module never grows a second way to create one. `--origin` binds the
    fresh item to a foreign forge issue (`items.parse_origin`'s own grammar,
    refused by `argparse` before this ever runs) without aco governing that
    forge at all. An open Task parent turns Container
    (`_retype_task_parent`) once the item is composed and before it is
    written, so an item the read would refuse retypes nothing. Narrows the
    context's forge to the state-ref board (`state_ref_board`), since
    `create_item` is not part of the generic `ForgeWriter` port every other
    write command narrows to. The body is `_item_new_body`'s, the piped one
    stored as under github; one left incomplete is still written, each
    missing section named on stderr."""
    client = state_ref_board(context)
    parent = parsed.parent
    storage = context.config.storage
    new_body = _item_new_body(parsed, storage)
    if parent is not None and client.item_reference(parent).state is forge.ItemState.MISSING:
        raise protocol.ClaimUnavailableError(f"{items.item_label(parent, storage)} does not exist")
    if not parsed.not_a_twin:
        refuse_possible_twin(
            client, parsed.title, client.open_item_titles(), parent=parsed.parent, storage=storage
        )
    new_item = client.compose_item(
        title=parsed.title,
        body=new_body,
        kind=body.ItemKind(parsed.kind),
        parent=parsed.parent,
        marks=state_board.NewItemMarks(
            origin=parsed.origin, labels=() if audit_label is None else (audit_label,)
        ),
    )
    if parent is not None:
        _retype_task_parent(client, client.open_issue(parent), storage)
    item_id = client.create_item(new_item)
    _print_item_new_result(item_id, items.item_number(item_id), as_json=parsed.json)
    for section in body.missing_or_empty_sections(body.parse_body(new_body).contract):
        terminal.warn(
            f"{item_id} misses {section}; aco item edit {item_id} --base <body_hash> fills it "
            f"(hash: aco item show {item_id} --json)",
        )
    return 0


def _print_item_new_result(item_id: str, number: int, *, as_json: bool) -> None:
    if as_json:
        report.emit_json(True, ItemReason.CREATED, item=item_id, number=number)
    else:
        terminal.say(item_id)


_ITEM_CLOSE_GITHUB_REFUSAL = "the forge closes its issues; aco never governs them"


def _cmd_item_close(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item close ITEM`: the state-ref item's own record,
    closed -- `state` to `CLOSED`, `closed_at`/`updated_at` to now, the item
    file and every other byte untouched (`StateRefBoard.close_item`'s one
    CAS write over this process's own already-read oid, extending the
    record-owner rule by one field rather than composing a record here).
    Refuses under `storage = "github"` by name -- the forge closes its own
    issues, aco never governs them -- and, once the state ref is readable,
    refuses a live claim on the item before every item-state refusal
    (missing, malformed, already closed), then again on every write
    attempt, retries included (`protocol.ItemCloseIntent`), so
    a concurrent claim cannot slip past the first check.
    Existence is checked through the ordinary
    `item_reference` read before `close_item` is ever called, so an unknown
    id gets this command's own "does not exist" sentence rather than
    `close_item`'s internal `_by_number` lookup failing with the wrong
    shape; `close_item` itself refuses a second close on an already-closed
    item, naming its date. An unreadable item refuses at its own read; an
    unreadable parent or child, or a parent `items/` lacks, refuses before
    the write (`refuse_an_unreadable_relative`); any other malformed item only goes
    unfreed, and one failing the `freed:` read after the write turns that line
    into a hint. Prints one line, `CLOSED aco-xxxxxx` (`--json`:
    `{"item", "number", "closed_at", "parent_closable"}`), then `release
    --merged`'s own `freed:` line -- open items whose only open local
    blocker was this one (`forge_records.freed_item_numbers`) --
    and, when this close was its parent's last open child, `release
    --merged`'s own parent hint. Every refusal reports through
    the shared envelope as `precondition_failed`."""
    as_json = parsed.json
    try:
        if context.config.storage is not body.Storage.STATE_REF:
            raise protocol.ClaimUnavailableError(_ITEM_CLOSE_GITHUB_REFUSAL)
        number = parsed.item
        observed = context.observation
        protocol.require_state_ref(observed)
        protocol.require_no_live_claim(observed, protocol.IssueIdentity(number))
        client = state_ref_board(context)
        if client.item_reference(number).state is forge.ItemState.MISSING:
            raise protocol.ClaimUnavailableError(
                board_read.missing_item_refusal(number, client, context.config.storage)
            )
        refuse_an_unreadable_relative(client, number, with_parent=True)
        closed_at = client.close_item(number)
        result = _ItemCloseResult(
            item_id=items.format_item_id(number),
            number=number,
            closed_at=closed_at,
            freed=board_read.board_read_after_write(lambda: _item_close_freed(client, number)),
            parent_closable=_closable_parent_of_a_closed_item(client, number),
        )
        _print_item_close_result(result, as_json=as_json)
        return 0
    except protocol.ClaimError as error:
        named = claim_names.named_refusal(error, body.Storage.STATE_REF)
        return report.refuse(ItemReason.PRECONDITION_FAILED, named, as_json=as_json)


def _closable_parent_of_a_closed_item(
    client: state_board.StateRefBoard, closed_item: int
) -> int | None:
    """`board_read.parent_closable_number`'s parent hint, withheld while the parent's
    own `item close` would refuse by an unreadable relative (
    ITEM-54): the hint recommends that close, so it asks the very check
    that close runs rather than contradicting it."""
    closable = board_read.parent_closable_number(client, closed_item, body.Storage.STATE_REF)
    if closable is None:
        return None
    try:
        refuse_an_unreadable_relative(client, closable, with_parent=True)
    except protocol.MalformedStateTreeError:
        return None
    return closable


def _item_close_freed(client: forge.ForgeReader, number: int) -> tuple[int, ...]:
    """Every open item `number`'s own close just freed -- the existing
    derivation, reused rather than reinvented, the same base-issues-plus-
    dependency-fetch wave `claim_release._release_landing` runs for a merged release, read
    fresh off `client`'s own already-closed view so `number` itself never
    appears among its own candidates."""
    issues = client.list_open_board_issues()
    dependencies = board_read.fetch_validated_dependencies(client, issues)
    landed = forge_records.IssueReference(client.repository.path, number)
    return forge_records.freed_item_numbers(dependencies, landed)


@dataclass(frozen=True)
class _ItemCloseResult:
    """Everything `_print_item_close_result` needs for one `item close`,
    bundled so the printer itself takes one argument instead
    of PLR0913's five-scalar ceiling. `freed` is the freed numbers, or
    a hint when that read refused."""

    item_id: str
    number: int
    closed_at: str
    freed: tuple[int, ...] | str
    parent_closable: int | None


def _print_item_close_result(result: _ItemCloseResult, *, as_json: bool) -> None:
    if as_json:
        report.emit_json(
            True,
            ItemReason.CLOSED,
            item=result.item_id,
            number=result.number,
            closed_at=result.closed_at,
            parent_closable=result.parent_closable,
        )
        if isinstance(result.freed, str):
            board_read.print_board_read_hint(result.freed, as_json=True)
        return
    terminal.say(f"CLOSED {result.item_id}")
    if isinstance(result.freed, str):
        board_read.print_board_read_hint(result.freed, as_json=False)
    else:
        # `item close` only ever runs under `storage = "state-ref"`
        # (`_cmd_item_close`'s own refusal otherwise), so `freed:`'s own id
        # chooser is fixed here rather than threaded as a further field.
        terminal.say(landing_grammar.release_freed_line(result.freed, body.Storage.STATE_REF))
    parent_line = landing_grammar.parent_closable_line(
        result.parent_closable, body.Storage.STATE_REF
    )
    if parent_line is not None:
        terminal.say(parent_line)


def _item_state_text(state: forge.ItemState) -> str:
    return "open" if state is forge.ItemState.OPEN else "closed"


def _item_parent_id(parent: int | None) -> str | None:
    return None if parent is None else items.format_item_id(parent)


def _refuse_a_parent_items_lacks(context: RunContext, number: int) -> None:
    """PIN-16 for `item show` under `state-ref`, whose `item_reference` names a parent unread."""
    if context.config.storage is body.Storage.STATE_REF:
        state_ref_board(context).parent_number(number)


def _item_header(number: int, reference: forge.ItemReference) -> str:
    """`item show`'s one header line: id, number, state, parent, and origin
    -- the same shape regardless of which forge answered the reads, since an
    id (`items.format_item_id`) is a pure encoding of `number`, never a
    per-adapter fact. `reference.origin` stays `None` for a
    GitHub-stored item, so this prints `origin none` there exactly like an
    unset parent prints `parent none`."""
    return (
        f"{items.format_item_id(number)} · #{number} · "
        f"{_item_state_text(reference.state)} · "
        f"parent {_item_parent_id(reference.parent) or 'none'} · "
        f"origin {reference.origin or 'none'}"
    )


def _cmd_item_show(parsed: argparse.Namespace, context: RunContext) -> int:
    """`aco item show`: the stored body behind one header
    line, its display controls escaped in text, byte-exact
    under `--json` -- read through the ordinary forge port, so it works
    identically under `storage = "github"` (the forge's own issue body) and
    `storage = "state-ref"` (the item file's own body); closing an item
    never deletes it, so a closed item is shown exactly like an open one.
    A missing id -- or a forge that fails either read this header needs --
    reports through the shared envelope as `precondition_failed`."""
    as_json = parsed.json
    try:
        client = context.forge
        number = parsed.item
        reference = client.item_reference(number)
        if reference.state is forge.ItemState.MISSING:
            storage = context.config.storage
            raise protocol.ClaimUnavailableError(
                board_read.missing_item_refusal(number, client, storage)
            )
        _refuse_a_parent_items_lacks(context, number)
    except items.MalformedItemError as error:
        return report.refuse(
            ItemReason.PRECONDITION_FAILED, error, as_json=as_json, body_hash=error.body_hash
        )
    except protocol.ClaimError as error:
        return report.refuse(ItemReason.PRECONDITION_FAILED, error, as_json=as_json)
    stored_body = reference.body or ""
    if as_json:
        contract = body.parse_body(stored_body, storage=context.config.storage).contract
        report.emit_json(
            True,
            ItemReason.SHOWN,
            item=items.format_item_id(number),
            number=number,
            state=_item_state_text(reference.state),
            parent=_item_parent_id(reference.parent),
            origin=reference.origin,
            body=stored_body,
            body_hash=decide.body_hash(stored_body),
            now=contract.now,
            next=contract.next,
        )
        return 0
    terminal.say(_item_header(number, reference))
    terminal.say(protocol.terminal_block(stored_body), end="")
    return 0


# `item new --parent` also takes a Task: an item becomes a container exactly
# when it gets its first child, so that write retypes it.
_ITEM_PARENT_KINDS = frozenset({body.ItemKind.CONTAINER, body.ItemKind.TASK})


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`item`'s own four subcommands, reached through `cli.COMMANDS`,
    keep their routing independent of every other command."""
    if parsed.item_command == "new":
        return _cmd_item_new(parsed, context)
    if parsed.item_command == "edit":
        return cmd_item_edit.run(parsed, context)
    if parsed.item_command == "close":
        return _cmd_item_close(parsed, context)
    return _cmd_item_show(parsed, context)
