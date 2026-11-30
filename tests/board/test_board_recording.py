"""The board serves a card's stored recording by digest and takes no answer on a card whose
recording the store does not hold whole (ABRD-200, ABRD-201, ABRD-202; examples E-ABRD-28, E-ABRD-29)."""

from collections.abc import Callable
from pathlib import Path

import pytest
from aco_board_fixtures import (
    BoardClient,
    RecordedPort,
    assert_guarded,
    first_listed_line,
)
from board_forge import BoardForge, item_body
from option_cards import (
    RECORDING_BYTES,
    RECORDING_DIGEST,
    ROLLBACK_TEXT,
    open_option_entry,
    stored_recording,
)

from aco.board.aco_source import RECORDING_LACKING

_ITEM = 7
_ROUTE = "/api/recording/"


def _damaged(stored: Path) -> None:
    stored.write_bytes(RECORDING_BYTES + b"changed")


def _removed(stored: Path) -> None:
    stored.unlink()


_UNHELD = pytest.mark.parametrize(
    "unheld",
    [pytest.param(_damaged, id="changed"), pytest.param(_removed, id="missing")],
)


def _recorded_card() -> dict[str, object]:
    return {**open_option_entry(), "recording": RECORDING_DIGEST, "rollback": ROLLBACK_TEXT}


def test_a_stored_recording_is_served_whole_under_its_digest(
    tmp_path: Path, board: BoardClient
) -> None:
    """ABRD-200. Example: E-ABRD-28."""
    stored_recording(tmp_path)

    answered = board.call_api("GET", _ROUTE + RECORDING_DIGEST, presented=board.token)

    assert (answered.status, answered.body.encode()) == (200, RECORDING_BYTES)
    assert answered.headers["Content-Type"] == "application/octet-stream"
    assert_guarded(answered)


@pytest.mark.parametrize("presented", [None, "not-the-board-token"], ids=["no-token", "wrong"])
def test_a_recording_request_without_the_board_token_is_refused_and_reads_no_store(
    tmp_path: Path, board: BoardClient, port: RecordedPort, presented: str | None
) -> None:
    """ABRD-10, ABRD-201."""
    stored_recording(tmp_path)

    answered = board.call_api("GET", _ROUTE + RECORDING_DIGEST, presented=presented)

    assert (answered.status, port.calls()) == (403, ())


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("../x", id="traversal"),
        pytest.param("sha256:" + "a" * 63, id="short-hex"),
        pytest.param("sha1:" + "a" * 40, id="wrong-prefix"),
        pytest.param(RECORDING_DIGEST.upper(), id="uppercase"),
        pytest.param("", id="empty"),
    ],
)
def test_a_path_that_is_no_digest_is_not_found(
    tmp_path: Path, board: BoardClient, path: str
) -> None:
    """ABRD-201."""
    stored_recording(tmp_path)

    answered = board.call_api("GET", _ROUTE + path, presented=board.token)

    assert (answered.status, answered.json()) == (404, {"error": "not found"})


@_UNHELD
def test_a_stored_file_that_is_missing_or_changed_is_not_served(
    tmp_path: Path, board: BoardClient, unheld: Callable[[Path], None]
) -> None:
    """ABRD-201."""
    unheld(stored_recording(tmp_path))

    answered = board.call_api("GET", _ROUTE + RECORDING_DIGEST, presented=board.token)

    assert (answered.status, answered.json()) == (404, {"error": "not found"})


@pytest.mark.parametrize("answer", [{}, {"other": "Nur am Desktop."}], ids=["pick", "other"])
def test_an_answer_on_a_card_whose_recording_is_stored_is_written(
    tmp_path: Path, repository: BoardForge, board: BoardClient, answer: dict[str, object]
) -> None:
    """ABRD-202."""
    stored_recording(tmp_path)
    repository.put_item(_ITEM, item_body(_recorded_card()))

    answered = board.decide_card_through_api(
        _ITEM, [first_listed_line(board)], None if answer else ["A"], answer
    )

    assert answered.status_and_message() == {"status": "ruled", "message": None}


@_UNHELD
@pytest.mark.parametrize("answer", [{}, {"other": "Nur am Desktop."}], ids=["pick", "other"])
def test_an_answer_on_a_card_whose_recording_is_missing_or_changed_is_refused_and_writes_nothing(
    tmp_path: Path,
    repository: BoardForge,
    board: BoardClient,
    unheld: Callable[[Path], None],
    answer: dict[str, object],
) -> None:
    """ABRD-202. Example: E-ABRD-29."""
    unheld(stored_recording(tmp_path))
    repository.put_item(_ITEM, item_body(_recorded_card()))
    shown = first_listed_line(board)
    body_before = repository.stored_body(_ITEM)

    answered = board.decide_card_through_api(_ITEM, [shown], None if answer else ["A"], answer)

    assert answered.json() == {"status": "failed", "message": RECORDING_LACKING}
    assert repository.stored_body(_ITEM) == body_before


def test_a_card_sent_back_to_its_head_needs_no_recording(
    tmp_path: Path, repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-202: Unclear is no answer."""
    _removed(stored_recording(tmp_path))
    repository.put_item(_ITEM, item_body(_recorded_card()))

    answered = board.decide_card_through_api(
        _ITEM, [first_listed_line(board)], None, {"unclear": True}
    )

    assert answered.status_and_message() == {"status": "returned", "message": None}


def test_an_answer_on_a_line_without_a_recording_is_written_as_before(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-202."""
    repository.put_item(_ITEM, item_body(open_option_entry()))

    answered = board.decide_card_through_api(_ITEM, [first_listed_line(board)], ["A"])

    assert answered.status_and_message() == {"status": "ruled", "message": None}
