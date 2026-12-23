"""`recording` and `rollback` in the rows `aco rulings --json` and the inbox read print
(RUL-27): present only on a line that stores them, between `reason` and `options`."""

from pathlib import Path
from typing import Any, cast

import pytest
from board_fixtures import board_issue
from option_card_world import rulings_line_json
from option_cards import RECORDING_DIGEST, ROLLBACK_TEXT, card, card_body, recorded_card

from aco import body, inbox

pytestmark = pytest.mark.imports_adapter


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("line_text", "last_keys"),
    [
        pytest.param(
            recorded_card(),
            ["reason", "recording", "rollback", "options"],
            id="both-keys-between-reason-and-options",
        ),
        pytest.param(card(), ["recommended", "reason", "options"], id="neither-key-without-them"),
    ],
)
def test_a_line_prints_the_two_keys_only_when_it_stores_them(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    line_text: str,
    last_keys: list[str],
) -> None:
    """Spec: RUL-27 -- the stored values after `reason`; a line storing neither prints the keys
    it always printed."""
    line = rulings_line_json(monkeypatch, capsys, line_text)
    assert list(line)[-len(last_keys) :] == last_keys
    assert (line.get("recording"), line.get("rollback")) == (
        (RECORDING_DIGEST, ROLLBACK_TEXT) if "recording" in last_keys else (None, None)
    )


def test_the_inbox_read_prints_the_pair_as_rulings_json_does(tmp_path: Path) -> None:
    """Spec: RUL-27 -- `read_inbox` shows a line as `aco rulings --json` prints it."""
    issue = board_issue(7, "Karte", card_body(recorded_card()))
    rows = inbox.waiting_rows(inbox.rows((issue,), storage=body.Storage.GITHUB))
    waiting = inbox.Waiting("owner/name", rows, (), (), ())

    answer = inbox.inbox_json(inbox.Inbox(tmp_path, (waiting,), ()))

    listed = cast("list[dict[str, Any]]", answer["repositories"])
    line = listed[0]["items"][0]["lines"][0]
    assert (line["recording"], line["rollback"]) == (RECORDING_DIGEST, ROLLBACK_TEXT)
