"""The `peer` command (`docs/specs/peer.spec.md`): a short message from one head to another on
this machine, and the read that shows it once and removes it."""

import argparse
import functools
import os
import secrets
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from functools import partial
from pathlib import Path

from . import (
    inbox,
    peer_mailbox,
    peer_session,
    protocol,
    report,
    repositories,
    session,
    terminal,
    usage,
)
from .session import RunContext

# The clock and the token a message's id is made of; a test replaces them.
clock: Callable[[], datetime] = session.utc_now
random_token: Callable[[], str] = partial(secrets.token_hex, 4)


class _PeerReason(StrEnum):
    """`aco peer`'s own `--json` `reason` vocabulary (`docs/specs/peer.spec.md`): `sent` and
    `read` are the successes."""

    SENT = "sent"
    READ = "read"
    INVALID_USAGE = "invalid_usage"
    NO_ADDRESS = "no_address"
    NOT_FOUND = "not_found"
    TOO_LARGE = "too_large"
    MAILBOX_FULL = "mailbox_full"
    UNREADABLE_MESSAGE = "unreadable_message"
    UNAVAILABLE = "unavailable"


class RepoNotMeaningfulError(protocol.ClaimError):
    """PEER-01: a mailbox belongs to the session, not to a repository."""


class InvalidTargetError(protocol.ClaimError):
    """PEER-08: a target that is neither a repository label nor an agent name."""


class UnprintableMessagesError(protocol.ClaimUnavailableError):
    """PEER-20: the messages could not be written out, so none was removed."""


# Each refusal's `--json` `reason`, by its type; any other refusal is `unavailable`.
_REFUSAL_REASONS: report.RefusalReasons[_PeerReason] = (
    (RepoNotMeaningfulError, _PeerReason.INVALID_USAGE),
    (InvalidTargetError, _PeerReason.INVALID_USAGE),
    (peer_mailbox.InvalidBodyError, _PeerReason.INVALID_USAGE),
    (peer_session.NoAddressError, _PeerReason.NO_ADDRESS),
    (peer_session.NotAnAddressError, _PeerReason.NO_ADDRESS),
    (inbox.RepositoryNotFoundError, _PeerReason.NOT_FOUND),
    (peer_mailbox.BodyTooLargeError, _PeerReason.TOO_LARGE),
    (peer_mailbox.MailboxFullError, _PeerReason.MAILBOX_FULL),
    (peer_mailbox.UnreadableMessageError, _PeerReason.UNREADABLE_MESSAGE),
)


def add_parser(commands: usage.Subcommands, name: str) -> None:
    command = commands.add_parser(
        name, help="send a short message to another head on this machine, or read the ones sent"
    )
    command.subcommands = usage.Subcommands(command, "peer_command")
    helps = {
        "send": "send the message on stdin to a repository's head (owner/name) or an agent's name",
        "read": "print this session's messages once and remove them",
    }
    verbs = {verb: command.subcommands.add_parser(verb, help=text) for verb, text in helps.items()}
    verbs["send"].add_argument("address", metavar="ADDRESS", help="who the message is for")
    for verb in verbs.values():
        report.add_json_flag(verb)


def _target(label: str, discover: Callable[[], repositories.Discovery]) -> str:
    """The address a message to `label` goes to: a repository label the scan found, or an agent
    name that is no repository's short name."""
    if "/" in label:
        return inbox.repository_labelled(discover(), label).label
    if not peer_mailbox.is_agent_name(label):
        raise InvalidTargetError(
            f"{label} is no peer address: use {peer_mailbox.AGENT_NAME_RULE}, "
            "or the owner/name of a repository"
        )
    for repository in discover().repositories:
        if repository.label.rpartition("/")[2].lower() == label.lower():
            raise InvalidTargetError(
                f"address the head of {repository.label} as {repository.label}"
            )
    return label


def _body_on_stdin() -> str:
    """The message body piped in; one that stdin does not carry is empty."""
    try:
        text = report.read_piped_body() if report.stdin_carries_a_body() else ""
    except protocol.ClaimError as error:
        raise peer_mailbox.InvalidBodyError(str(error)) from error
    return peer_mailbox.checked_body(text)


def _send(parsed: argparse.Namespace, now: Callable[[], datetime], token: Callable[[], str]) -> int:
    body = _body_on_stdin()
    discover = functools.cache(inbox.discovered)
    sender = peer_session.session_address(discover)
    target = _target(parsed.address, discover)
    sent_at = now()
    message = peer_mailbox.Message(
        peer_mailbox.message_id(sent_at, token()), sender, target, sent_at, body
    )
    peer_mailbox.deliver(repositories.state_directory(os.environ, Path.home()), message)
    if parsed.json:
        report.emit_json(True, _PeerReason.SENT, id=message.id, to=target)
    else:
        terminal.say(f"SENT {message.id} to {target}")
    return 0


def _message_lines(message: peer_mailbox.Message) -> tuple[str, ...]:
    """A message as `read` prints it: the header, then the body indented, so that no body line
    passes for a header."""
    header = (
        f"PEER {protocol.terminal_text(message.id)} from {protocol.terminal_text(message.sender)} "
        f"at {message.sent_at.isoformat(timespec='seconds')}"
    )
    body = protocol.terminal_block(message.body.rstrip("\n")).split("\n")
    return (header, *(f"  {line}" for line in body))


def _emit_json(messages: tuple[peer_mailbox.Message, ...]) -> None:
    report.emit_json(
        True,
        _PeerReason.READ,
        messages=[
            {
                "id": message.id,
                "from": message.sender,
                "sent_at": message.sent_at.isoformat(timespec="seconds"),
                "body": message.body,
            }
            for message in messages
        ],
    )


def _emit_text(messages: tuple[peer_mailbox.Message, ...], address: str) -> None:
    if not messages:
        terminal.say(f"NO PEER MESSAGES for {address}")
    for message in messages:
        for line in _message_lines(message):
            terminal.say(line)


def _print_messages(
    messages: tuple[peer_mailbox.Message, ...], address: str, *, as_json: bool
) -> None:
    """Every message written out and flushed, or a refusal before any is removed."""
    try:
        if as_json:
            _emit_json(messages)
        else:
            _emit_text(messages, address)
        terminal.flush()
    except (AttributeError, OSError, ValueError) as error:
        raise UnprintableMessagesError(
            f"cannot print the messages: {error}; none was removed"
        ) from error


def _read(parsed: argparse.Namespace) -> int:
    address = peer_session.session_address(inbox.discovered)
    directory = peer_mailbox.mailbox_directory(
        repositories.state_directory(os.environ, Path.home()), address
    )
    held = peer_mailbox.contents(directory)
    if held.unreadable:
        raise held.unreadable[0]
    if held.messages:
        peer_mailbox.require_removable(directory)
    _print_messages(held.messages, address, as_json=parsed.json)
    for message in held.messages:
        try:
            peer_mailbox.remove(directory, message.id)
        except OSError as error:
            terminal.warn(
                f"WARNING: {message.id} stays in the mailbox and shows again on the next read: "
                f"{error.strerror or error}"
            )
    return 0


def _run_peer(parsed: argparse.Namespace) -> int:
    if parsed.repo is not None:
        raise RepoNotMeaningfulError("peer takes no --repo: a mailbox belongs to the session")
    if parsed.peer_command == "send":
        return _send(parsed, clock, random_token)
    return _read(parsed)


def run(parsed: argparse.Namespace, _context: RunContext) -> int:
    return report.refusing_by_type(
        partial(_run_peer, parsed),
        _REFUSAL_REASONS,
        _PeerReason.UNAVAILABLE,
        as_json=parsed.json,
    )
