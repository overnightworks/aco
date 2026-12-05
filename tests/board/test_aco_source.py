"""The board's aco source over the real aco and the file-backed forge
(docs/specs/serve.spec.md): what one read lists (ABRD-06, ABRD-07, ABRD-60), and
what one decision reads and writes (ABRD-02, ABRD-41, ABRD-78)."""

import http.client
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from aco_board_fixtures import BoardClient, Lister, LoggedLines, first_listed_line, serving_two
from board_forge import BoardForge, ForgeOperation, ForgeRequest, item_body, item_signals
from option_cards import open_option_entry

from aco import forge
from aco.board.aco_source import WRITTEN_OVER_NOTE
from aco.board.board import LINE_CHANGED

pytestmark = pytest.mark.integration


_ITEM = 12
_OTHER_ITEM = 42
_WITHDRAWN = {"text": "Taken back.", "withdrawn_on": date(2026, 10, 2)}
_MALFORMED = item_body({**_WITHDRAWN, "unknown": True})
"""A withdrawn line with a key BODY-105 refuses: the whole item is malformed."""
_READ = ForgeRequest(ForgeOperation.READ_ITEM, _ITEM)
_WRITE = ForgeRequest(ForgeOperation.WRITE_BODY, _ITEM)


def test_a_withdrawn_line_is_not_listed_and_its_neighbours_keep_their_indexes(
    repository: BoardForge, board: BoardClient, listed_items: Lister
) -> None:
    """ABRD-60: a real tombstone (BODY-104) between two open option lines."""
    entries = (open_option_entry("First."), _WITHDRAWN, open_option_entry("Third."))
    repository.put_item(_ITEM, item_body(*entries))

    [item] = listed_items(board)

    assert [(line["index"], line["text"]) for line in item["lines"]] == [
        (1, "First."),
        (3, "Third."),
    ]


def test_an_item_of_only_withdrawn_lines_is_not_listed(
    repository: BoardForge, board: BoardClient, listed_items: Lister
) -> None:
    """ABRD-60."""
    repository.put_item(_ITEM, item_body(_WITHDRAWN))
    repository.put_item(_OTHER_ITEM, item_body(open_option_entry()))

    assert [item["number"] for item in listed_items(board)] == [_OTHER_ITEM]


def test_a_malformed_item_is_not_listed_and_its_repository_stays_readable(
    repository: BoardForge, board: BoardClient, listed_items: Lister
) -> None:
    """ABRD-07, RUL-20."""
    repository.put_item(_ITEM, _MALFORMED)
    repository.put_item(_OTHER_ITEM, item_body(open_option_entry()))

    assert [item["number"] for item in listed_items(board)] == [_OTHER_ITEM]


def test_one_page_load_lists_each_repository_once(
    two_repositories: tuple[BoardForge, BoardForge],
) -> None:
    """ABRD-06: one listing per configured repository, and no item read."""
    for repository in two_repositories:
        repository.put_item(_ITEM, item_body(open_option_entry()))

    with serving_two(two_repositories) as board:
        board.get_board_json()

    assert [repository.request_log() for repository in two_repositories] == [
        (ForgeRequest(ForgeOperation.LIST_OPEN_ISSUES),)
    ] * 2


def _removed(repository: BoardForge) -> None:
    repository.remove_item(_ITEM)


def _made_malformed(repository: BoardForge) -> None:
    repository.put_item(_ITEM, _MALFORMED)


def _closed(repository: BoardForge) -> None:
    repository.close_item(_ITEM)


def _withdrawn(repository: BoardForge) -> None:
    """ABRD-60: the posted line became a real tombstone (BODY-104)."""
    repository.put_item(_ITEM, item_body(_WITHDRAWN))


@pytest.mark.parametrize(
    "change",
    [_removed, _made_malformed, _closed, _withdrawn],
    ids=["removed", "malformed", "closed", "withdrawn"],
)
def test_a_card_whose_item_changed_since_the_page_read_is_refused_and_nothing_written(
    repository: BoardForge, board: BoardClient, change: Callable[[BoardForge], None]
) -> None:
    """ABRD-02, ABRD-41."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    change(repository)

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.json() == {"status": "failed", "message": LINE_CHANGED}
    assert repository.item_requests() == (_READ,)


def test_a_decision_reads_its_item_once_and_writes_it_once(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-78: no listing, one read of the item, one write of its body."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    page_read = repository.requests

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.status_and_message() == {"status": "ruled", "message": None}
    assert repository.request_log()[page_read:] == (_READ, _WRITE)


def test_a_listing_that_fails_after_the_page_read_does_not_fail_a_decision(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-02: a decision reads its own item, never the listing."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    repository.fail_listing("the listing is down")

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.status_and_message() == {"status": "ruled", "message": None}
    assert repository.body_writes() == [_ITEM]


def test_an_item_read_that_fails_during_a_decision_is_relayed_and_nothing_written(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-41: the read's own sentence, with no prefix. Example: E-ABRD-06."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    repository.fail_item_reads("the item read is down")

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.json() == {"status": "failed", "message": "the item read is down"}
    assert repository.item_requests() == (_READ,)


def test_a_decision_hands_the_forge_the_body_it_read_as_the_text_it_replaces(
    repository: BoardForge, board: BoardClient
) -> None:
    """The write names the body the decision read as the text it replaces."""
    read_body = item_body(open_option_entry())
    repository.put_item(_ITEM, read_body)
    shown = first_listed_line(board)

    board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert repository.body_replacings() == [read_body]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(
            forge.ForgeBodyOverwrittenError(_ITEM, "2026-11-08T10:05:00Z", "ghost", kept=False),
            id="overwritten",
        ),
        pytest.param(forge.ForgeBodyNotVerifiedError(_ITEM, "timeout"), id="not-verified"),
    ],
)
def test_a_write_the_forges_check_answers_fails_the_decision_with_the_check_sentence(
    repository: BoardForge,
    board: BoardClient,
    answer: forge.ForgeBodyOverwrittenError | forge.ForgeBodyNotVerifiedError,
) -> None:
    """ABRD-41: the check's own sentence, with no prefix; the write landed."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    repository.answer_next_write(answer)

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.json() == {"status": "failed", "message": str(answer)}
    assert repository.stored_entries(_ITEM)[0]["ruling"] == "A"


def test_a_write_the_forges_check_kept_over_an_unread_change_answers_ruled_with_a_note(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-129: the ruling stands, so the card is decided; the note says where the
    change it wrote over is."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    repository.answer_next_write(
        forge.ForgeBodyOverwrittenError(_ITEM, "2026-11-08T10:05:00Z", "ghost", kept=True)
    )

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert answered.json()["status"] == "ruled"
    assert answered.json()["note"] == WRITTEN_OVER_NOTE
    assert repository.stored_entries(_ITEM)[0]["ruling"] == "A"


def test_an_unexpected_error_inside_the_write_fails_the_request_and_frees_the_turn(
    repository: BoardForge, board: BoardClient, logged: LoggedLines
) -> None:
    """ABRD-03: the request fails loudly, the board answers the next one, and
    the next decision is stored."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    repository.break_next_write("the write broke")

    with pytest.raises(http.client.RemoteDisconnected):
        board.decide_card_through_api(_ITEM, [shown], ["A"])

    [failure] = logged.with_event("request_handling.failed")
    assert failure["exception"].endswith("RuntimeError: the write broke")
    answered = board.decide_card_through_api(_ITEM, [first_listed_line(board)], ["A"])
    assert answered.status_and_message() == {"status": "ruled", "message": None}
    assert repository.stored_entries(_ITEM)[0]["ruling"] == "A"


def test_a_card_on_a_strangers_item_is_not_listed(
    repository: BoardForge, board: BoardClient, listed_items: Lister
) -> None:
    """ABRD-06: only an item a member of the repository wrote is listed."""
    repository.put_item(_ITEM, item_body(open_option_entry()), author_is_member=False)
    repository.put_item(_OTHER_ITEM, item_body(open_option_entry()))

    assert [item["number"] for item in listed_items(board)] == [_OTHER_ITEM]


def test_a_decision_whose_lock_directory_is_unwritable_fails_and_writes_nothing(
    repository: BoardForge, board: BoardClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ABRD-113: no lock, so the card fails naming it and no body is written."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)
    page_read = repository.requests
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))

    answered = board.decide_card_through_api(_ITEM, [shown], ["A"])

    outcome = answered.status_and_message()
    message = str(outcome["message"])
    assert (outcome["status"], message.startswith("cannot lock the item at ")) == ("failed", True)
    assert repository.request_log()[page_read:] == ()


def test_a_decision_touches_the_items_signal(
    repository: BoardForge, board: BoardClient, tmp_path: Path
) -> None:
    """ABRD-122, WAIT-12: a decision the board writes signals a waiting command."""
    repository.put_item(_ITEM, item_body(open_option_entry()))
    shown = first_listed_line(board)

    board.decide_card_through_api(_ITEM, [shown], ["A"])

    assert len(item_signals(tmp_path)) == 1
