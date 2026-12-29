"""The peer mailbox (`docs/specs/peer.spec.md`): one directory of message records per address
under aco's state directory, written whole or not at all, read in the order they were sent.

An address is any text; the mailbox of an address is named by the digest of its lowercased form,
so no address can reach another's directory. A message is data: nothing here gives it meaning."""

import hashlib
import json
import os
import re
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import protocol, whole_file
from .untyped_data import is_table

AGENT_NAME_RULE = (
    "letters, digits, '.', '_' and '-', starting with a letter or a digit, at most 64 characters"
)
_AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MAXIMUM_BODY_BYTES = 4096
MAXIMUM_UNREAD = 64
_DIRECTORY = "peer"
_RECORD_VERSION = 1
_RECORD_SUFFIX = ".json"
_ID = re.compile(r"\d{13}-[0-9a-f]{8}")
_TEXT_FIELDS = ("id", "from", "to", "sent_at", "body")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MILLISECOND = timedelta(milliseconds=1)


class MailboxUnavailableError(protocol.ClaimUnavailableError):
    """A mailbox that cannot be listed, written or removed from."""

    def __init__(self, directory: Path, detail: str) -> None:
        super().__init__(f"cannot use the mailbox at {directory}: {detail}")


class MailboxFullError(protocol.ClaimError):
    """An address already holds `MAXIMUM_UNREAD` unread messages."""

    def __init__(self, address: str) -> None:
        super().__init__(
            f"{address}'s mailbox holds {MAXIMUM_UNREAD} unread messages; "
            "send again once its head has read them"
        )


class InvalidBodyError(protocol.ClaimError):
    """A body that is blank, or is not UTF-8 text."""


class BodyTooLargeError(protocol.ClaimError):
    """A body longer than `MAXIMUM_BODY_BYTES`."""

    def __init__(self, size: int) -> None:
        super().__init__(f"the body is {size} bytes; at most {MAXIMUM_BODY_BYTES} are sent")


class UnreadableMessageError(protocol.ClaimError):
    """A mailbox entry that is no peer message record."""

    def __init__(self, path: Path, detail: str) -> None:
        super().__init__(f"{path} is no peer message: {detail}; remove it by hand")


@dataclass(frozen=True)
class Message:
    id: str
    sender: str
    to: str
    sent_at: datetime
    body: str

    def encoded(self) -> bytes:
        return json.dumps(
            {
                "version": _RECORD_VERSION,
                "id": self.id,
                "from": self.sender,
                "to": self.to,
                "sent_at": self.sent_at.isoformat(timespec="seconds"),
                "body": self.body,
            }
        ).encode("utf-8")


@dataclass(frozen=True)
class Contents:
    """What a mailbox holds: its messages in the order they were sent, and one error per entry
    that is no message, not raised."""

    messages: tuple[Message, ...]
    unreadable: tuple[UnreadableMessageError, ...]


def is_agent_name(text: str) -> bool:
    return _AGENT_NAME.fullmatch(text) is not None


def message_id(sent_at: datetime, token: str) -> str:
    """Epoch milliseconds, then `token`, so that ids sort by the time they were sent."""
    return f"{(sent_at - _EPOCH) // _MILLISECOND:013d}-{token}"


def checked_body(text: str) -> str:
    if not text.strip():
        raise InvalidBodyError("the body is empty: pipe the message on stdin")
    size = len(text.encode("utf-8"))
    if size > MAXIMUM_BODY_BYTES:
        raise BodyTooLargeError(size)
    return text


def mailbox_directory(state: Path, address: str) -> Path:
    return state / _DIRECTORY / hashlib.sha256(address.lower().encode("utf-8")).hexdigest()


def heading(identifier: str, sender: str) -> str:
    """How a message is named where it is listed: `PEER <id> from <sender>`, safe to print."""
    return f"PEER {protocol.terminal_text(identifier)} from {protocol.terminal_text(sender)}"


def _record_name(identifier: str) -> str:
    return f"{identifier}{_RECORD_SUFFIX}"


def _entry_names(directory: Path) -> list[str]:
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return []
    except OSError as error:
        raise MailboxUnavailableError(directory, error.strerror or str(error)) from error
    return sorted(name for name in names if not name.startswith(whole_file.TEMPORARY_PREFIX))


def _message_of(path: Path) -> Message:
    """The message `path` holds; `ValueError` names what is wrong with an entry that is none."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(error.strerror or str(error)) from error
    if not is_table(record) or record.get("version") != _RECORD_VERSION:
        raise ValueError(f"it is no version {_RECORD_VERSION} record")
    fields = {name: record.get(name) for name in _TEXT_FIELDS}
    if not all(isinstance(value, str) for value in fields.values()):
        raise ValueError(f"it lacks a text field of {', '.join(_TEXT_FIELDS)}")
    if _ID.fullmatch(str(fields["id"])) is None or _record_name(str(fields["id"])) != path.name:
        raise ValueError("its id does not name this file")
    return Message(
        str(fields["id"]),
        str(fields["from"]),
        str(fields["to"]),
        datetime.fromisoformat(str(fields["sent_at"])),
        str(fields["body"]),
    )


def contents(directory: Path) -> Contents:
    """Every entry of the mailbox `directory` (a missing one is empty), but the temporary files
    of a write that did not finish."""
    messages: list[Message] = []
    unreadable: list[UnreadableMessageError] = []
    for name in _entry_names(directory):
        try:
            messages.append(_message_of(directory / name))
        except ValueError as error:
            unreadable.append(UnreadableMessageError(directory / name, str(error)))
    return Contents(tuple(messages), tuple(unreadable))


def readable_messages(directory: Path) -> tuple[Message, ...]:
    """The messages of the mailbox `directory`, in the order they were sent; the first entry that
    is no message is raised, so that a strict reader refuses rather than skips it."""
    held = contents(directory)
    if held.unreadable:
        raise held.unreadable[0]
    return held.messages


def deliver(directory: Path, message: Message) -> None:
    """`message` in the mailbox `directory` of its address, refused when that holds
    `MAXIMUM_UNREAD` already; the count and the write are not atomic, so senders racing at the
    limit may pass it."""
    if len(_entry_names(directory)) >= MAXIMUM_UNREAD:
        raise MailboxFullError(message.to)
    try:
        whole_file.write(directory, _record_name(message.id), message.encoded())
    except OSError as error:
        raise MailboxUnavailableError(directory, error.strerror or str(error)) from error


def require_removable(directory: Path) -> None:
    """Refused unless messages can be removed from `directory`, before any is shown."""
    if not os.access(directory, os.W_OK | os.X_OK):
        raise MailboxUnavailableError(directory, "it is not writable")


def remove(directory: Path, identifier: str) -> None:
    """The message `identifier` removed; one already gone counts as removed."""
    with suppress(FileNotFoundError):
        (directory / _record_name(identifier)).unlink()
