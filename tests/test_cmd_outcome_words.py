"""`aco outcome ITEM OUTCOME` over an attempt that already carries his quoted words
(`specs/body-block.spec.md` BODY-180): the ending keeps every entry, in order, unstripped."""

import pytest
from attempt_tables import OPEN_TABLE, end_attempt, hand_written, served_issue, stored_attempt
from cli_fixtures import freeze_cli_now
from github_fixtures import serve_forge
from said_twice_tables import FENCE_TEXT, words_of


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze_cli_now(monkeypatch)


@pytest.mark.usefixtures("github_world")
def test_an_ending_keeps_the_words_in_order_and_unstripped(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-180 -- `aco outcome` writes the ending keys and leaves each entry as it was."""
    words = [words_of(FENCE_TEXT), words_of(" padded\nlines "), words_of("One line.")]
    client = serve_forge(monkeypatch, served_issue(hand_written({**OPEN_TABLE, "words": words})))

    result = end_attempt("7", capsys)

    assert result.status == 0
    assert stored_attempt(client.item_bodies[7])["words"] == words
