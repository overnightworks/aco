"""`recording` and `rollback` in the rows `aco rulings --json` and the inbox read print
(RUL-27): present only on a line that stores them, between `reason` and `options`."""

import json
from pathlib import Path
from typing import Any, cast

import pytest
from board_fixtures import board_issue
from cli_fixtures import run_cli
from github_fixtures import FakeForge, serve_forge
from option_cards import RECORDING_DIGEST, ROLLBACK_TEXT, card, card_body, recorded_card

from aco import body, inbox


def listed_lines(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], line: str
) -> dict[str, object]:
    serve_forge(monkeypatch, FakeForge(board_issues=(board_issue(7, "Karte", card_body(line)),)))
    return json.loads(run_cli(["rulings", "--json"], capsys).stdout)["rulings"][0]["lines"][0]


@pytest.mark.usefixtures("github_world")
class TestRulingsJson:
    def test_a_line_with_the_pair_prints_both_keys_between_reason_and_options(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: RUL-27 -- the stored values, after `reason` and before `options`."""
        line = listed_lines(monkeypatch, capsys, recorded_card())
        assert (line["recording"], line["rollback"]) == (RECORDING_DIGEST, ROLLBACK_TEXT)
        assert list(line)[-4:] == ["reason", "recording", "rollback", "options"]

    def test_a_line_without_the_pair_prints_neither_key(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: RUL-27 -- a line that stores neither key prints the keys it always printed."""
        line = listed_lines(monkeypatch, capsys, card())
        assert {"recording", "rollback"}.isdisjoint(line)
        assert list(line)[-3:] == ["recommended", "reason", "options"]


def test_the_inbox_read_prints_the_pair_as_rulings_json_does(tmp_path: Path) -> None:
    """Spec: RUL-27 -- `read_inbox` shows a line as `aco rulings --json` prints it."""
    rows = inbox.waiting_rows(
        inbox.rows(
            (board_issue(7, "Karte", card_body(recorded_card())),), storage=body.Storage.GITHUB
        )
    )
    waiting = inbox.Waiting("owner/name", rows, (), ())

    answer = inbox.inbox_json(inbox.Inbox(tmp_path, (waiting,), ()))

    listed = cast("list[dict[str, Any]]", answer["repositories"])
    line = listed[0]["items"][0]["lines"][0]
    assert (line["recording"], line["rollback"]) == (RECORDING_DIGEST, ROLLBACK_TEXT)
