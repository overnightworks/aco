"""The `wait` command (`docs/specs/wait.spec.md`): a session that asked the operator a
card learns the answer when it is recorded, and an idle head learns that its board
has something to do, by running this command in the background and waking when it
ends."""

import argparse
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from pathlib import Path

from . import (
    board_wait,
    body,
    decide,
    expectations,
    forge,
    inbox,
    items,
    peer_mailbox,
    peer_session,
    protocol,
    report,
    repositories,
    terminal,
    usage,
)
from .session import RepoMeaninglessUnderStateRefError, RunContext

# How often the item's signal file is looked at, and how often the item is read
# although the signal did not move: an answer written outside aco never touches it.
SIGNAL_POLL_SECONDS = 2.0
ITEM_READ_SECONDS = 600.0

# The pause and the clock `run` hands to the wait; a test replaces them.
pause_between_checks = time.sleep
clock = time.monotonic


def add_parser(commands: usage.Subcommands, name: str) -> None:
    """`wait`'s parser: the item with its repeatable `--line N`, or neither of them
    to wait on the repository's board."""
    parser = commands.add_parser(
        name,
        help="wait until an expectation line is ruled, returned or withdrawn, "
        "or, with no item, until the board has something to do",
    )
    report.add_lines_arguments(
        parser,
        item_help="the item whose lines are waited on; leave it out to wait on the board",
        lines_help="the 1-based expectation line index, as rulings prints it; "
        "repeat it to wait on several lines of the item",
    )
    _add_peer_flag(parser)


def _add_peer_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--peer",
        action="store_true",
        help="wait on this session's peer mailbox alone, also outside a checkout",
    )


class _WaitReason(StrEnum):
    """`aco wait`'s own `--json` `reason` vocabulary (`docs/specs/wait.spec.md`):
    `changed`, `actionable` and `peer` are the successes."""

    CHANGED = "changed"
    ACTIONABLE = "actionable"
    AUDIT_DUE = "audit_due"
    PEER = "peer"
    INVALID_ITEM = "invalid_item"
    LINE_OUT_OF_RANGE = "line_out_of_range"
    INVALID_USAGE = "invalid_usage"
    NO_ADDRESS = "no_address"
    UNREADABLE_MESSAGE = "unreadable_message"
    UNAVAILABLE = "unavailable"


class ItemClosedError(protocol.ClaimError):
    """WAIT-04: a closed item has nothing left to wait for."""


class HalfATargetError(protocol.ClaimError):
    """WAIT-21: `--line` without an item, or an item without `--line`."""


class PeerWaitTargetError(protocol.ClaimError):
    """WAIT-41: `--peer` with an item, `--line` or `--repo`."""


# Each refusal's `--json` `reason`, by its type; any other refusal is a forge
# that failed, `unavailable`.
_REFUSAL_REASONS: report.RefusalReasons[_WaitReason] = (
    (decide.InvalidTargetError, _WaitReason.INVALID_ITEM),
    (ItemClosedError, _WaitReason.INVALID_ITEM),
    (expectations.ExpectationOutOfRangeError, _WaitReason.LINE_OUT_OF_RANGE),
    (RepoMeaninglessUnderStateRefError, _WaitReason.INVALID_USAGE),
    (HalfATargetError, _WaitReason.INVALID_USAGE),
    (PeerWaitTargetError, _WaitReason.INVALID_USAGE),
    (peer_session.NoAddressError, _WaitReason.NO_ADDRESS),
    (peer_session.NotAnAddressError, _WaitReason.NO_ADDRESS),
    (peer_mailbox.UnreadableMessageError, _WaitReason.UNREADABLE_MESSAGE),
)


@dataclass(frozen=True)
class ChangedLine:
    """A named line that is no longer open, and the state `aco rulings` prints for it."""

    index: int
    state: str


def _changed_lines(fresh: decide.FreshItem, named: Sequence[int]) -> tuple[ChangedLine, ...]:
    """The named lines of the fresh item that no longer wait on the operator, in
    the item's order."""
    lines = expectations.expectation_lines(fresh.body, storage=fresh.storage)
    for index in named:
        if not 1 <= index <= len(lines):
            raise expectations.ExpectationOutOfRangeError(
                f"line {index} out of range: this item has {len(lines)} expectation line(s)"
            )
    return tuple(
        ChangedLine(index, expectations.expectation_line_state(lines[index - 1]))
        for index in sorted(named)
        if not board_wait.waits_on_the_operator(lines[index - 1])
    )


def _refuse_a_closed_item(fresh: decide.FreshItem) -> None:
    if fresh.state is not forge.ItemState.OPEN:
        label = items.item_label(fresh.number, fresh.storage)
        raise ItemClosedError(f"{label} is closed; there is nothing to wait for")


def _emit_changed(
    changed: Sequence[ChangedLine], number: int, storage: body.Storage, *, as_json: bool
) -> None:
    if as_json:
        lines = [{"index": line.index, "state": line.state} for line in changed]
        report.emit_json(True, _WaitReason.CHANGED, item=number, lines=lines)
        return
    label = items.item_label(number, storage)
    for line in changed:
        terminal.say(f"CHANGED {label} line {line.index}: {line.state}")


def _reread_or_failure(
    context: RunContext, number: int
) -> decide.FreshItem | forge.ForgeTransientError:
    """A later read of the item, fresh from the store; a transient forge failure
    is returned, every other refusal raised."""
    try:
        return decide.fresh_item(context.observed_afresh(), number, command="wait")
    except forge.ForgeTransientError as error:
        return error


def _say_still_waiting(failure: forge.ForgeTransientError) -> None:
    terminal.warn(f"WARNING: the item could not be read, still waiting: {failure}")


def _first_read(
    context: RunContext, number: int, pause: Callable[[float], None]
) -> decide.FreshItem:
    """The item's first read. Any failure but a rate limit refuses; a rate limit is said once,
    and the read is tried again at the retry time (WAIT-22)."""
    failures = board_wait.FailureRun(_say_still_waiting)
    reading = context
    while True:
        try:
            return decide.fresh_item(reading, number, command="wait")
        except forge.ForgeRateLimitedError as limited:
            failures.add(limited)
            pause(board_wait.retry_seconds(limited, context.now()))
            reading = context.observed_afresh()


def _read_due(*, moved: bool, now: float, last_read: float, retry_at: float | None) -> bool:
    """Whether the item is read now: at the retry time a rate limit set, and then not before
    even if the signal moved; otherwise when the signal moved or `ITEM_READ_SECONDS` passed."""
    if retry_at is not None:
        return now >= retry_at
    return moved or now - last_read >= ITEM_READ_SECONDS


def _retry_at(failure: forge.ForgeTransientError, context: RunContext, now: float) -> float | None:
    """When a failed read is tried again: at the reset a rate limit named, else on the
    ordinary schedule (`None`)."""
    if not isinstance(failure, forge.ForgeRateLimitedError):
        return None
    return now + board_wait.retry_seconds(failure, context.now())


def _wait_for_lines(
    parsed: argparse.Namespace,
    context: RunContext,
    pause: Callable[[float], None],
    now: Callable[[], float],
) -> int:
    """`wait`'s own work, every refusal raised by name for `run` to report. The
    item is read once, then again only when its signal moved or `ITEM_READ_SECONDS`
    passed; the signal's time is taken before each read, so a ruling between the
    two moves it again. A reread observes the state ref anew: under `state-ref`
    a context reads it once."""
    number = int(parsed.item)
    named = tuple(dict.fromkeys(parsed.lines))
    # The target's own refusals (`--repo` under `state-ref`) come before anything is watched.
    _ = context.repository_id
    state = repositories.state_directory(os.environ, Path.home())
    signal = decide.item_signal_path(context, number, state)
    watched = board_wait.signal_modified(signal)
    fresh = _first_read(context, number, pause)
    _refuse_a_closed_item(fresh)
    changed = _changed_lines(fresh, named)
    last_read = now()
    failures = board_wait.FailureRun(_say_still_waiting)
    retry_at: float | None = None
    while not changed:
        pause(SIGNAL_POLL_SECONDS)
        moved = board_wait.signal_modified(signal)
        if not _read_due(moved=moved != watched, now=now(), last_read=last_read, retry_at=retry_at):
            continue
        watched, last_read = moved, now()
        reread = _reread_or_failure(context, number)
        if isinstance(reread, forge.ForgeTransientError):
            failures.add(reread)
            retry_at = _retry_at(reread, context, now())
            continue
        failures.end()
        retry_at = None
        _refuse_a_closed_item(reread)
        changed = _changed_lines(reread, named)
    _emit_changed(changed, number, fresh.storage, as_json=parsed.json)
    return 0


def _peer_line(mail: board_wait.Mail) -> str:
    return f"PEER {protocol.terminal_text(mail.id)} from {protocol.terminal_text(mail.sender)}"


def _mail_json(messages: Sequence[board_wait.Mail]) -> list[dict[str, str]]:
    return [{"id": mail.id, "from": mail.sender} for mail in messages]


def _emit_board_end_json(
    end: board_wait.BoardEnd, storage: body.Storage, changed: list[dict[str, object]]
) -> None:
    """`reason` is `actionable` with an item named, else `audit_due` when an audit is due,
    else `changed` when lines changed, else `peer`; `lines` is carried when lines changed, and
    always with `changed`, `messages` when messages wait."""
    lines = {"lines": changed} if changed else {}
    messages = {"messages": _mail_json(end.messages)} if end.messages else {}
    if end.actionable_item is not None:
        item = items.item_json_reference(end.actionable_item, storage)
        report.emit_json(
            True, _WaitReason.ACTIONABLE, item=item, **lines, **messages, audits=end.audits_due
        )
    elif end.audits_due:
        report.emit_json(True, _WaitReason.AUDIT_DUE, **lines, **messages, audits=end.audits_due)
    elif changed:
        report.emit_json(
            True, _WaitReason.CHANGED, lines=changed, **messages, audits=end.audits_due
        )
    else:
        report.emit_json(True, _WaitReason.PEER, **messages, audits=end.audits_due)


def _emit_board_end(end: board_wait.BoardEnd, storage: body.Storage, *, as_json: bool) -> None:
    changed = [
        {
            "item": items.item_json_reference(line.item, storage),
            "index": line.index,
            "state": line.state,
        }
        for line in end.changed
    ]
    if as_json:
        _emit_board_end_json(end, storage, changed)
        return
    for mail in end.messages:
        terminal.say(_peer_line(mail))
    for name in end.audits_due:
        terminal.say(f"AUDIT {name}")
    if end.actionable_item is not None:
        terminal.say(f"ACTIONABLE {items.item_label(end.actionable_item, storage)}")
    for line in end.changed:
        terminal.say(
            f"CHANGED {items.item_label(line.item, storage)} line {line.index}: {line.state}"
        )


def _mailbox_directory(address: str) -> Path:
    return peer_mailbox.mailbox_directory(
        repositories.state_directory(os.environ, Path.home()), address
    )


def _mail_of(messages: Sequence[peer_mailbox.Message]) -> tuple[board_wait.Mail, ...]:
    return tuple(board_wait.Mail(message.id, message.sender) for message in messages)


def _waiting_mail(directory: Path) -> tuple[board_wait.Mail, ...]:
    """The messages in the mailbox `directory`, in the order they were sent, or the refusal a
    mailbox that cannot be read, or an entry that is no message, brings."""
    held = peer_mailbox.contents(directory)
    if held.unreadable:
        raise held.unreadable[0]
    return _mail_of(held.messages)


def _bare_wait_mail() -> board_wait.MailCheck:
    """WAIT-32 to WAIT-38: the messages waiting for this session, for the wait on the
    board. A session with no address, or no config file, watches the board alone; any other
    trouble with the mailbox is said once, skipping what cannot be read, and never ends the
    wait or refuses it."""
    said: set[str] = set()

    def say_once(sentence: str) -> None:
        if sentence not in said:
            said.add(sentence)
            terminal.warn(f"WARNING: {sentence}")

    def no_mail() -> tuple[board_wait.Mail, ...]:
        return ()

    try:
        address = peer_session.watched_address(inbox.discovered)
    except protocol.ClaimError as error:
        say_once(f"peer mail is not watched: {error}")
        return no_mail
    if address is None:
        return no_mail
    directory = _mailbox_directory(address)

    def waiting() -> tuple[board_wait.Mail, ...]:
        try:
            held = peer_mailbox.contents(directory)
        except protocol.ClaimError as error:
            say_once(f"peer mail is not watched: {error}")
            return ()
        for unreadable in held.unreadable:
            say_once(str(unreadable))
        return _mail_of(held.messages)

    return waiting


def _wait_on_the_board(
    parsed: argparse.Namespace,
    context: RunContext,
    pause: Callable[[float], None],
    now: Callable[[], float],
) -> int:
    """WAIT-14: the repository's board, until `aco next` names an action or a line
    that waited on the operator stops, or a message arrives for this session."""
    end = board_wait.wait_for_board(
        context, board_wait.WaitClock(pause, now, SIGNAL_POLL_SECONDS), _bare_wait_mail()
    )
    _emit_board_end(end, context.config.storage, as_json=parsed.json)
    return 0


def _wait_on_the_mailbox(parsed: argparse.Namespace, pause: Callable[[float], None]) -> int:
    """WAIT-39: this session's mailbox alone, with no board and no forge, until a message is
    in it."""
    directory = _mailbox_directory(peer_session.session_address(inbox.discovered))
    messages = _waiting_mail(directory)
    while not messages:
        pause(SIGNAL_POLL_SECONDS)
        messages = _waiting_mail(directory)
    if parsed.json:
        report.emit_json(True, _WaitReason.PEER, messages=_mail_json(messages))
        return 0
    for mail in messages:
        terminal.say(_peer_line(mail))
    return 0


def _wait(
    parsed: argparse.Namespace,
    context: RunContext,
    pause: Callable[[float], None],
    now: Callable[[], float],
) -> int:
    """The board without an item, the item's lines with one, the mailbox with `--peer`; either
    the item or its lines without the other refuses, and `--peer` takes neither."""
    if parsed.peer:
        if parsed.item is not None or parsed.lines is not None or parsed.repo is not None:
            raise PeerWaitTargetError(
                "--peer waits on this session's mailbox alone: drop the item, --line and --repo"
            )
        return _wait_on_the_mailbox(parsed, pause)
    if (parsed.item is None) != (parsed.lines is None):
        raise HalfATargetError("wait needs an item together with --line, or neither of them")
    if parsed.item is None:
        return _wait_on_the_board(parsed, context, pause, now)
    return _wait_for_lines(parsed, context, pause, now)


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`wait` with its own `--json` refusals for the whole command."""
    return report.refusing_by_type(
        partial(_wait, parsed, context, pause_between_checks, clock),
        _REFUSAL_REASONS,
        _WaitReason.UNAVAILABLE,
        as_json=parsed.json,
    )
