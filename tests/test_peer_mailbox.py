"""The peer mailbox (`docs/specs/peer.spec.md`) over a temporary directory."""

import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from aco import peer_mailbox, whole_file

SENT_AT = datetime(2026, 12, 7, 9, 30, 15, 250_000, tzinfo=UTC)
ADDRESS = "example/alpha"


def a_message(
    *, token: str = "0a1b2c3d", to: str = ADDRESS, body: str = "hello"
) -> peer_mailbox.Message:
    return peer_mailbox.Message(
        peer_mailbox.message_id(SENT_AT, token),
        "probe-agy",
        to,
        SENT_AT.replace(microsecond=0),
        body,
    )


def mailbox_of(state: Path, address: str = ADDRESS) -> Path:
    return peer_mailbox.mailbox_directory(state, address)


def write_entry(directory: Path, name: str, content: bytes) -> None:
    whole_file.write(directory, name, content)


def record(**changes: object) -> bytes:
    fields: dict[str, object] = {
        "version": 1,
        "id": a_message().id,
        "from": "probe-agy",
        "to": ADDRESS,
        "sent_at": "2026-12-07T09:30:15+00:00",
        "body": "hello",
    }
    fields.update(changes)
    return json.dumps(fields).encode()


@pytest.mark.parametrize(
    ("text", "is_name"),
    [
        pytest.param("antigravity-e7a98c23", True, id="a-hyphenated-name"),
        pytest.param("a", True, id="one-character"),
        pytest.param("a" * 64, True, id="sixty-four-characters"),
        pytest.param("a" * 65, False, id="sixty-five-characters"),
        pytest.param("Claude head (coordinator)", False, id="spaces-and-parentheses"),
        pytest.param("-leading", False, id="leading-hyphen"),
        pytest.param("owner/name", False, id="a-slash"),
        pytest.param("", False, id="empty"),
    ],
)
def test_an_agent_name_is_letters_digits_and_separators(text: str, is_name: bool) -> None:
    assert peer_mailbox.is_agent_name(text) is is_name


def test_ids_sort_by_the_time_they_were_sent() -> None:
    earlier = peer_mailbox.message_id(SENT_AT, "ffffffff")
    later = peer_mailbox.message_id(SENT_AT + timedelta(milliseconds=1), "00000000")
    assert (earlier, sorted([later, earlier])) == ("1796635815250-ffffffff", [earlier, later])


def test_a_mailbox_directory_ignores_the_case_of_its_address_and_differs_per_address(
    tmp_path: Path,
) -> None:
    directories = [mailbox_of(tmp_path, address) for address in ("Example/Alpha", ADDRESS, "beta")]
    assert (directories[0] == directories[1], directories[1] == directories[2]) == (True, False)


def test_a_delivered_message_is_read_back_whole(tmp_path: Path) -> None:
    """Spec: PEER-16 -- a record holds the id, the sender, the target, the time and the body."""
    message = a_message(body="line one\nüber 日本\n")

    peer_mailbox.deliver(tmp_path, message)

    assert peer_mailbox.contents(mailbox_of(tmp_path)) == peer_mailbox.Contents((message,), ())


def test_the_mailbox_directory_is_made_by_the_first_delivery(tmp_path: Path) -> None:
    peer_mailbox.deliver(tmp_path, a_message())

    assert (tmp_path / "peer").is_dir()


def test_messages_come_in_the_order_they_were_sent(tmp_path: Path) -> None:
    later = a_message(token="00000000")
    earlier = peer_mailbox.Message(
        peer_mailbox.message_id(SENT_AT - timedelta(seconds=5), "ffffffff"),
        "probe-agy",
        ADDRESS,
        SENT_AT,
        "first",
    )
    peer_mailbox.deliver(tmp_path, later)
    peer_mailbox.deliver(tmp_path, earlier)

    held = peer_mailbox.contents(mailbox_of(tmp_path))

    assert [message.id for message in held.messages] == [earlier.id, later.id]


def test_a_mailbox_nobody_wrote_to_is_empty(tmp_path: Path) -> None:
    assert peer_mailbox.contents(mailbox_of(tmp_path)) == peer_mailbox.Contents((), ())


def test_a_temporary_file_of_an_unfinished_write_is_no_entry(tmp_path: Path) -> None:
    peer_mailbox.deliver(tmp_path, a_message())
    directory = mailbox_of(tmp_path)
    (directory / f"{whole_file.TEMPORARY_PREFIX}x").write_bytes(b"half a rec")

    held = peer_mailbox.contents(directory)

    assert (len(held.messages), held.unreadable) == (1, ())


@pytest.mark.parametrize(
    ("name", "content", "detail"),
    [
        pytest.param("junk.json", b"not json", "Expecting value", id="not-json"),
        pytest.param("junk.json", b'{"version": 1, "id"', "Expecting", id="truncated-json"),
        pytest.param("junk.json", b"\xff\xfe", "codec", id="not-utf-8"),
        pytest.param("junk.json", b"[1]", "no version 1 record", id="not-an-object"),
        pytest.param("junk.json", record(version=2), "no version 1 record", id="another-version"),
        pytest.param(
            "junk.json", record(body=7), "lacks a text field", id="a-field-that-is-no-text"
        ),
        pytest.param(
            "junk.json", record(id="x-y"), "does not name this file", id="an-id-of-no-shape"
        ),
        pytest.param(
            f"{a_message(token='11111111').id}.json",
            record(),
            "does not name this file",
            id="an-id-another-file-bears",
        ),
        pytest.param(
            f"{a_message().id}.json",
            record(sent_at="yesterday"),
            "Invalid isoformat",
            id="a-time-no-clock-reads",
        ),
    ],
)
def test_an_entry_that_is_no_message_is_named_and_the_others_are_kept(
    tmp_path: Path, name: str, content: bytes, detail: str
) -> None:
    peer_mailbox.deliver(tmp_path, a_message(token="22222222"))
    directory = mailbox_of(tmp_path)
    write_entry(directory, name, content)

    held = peer_mailbox.contents(directory)

    sentences = [str(error) for error in held.unreadable]
    assert len(held.messages) == 1
    assert len(sentences) == 1
    assert sentences[0].startswith(f"{directory / name} is no peer message: ")
    assert detail in sentences[0]


def test_an_entry_that_cannot_be_opened_is_no_message(tmp_path: Path) -> None:
    directory = mailbox_of(tmp_path)
    (directory / "folder.json").mkdir(parents=True)

    held = peer_mailbox.contents(directory)

    assert (held.messages, len(held.unreadable)) == ((), 1)


def test_a_body_of_the_limit_in_bytes_is_accepted() -> None:
    text = "a" * peer_mailbox.MAXIMUM_BODY_BYTES

    assert peer_mailbox.checked_body(text) == text


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("a" * (peer_mailbox.MAXIMUM_BODY_BYTES + 1), id="one-byte-over"),
        pytest.param("ü" * (peer_mailbox.MAXIMUM_BODY_BYTES // 2 + 1), id="bytes-not-characters"),
    ],
)
def test_a_body_over_the_limit_in_bytes_is_refused(text: str) -> None:
    with pytest.raises(peer_mailbox.BodyTooLargeError):
        peer_mailbox.checked_body(text)


@pytest.mark.parametrize("text", ["", " \n\t "], ids=["empty", "blank"])
def test_a_blank_body_is_refused(text: str) -> None:
    with pytest.raises(peer_mailbox.InvalidBodyError):
        peer_mailbox.checked_body(text)


def test_the_sixty_fifth_unread_message_is_refused_and_not_written(tmp_path: Path) -> None:
    for number in range(peer_mailbox.MAXIMUM_UNREAD):
        peer_mailbox.deliver(tmp_path, a_message(token=f"{number:08x}"))
    overflow = a_message(token="ffffffff")

    with pytest.raises(peer_mailbox.MailboxFullError):
        peer_mailbox.deliver(tmp_path, overflow)

    ids = [message.id for message in peer_mailbox.contents(mailbox_of(tmp_path)).messages]
    assert (len(ids), overflow.id in ids) == (peer_mailbox.MAXIMUM_UNREAD, False)


def test_the_sixty_fourth_unread_message_is_written(tmp_path: Path) -> None:
    for number in range(peer_mailbox.MAXIMUM_UNREAD):
        peer_mailbox.deliver(tmp_path, a_message(token=f"{number:08x}"))

    assert len(peer_mailbox.contents(mailbox_of(tmp_path)).messages) == peer_mailbox.MAXIMUM_UNREAD


def test_a_removed_message_leaves_the_others_and_a_gone_one_counts_as_removed(
    tmp_path: Path,
) -> None:
    first, second = a_message(token="00000001"), a_message(token="00000002")
    peer_mailbox.deliver(tmp_path, first)
    peer_mailbox.deliver(tmp_path, second)
    directory = mailbox_of(tmp_path)

    peer_mailbox.remove(directory, first.id)
    peer_mailbox.remove(directory, first.id)

    assert peer_mailbox.contents(directory) == peer_mailbox.Contents((second,), ())


def test_a_mailbox_that_cannot_be_listed_is_unavailable(tmp_path: Path) -> None:
    directory = mailbox_of(tmp_path)
    directory.parent.mkdir(parents=True)
    directory.write_text("a file where the mailbox should be", encoding="utf-8")

    with pytest.raises(peer_mailbox.MailboxUnavailableError):
        peer_mailbox.contents(directory)


def test_a_message_that_cannot_be_written_is_unavailable_and_leaves_no_file(
    tmp_path: Path,
) -> None:
    directory = mailbox_of(tmp_path)
    directory.mkdir(parents=True)
    directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
    message = a_message()

    try:
        with pytest.raises(peer_mailbox.MailboxUnavailableError):
            peer_mailbox.deliver(tmp_path, message)
    finally:
        directory.chmod(stat.S_IRWXU)

    assert os.listdir(directory) == []


def test_a_mailbox_nobody_can_write_to_does_not_allow_removal(tmp_path: Path) -> None:
    peer_mailbox.deliver(tmp_path, a_message())
    directory = mailbox_of(tmp_path)
    directory.chmod(stat.S_IRUSR | stat.S_IXUSR)

    try:
        with pytest.raises(peer_mailbox.MailboxUnavailableError):
            peer_mailbox.require_removable(directory)
    finally:
        directory.chmod(stat.S_IRWXU)
