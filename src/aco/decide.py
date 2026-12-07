"""The one read-modify-write of an item's block (`docs/specs/rule.spec.md`,
`docs/specs/withdraw.spec.md`, `docs/specs/mcp.spec.md`): `aco rule`, `aco withdraw`, the
decision board and the MCP `ask`, `record_answer`, `step` and `answer_step` read an item through the
target gate and write its folded body once, here, so every ruling, withdrawal, card and
step takes the same path; the MCP `record_said_twice` opens, labels and closes its one record
item here beside `step`'s, and a ruling or a line withdrawal touches the item's signal
(`docs/specs/wait.spec.md`). `item_lock` serializes the writers of one item on this
machine; `turn` is that lock plus the fresh read, and a writer that judges from
another read (`aco cut`) holds `item_lock` alone."""

import hashlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from typing import cast

from . import (
    board_read,
    body,
    expectation_grammar,
    expectations,
    file_lock,
    forge,
    inbox,
    item_said_twice,
    item_step,
    item_wait,
    items,
    protocol,
    recordings,
    repositories,
    terminal,
    workboard,
)
from .session import RunContext

type Outcome = expectations.OptionChoice | expectations.HeadReturn


class InvalidTargetError(protocol.ClaimError):
    """The target gate's own "no such writable item" refusal -- missing, a pull request,
    or a malformed body -- so a command can choose its `invalid_item` without parsing
    prose."""


class StaleBodyError(protocol.ClaimError):
    """A whole-body write named a base hash the item no longer has (ITEM-72)."""


def body_hash(text: str) -> str:
    """The hash of an item body as `item show --json` prints it (ITEM-70)."""
    return expectation_grammar.content_hash(text.encode("utf-8"))


def require_current(base: str, current: str, *, item_id: str, item_argument: str) -> None:
    """Refuses a whole-body write whose `base` is not the hash of the body just read
    under the item's lock (ITEM-72); `current` and `base` are `body_hash` values, and
    `item_argument` is the item as the printed `item show` command takes it."""
    if base != current:
        raise StaleBodyError(
            f"{item_id} changed since it was read (base {base}, now {current}); read it "
            f"again with aco item show {item_argument} --json and apply your change to that body"
        )


@dataclass(frozen=True)
class LineOutcome:
    """The outcome decided for one 1-based expectation line."""

    index: int
    outcome: Outcome


@dataclass(frozen=True)
class FreshItem:
    """One item as the target gate read it from the forge. `state` is open or
    closed as that read saw it; `aco rule` and `aco withdraw` write either, and
    the decision board refuses a card whose item was closed since its page
    read it. `author_is_member` says whether a member wrote it, as the inbox
    and the board decide whom they list."""

    number: int
    title: str
    body: str
    storage: body.Storage
    state: forge.ItemState
    located: body.LocatedBlock
    author_is_member: bool


@dataclass(frozen=True)
class HeldItem(FreshItem):
    """The item `turn` yields: the fresh read and the state directory its lock
    and its signal live under, which a ruling write passes on as `state`."""

    state_directory: Path


@dataclass(frozen=True)
class Asked:
    """The answer to an ask: the option line the card stands as, and whether
    this call wrote it (False when the same card already stood)."""

    line: expectations.OptionLine
    written: bool


@dataclass(frozen=True)
class Committed:
    """The item as written: `lines` are every expectation line of the written body."""

    number: int
    title: str
    lines: tuple[expectations.ExpectationLine, ...]
    open_remaining: int


def fresh_item(context: RunContext, number: int, *, command: str) -> FreshItem:
    """The target gate (RULE-07, RULE-08, WITHDRAW-10, WITHDRAW-11): one forge
    read of the item, which must exist and not be a pull request, and whose
    body must parse; its refusals name `command`. A failed forge read stays a
    `forge.ForgeError`, never a refused target (RULE-11, WITHDRAW-13)."""
    client = context.forge_writer
    storage = context.config.storage
    try:
        reference = board_read.item_or_refuse(client, number, command=command, storage=storage)
        current_body = reference.body or ""
        located = items.located_block_or_refuse(
            number, current_body, command=command, storage=storage
        )
    except forge.ForgeError:
        raise
    except protocol.ClaimError as error:
        raise InvalidTargetError(str(error)) from error
    return FreshItem(
        number,
        reference.title or "",
        current_body,
        storage,
        reference.state,
        located,
        reference.author_is_member,
    )


class ItemLockUnavailableError(protocol.ClaimUnavailableError):
    """The per-item lock file could not be created or locked, so nothing was read or written."""


def _item_state_file(context: RunContext, number: int, state: Path, *, directory: str) -> Path:
    """One flat file per item of a forge repository in `directory` under aco's
    state directory `state`, named by a digest so no remote path can place it
    elsewhere. The lock and the signal of one item share the digest."""
    repository = context.remote_repository_id
    key = f"{repository.host}\0{repository.path}\0{number}"
    return state / directory / hashlib.sha256(key.encode()).hexdigest()


def _item_lock_path(
    context: RunContext, number: int, environment: Mapping[str, str], home: Path
) -> Path:
    state = repositories.state_directory(environment, home)
    return _item_state_file(context, number, state, directory="item-locks")


def item_signal_path(context: RunContext, number: int, state: Path) -> Path:
    """The file `rule` and `withdraw` touch after a verified write of a ruled,
    returned or withdrawn line (WAIT-12) and `aco wait` watches, under aco's
    state directory `state` (`repositories.state_directory`)."""
    return _item_state_file(context, number, state, directory="item-signals")


@contextmanager
def item_lock(
    context: RunContext, number: int, *, environment: Mapping[str, str], home: Path
) -> Iterator[None]:
    """The item's lock, the one every item-body write holds (RULE-40): a holder
    already running makes this say so once on stderr (RULE-42) and wait. Not
    re-entrant. An unwritable lock directory refuses with `ItemLockUnavailableError`
    before anything is read or written."""
    # The target's own refusals (`--repo` under `state-ref`, no recognised host)
    # come first; the forge, which reads and caches items, is built after the lock.
    _ = context.repository_id
    lock_path = _item_lock_path(context, number, environment, home)

    def say_waiting() -> None:
        terminal.warn(f"waiting for the item lock at {lock_path}")

    with ExitStack() as held:
        try:
            held.enter_context(file_lock.held(lock_path, say_waiting))
        except OSError as error:
            raise ItemLockUnavailableError(
                f"cannot lock the item at {lock_path}: {error.strerror or str(error)}"
            ) from error
        yield


@contextmanager
def turn(
    context: RunContext,
    number: int,
    *,
    command: str,
    environment: Mapping[str, str],
    home: Path,
) -> Iterator[HeldItem]:
    """The per-item turn: holds the item's lock, reads it fresh through the target
    gate and yields that read with the state directory of the lock; the caller
    writes at most once before the turn ends. Not re-entrant."""
    with item_lock(context, number, environment=environment, home=home):
        fresh = fresh_item(context, number, command=command)
        yield HeldItem(
            **{field.name: getattr(fresh, field.name) for field in fields(fresh)},
            state_directory=repositories.state_directory(environment, home),
        )


def _written_body(current_body: str, line: int, outcome: Outcome, today: date) -> str:
    if isinstance(outcome, expectations.HeadReturn):
        return expectations.return_to_head(current_body, line, outcome, today)
    return expectations.rule_option(current_body, line, outcome, today)


def write_item_body(
    client: forge.ForgeWriter, number: int, new_body: str, *, replacing: str
) -> bool:
    """The one owner of an item-body write: `replacing` is the text the caller
    read under the item's lock. A body equal to it writes nothing and returns
    False, since a write that repeats the current body leaves no revision for
    the port's check to find."""
    if new_body == replacing:
        return False
    client.update_item_body(number, new_body, replacing=replacing)
    return True


def _committed(context: RunContext, fresh: FreshItem, new_body: str) -> Committed:
    """Writes `new_body` once and reads back the lines it holds."""
    write_item_body(context.forge_writer, fresh.number, new_body, replacing=fresh.body)
    lines = tuple(expectations.expectation_lines(new_body, storage=fresh.storage))
    open_remaining = sum(map(expectations.is_open, lines))
    return Committed(fresh.number, fresh.title, lines, open_remaining)


def _committed_and_signalled(
    context: RunContext,
    fresh: FreshItem,
    new_body: str,
    state: Path,
) -> Committed:
    """`_committed`, then the item's signal touched (WAIT-12). A signal that
    cannot be touched never fails the write that stands: one warning goes to
    stderr and a waiting command learns the change by its slow read (WAIT-13)."""
    committed = _committed(context, fresh, new_body)
    signal = item_signal_path(context, fresh.number, state)
    try:
        signal.parent.mkdir(parents=True, exist_ok=True)
        signal.touch()
    except OSError as error:
        terminal.warn(
            f"WARNING: the ruling stands, but its signal at {signal} "
            f"could not be touched: {error.strerror or str(error)}"
        )
    return committed


def rule(
    context: RunContext,
    fresh: FreshItem,
    named: Sequence[LineOutcome],
    today: date,
    *,
    state: Path,
) -> Committed:
    """Folds every named line over the fresh body with the one date `today` and
    writes it once, then touches the item's signal. Raises `protocol.ClaimError`
    by name for every refusal (already ruled, out of range, a changed card, a
    bad outcome) before the write, so none of the lines is stored (RULE-29)."""
    new_body = fresh.body
    for line in named:
        new_body = _written_body(new_body, line.index, line.outcome, today)
    return _committed_and_signalled(context, fresh, new_body, state)


def withdraw(
    context: RunContext,
    fresh: FreshItem,
    indexes: Sequence[int],
    today: date,
    *,
    state: Path,
) -> Committed:
    """Withdraws every named line of the fresh body with the one date `today`
    and writes it once, then touches the item's signal. Raises
    `protocol.ClaimError` by name for every refusal (out of range, already
    withdrawn, ruled) before the write, so none of the lines is stored
    (WITHDRAW-04)."""
    new_body = fresh.body
    for index in indexes:
        new_body = expectations.withdraw_line(new_body, index, today)
    return _committed_and_signalled(context, fresh, new_body, state)


def _refuse_a_shape_verdict(check: body.BodyShapeCheck, verdict: body.BodyShapeVerdict) -> None:
    if check.verdict is verdict:
        raise protocol.ClaimError("; ".join(check.defects))


def _inbox_lists(fresh: FreshItem) -> bool:
    return fresh.state is forge.ItemState.OPEN and fresh.author_is_member


def _refuse_an_item_the_inbox_omits(fresh: FreshItem, noun: str) -> None:
    """Refuses a closed item and one a non-member wrote: the inbox and the board
    list neither, so a `noun` written on it would show nowhere."""
    if _inbox_lists(fresh):
        return
    if fresh.state is not forge.ItemState.OPEN:
        raise protocol.ClaimError(
            f"item {fresh.number} is closed; a {noun} on it would show nowhere"
        )
    raise protocol.ClaimError(
        f"item {fresh.number} was not written by a member; its {noun}s are not listed"
    )


def _refuse_a_recording_the_store_lacks(state: Path, line: expectations.OptionLine) -> None:
    if line.recording is not None and not recordings.is_stored(state, line.recording):
        raise protocol.ClaimError(
            f"recording {line.recording} is not in the recording store; "
            "add the file with aco recording add"
        )


def ask(
    context: RunContext,
    fresh: FreshItem,
    card: Mapping[str, object],
    *,
    state: Path,
    asked_by: str | None = None,
) -> Asked:
    """Puts the option line `card` on the fresh item, dated by the run's clock,
    asked by the role `asked_by` when it names one, and written once. It refuses a closed
    item and one a non-member wrote (the inbox and the board list neither), a card the
    grammar refuses, a body that would not read back, and a `recording` that the store in
    `state` does not hold whole, also when the same card already stands; the same card already
    on the item then answers that line, the first by index, and writes nothing;
    only then an incomplete body refuses. Raises `protocol.ClaimError` by name for
    every refusal, before the write."""
    _refuse_an_item_the_inbox_omits(fresh, "card")
    new_body = expectations.ask_line(fresh.body, card, context.today(), asked_by)
    shape = body.body_shape_check(new_body, storage=fresh.storage)
    _refuse_a_shape_verdict(shape, body.BodyShapeVerdict.MALFORMED)
    *standing, asked = expectations.expectation_lines(new_body, storage=fresh.storage)
    asked = cast(expectations.OptionLine, asked)
    _refuse_a_recording_the_store_lacks(state, asked)
    for line in standing:
        if isinstance(line, expectations.OptionLine) and line.card_hash == asked.card_hash:
            return Asked(line, written=False)
    _refuse_a_shape_verdict(shape, body.BodyShapeVerdict.INCOMPLETE)
    _committed(context, fresh, new_body)
    return Asked(asked, written=True)


@dataclass(frozen=True)
class _Labelling:
    """The label an item is opened or marked with and what repeating the same call does after
    setting it (`finishes`, text that follows "set it")."""

    label: str
    finishes: str = ""


_AS_A_STEP = _Labelling(workboard.NEEDS_OPERATOR_LABEL)
_AS_A_RECORD = _Labelling(item_said_twice.SAID_TWICE_LABEL, " and close it")


def _set_label(
    client: forge.ForgeWriter, number: int, labelling: _Labelling, *, standing: str
) -> None:
    """Sets the label of `labelling` on item `number`. A refusal says what `standing` already
    holds and that repeating the same call sets the label and finishes the rest."""
    try:
        client.add_label(number, labelling.label)
    except protocol.ClaimError as error:
        raise protocol.ClaimError(
            f"{standing}, but the label {labelling.label} was not set: {error}; "
            f"repeat the same call to set it{labelling.finishes} once that cause is gone"
        ) from error


def _open_labelled_task(
    client: forge.ForgeWriter, title: str, opened: str, labelling: _Labelling, *, holding: str
) -> int:
    """Opens a task named `title` with the body `opened`, sets the label of `labelling` on it
    and answers its number. A failure after the item exists names it and what it `holding`, and
    says repeating the same call finishes it."""
    try:
        number = client.create_issue(title=title, body=opened, kind=body.ItemKind.TASK)
    except forge.ForgeIssueTypeNotSetError as error:
        raise protocol.ClaimError(
            f"{error}; repeat the same call to set the label "
            f"{labelling.label}{labelling.finishes}, then set the issue type on the forge by hand"
        ) from error
    _set_label(client, number, labelling, standing=f"#{number} was opened with {holding}")
    return number


def mark_step(context: RunContext, fresh: FreshItem, step: str, card: item_step.StepCard) -> None:
    """Writes `step` as the operator wait (`wait.operator`), and `card` as the `step`
    table, of the fresh item, every other field (`next` included) and byte kept, then sets
    the label of an operator-only step. A body equal to the
    fresh one writes nothing and the label is set all the same, so a repeat
    finishes a call whose label failed. Raises `protocol.ClaimError` by name for
    a closed item and one a non-member wrote, before the write. The `step` table stores
    only the role `card` names: a `card` that names none writes none, over a table that
    stored one too."""
    _refuse_an_item_the_inbox_omits(fresh, "step")
    wait = item_wait.operator_wait_table(step, context.today(), fresh.located.data)
    folded = {
        **fresh.located.data,
        item_wait.WAIT_KEY: wait,
        item_step.STEP_KEY: item_step.step_table(card),
    }
    new_body = body.replace_block(fresh.body, fresh.located, folded)
    write_item_body(context.forge_writer, fresh.number, new_body, replacing=fresh.body)
    _set_label(
        context.forge_writer, fresh.number, _AS_A_STEP, standing=f"#{fresh.number} holds the step"
    )


WRITTEN_OVER_NOTE = (
    "Written over a change aco had not read; that change is only in the item's edit history."
)
"""The note of a write the forge's body check kept over a change aco had not read."""


@dataclass(frozen=True)
class StepAnswered:
    """How an answer to a step stands: whether the forge kept the written body over a
    change aco had not read (only in the edit history), and why the label of the step
    could not be removed, when it could not."""

    written_over: bool
    label_note: str | None

    @property
    def note(self) -> str | None:
        """The sentences a reader of the answer is owed, `None` when there are none."""
        notes = (WRITTEN_OVER_NOTE if self.written_over else None, self.label_note)
        return " ".join(filter(None, notes)) or None


def step_of(fresh: FreshItem) -> inbox.Step | None:
    """The step the operator is asked for on the fresh item, as the inbox lists it:
    `None` unless the inbox lists the item and its `wait` names the operator."""
    if not _inbox_lists(fresh):
        return None
    return inbox.step_in(fresh.number, fresh.title, fresh.body, storage=fresh.storage)


def _unlabelled_as_a_step(client: forge.ForgeWriter, number: int) -> str | None:
    """Removes the label of an operator-only step from item `number`; the note that
    names the repair when the forge refused, `None` once it is gone."""
    label = workboard.NEEDS_OPERATOR_LABEL
    try:
        client.remove_label(number, label)
    except protocol.ClaimError as error:
        repair = f"gh issue edit {number} --remove-label {label}"
        return f"The label {label} was not removed: {error}; remove it with {repair}"
    return None


def _without_step(fresh: FreshItem) -> dict[str, object]:
    """The fresh block's fields but its `wait` and `[step]` table, whatever form the table has."""
    return {
        key: value
        for key, value in fresh.located.data.items()
        if key not in (item_wait.WAIT_KEY, item_step.STEP_KEY)
    }


class NoStepError(protocol.ClaimError):
    """WITHDRAW-21: an item whose block holds no `wait` on the operator."""


@dataclass(frozen=True)
class StepWithdrawn:
    """The step a head took back, as its `wait` named it, the `now` written for it, and why
    the label of the step could not be removed, when it could not."""

    step: str
    now: str
    label_note: str | None


def withdraw_step(context: RunContext, fresh: FreshItem, reason: str) -> StepWithdrawn:
    """Takes back the step of the fresh item: its `wait` and `step` table go and `now` says
    the head withdrew it for `reason`, every other field and byte is kept, and the item stays
    open and its signal untouched (WITHDRAW-20). The body is written once; only after a
    write that stands is the label removed (a state-ref item has none). Raises `NoStepError`
    before the write unless the item's `wait` names the operator, and the forge's own error for
    a write that was not verified, leaving the label."""
    wait = item_wait.parse_wait(fresh.located.data)
    if not item_wait.waits_on_operator(wait):
        raise NoStepError(
            f"{items.item_label(fresh.number, fresh.storage)} waits on no step of the operator"
        )
    now = item_step.withdrawn_now(wait.step, context.today(), reason)
    withdrawn = {**_without_step(fresh), "now": now}
    _committed(context, fresh, body.replace_block(fresh.body, fresh.located, withdrawn))
    if fresh.storage is not body.Storage.GITHUB:
        return StepWithdrawn(wait.step, now, None)
    return StepWithdrawn(wait.step, now, _unlabelled_as_a_step(context.forge_writer, fresh.number))


def answer_step(
    context: RunContext,
    fresh: FreshItem,
    step: inbox.Step,
    result: item_step.StepResult,
    channel: item_step.AnswerChannel,
) -> StepAnswered:
    """Writes the operator's `result` to `step`, the one `step_of` read from the fresh
    item: the `wait` and the `step` table go and `now` tells the outcome, every other
    field (`next` included) and byte is kept. The body is written once; only after
    a write that stands, verified or kept over a change aco had not read, the label of
    the step is removed (a state-ref item has none). The item stays open. Raises the
    forge's own error for a write that was lost or not verified, leaving the label."""
    now = item_step.answered_now(step.wait_text, result, context.today(), channel)
    new_body = body.replace_block(fresh.body, fresh.located, {**_without_step(fresh), "now": now})
    written_over = False
    try:
        write_item_body(context.forge_writer, fresh.number, new_body, replacing=fresh.body)
    except forge.ForgeBodyOverwrittenError as error:
        if not error.kept:
            raise
        written_over = True
    if fresh.storage is not body.Storage.GITHUB:
        return StepAnswered(written_over, None)
    return StepAnswered(written_over, _unlabelled_as_a_step(context.forge_writer, fresh.number))


@dataclass(frozen=True)
class StepAnswerRequest:
    """What a caller asks of the step turn: `result` the operator gave, told as given through
    `channel`, to the step `check` accepts."""

    result: item_step.StepResult
    channel: item_step.AnswerChannel
    check: Callable[[inbox.Step], bool]


def answer_step_in_turn(
    context: RunContext,
    number: int,
    request: StepAnswerRequest,
    *,
    environment: Mapping[str, str],
    home: Path,
) -> StepAnswered | None:
    """The one turn that answers a step: reads item `number` fresh, runs the `request`'s `check`
    on the step that read shows and, when it passes, writes its `result` with `answer_step`, told
    as given through its `channel`. `None` writes nothing: the item holds no step for the
    operator or `check` refused the one it holds. Raises what `turn` and `answer_step` raise."""
    with turn(context, number, command="step", environment=environment, home=home) as fresh:
        step = step_of(fresh)
        if step is None or not request.check(step):
            return None
        return answer_step(context, fresh, step, request.result, request.channel)


def open_step_item(context: RunContext, title: str, step: str, card: item_step.StepCard) -> int:
    """Opens a task named `title` that waits on `step` for the operator, holds
    `card` as its `step` table and says in its `next` to act on the answer, sets the
    label of an operator-only step on it and answers its number. A failure after
    the item exists names it and says repeating the same call finishes it."""
    fields = {
        "now": f"Opened by the step tool on {context.today().isoformat()}.",
        "next": item_step.NEXT_OF_STEP_ITEM,
        item_wait.WAIT_KEY: item_wait.operator_wait_table(step, context.today()),
        item_step.STEP_KEY: item_step.step_table(card),
        "done_when": (
            "The operator has given the step an Erfolgreich answer, or the head has acted "
            "on its note; its wait and the label "
            f"{workboard.NEEDS_OPERATOR_LABEL} are cleared."
        ),
    }
    opened = body.prose_above_fresh_block(
        "This item waits on a step only the operator can take.", fields
    )
    return _open_labelled_task(context.forge_writer, title, opened, _AS_A_STEP, holding="the step")


@dataclass(frozen=True)
class SaidTwiceWritten:
    """The item a `record_said_twice` call answers and whether the call opened it."""

    item: int
    created: bool


def _record_body(table: Mapping[str, object], today: date) -> str:
    fields = {
        "now": item_said_twice.now_of_record(today),
        "next": item_said_twice.NEXT,
        item_said_twice.SAID_TWICE_KEY: table,
        "done_when": item_said_twice.DONE_WHEN,
    }
    return body.prose_above_fresh_block(item_said_twice.PROSE, fields)


def _standing_record(
    records: Sequence[inbox.SaidTwiceRecord], table: Mapping[str, object]
) -> inbox.SaidTwiceRecord | None:
    """The lowest-numbered of `records` whose words carry the hash of `table`'s: the record
    an earlier call of the same words left."""
    words_hash = item_said_twice.words_hash_of(table)
    return min(
        (record for record in records if item_said_twice.words_hash_of(record.table) == words_hash),
        key=lambda record: record.number,
        default=None,
    )


def _refuse_another_record(record: inbox.SaidTwiceRecord, told: item_said_twice.SaidTwice) -> None:
    """Raises `protocol.ClaimError` naming `record` and each of `title`, `cause` and
    `concerns` in which it differs from this call."""
    stored = record.table
    differing = [
        key
        for key, kept, given in (
            ("title", record.title, told.title),
            (item_said_twice.CAUSE_KEY, stored[item_said_twice.CAUSE_KEY], told.cause),
            (item_said_twice.CONCERNS_KEY, stored[item_said_twice.CONCERNS_KEY], told.concerns),
        )
        if kept != given
    ]
    if differing:
        number = record.number
        raise protocol.ClaimError(
            f"#{number} already records these words with another {', '.join(differing)}; "
            f"correct it with aco item edit {number} --base <body_hash>; "
            f"aco item show {number} --json prints the body_hash"
        )


def _close_record(close: Callable[[int], None], number: int) -> None:
    """Closes record `number`. A refusal says the record is labelled and that repeating the
    same call closes it."""
    try:
        close(number)
    except protocol.ClaimError as error:
        raise protocol.ClaimError(
            f"#{number} holds the record and the label {item_said_twice.SAID_TWICE_LABEL}, "
            f"but was not closed: {error}; repeat the same call to close it once that cause is gone"
        ) from error


def record_said_twice(
    context: RunContext,
    told: item_said_twice.SaidTwice,
    table: Mapping[str, object],
    *,
    close: Callable[[int], None],
) -> SaidTwiceWritten:
    """Opens a task titled as `told` holding `table` as its `said_twice` table, labels it and
    closes it with `close`, unless a member's item already holds the same words: that one is
    answered, a still-open one labelled and closed again, a closed one left as it is. Raises
    `protocol.ClaimError` naming the record when the same words stand with another title,
    cause or concern, before any write, and naming the item when a step after its creation
    failed, which repeating the same call finishes."""
    standing = _standing_record(inbox.said_twice_records(context), table)
    if standing is None:
        number = _open_labelled_task(
            context.forge_writer,
            told.title,
            _record_body(table, context.today()),
            _AS_A_RECORD,
            holding="the record",
        )
        _close_record(close, number)
        return SaidTwiceWritten(number, created=True)
    _refuse_another_record(standing, told)
    if standing.is_open:
        _set_label(
            context.forge_writer,
            standing.number,
            _AS_A_RECORD,
            standing=f"#{standing.number} holds the record",
        )
        _close_record(close, standing.number)
    return SaidTwiceWritten(standing.number, created=False)
