"""A kept attempt over a real `storage = "state-ref"` checkout and a bare `file://` remote
(`specs/outcome.spec.md`, E-OUTCOME-05): a line the board's aco source ruled counts as shown,
a line a head ruled through `aco rule --via chat` does not."""

import json
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from aco_board_fixtures import BoardClient, Lister, LoggedLines, serving
from attempt_tables import OPEN_TABLE, end_attempt, stored_attempt
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import CliRun, run_cli, set_git_identity
from option_cards import open_option_entry
from store_fixtures import item_record, seed_state_ref_checkout, stored_item_file

from aco import body, expectation_grammar, items, session
from aco.board.aco_source import AcoSource

_REAL_RUN_CONTEXT = session.run_context
"""Taken before the board conftest's seam replaces it with the test forge."""
ITEM_ID = "aco-000001"
SECOND_QUESTION = "Bleibt der Song offen?"
LINE_ONE_REFUSAL = "attempt.shown.line 1 names no line of this item ruled on the board"


def _item_file() -> bytes:
    """An open state-ref item holding a running attempt and two open option lines."""
    data = {
        **tomllib.loads(MINIMAL_BLOCK_TOML),
        "attempt": OPEN_TABLE,
        "expectation": [open_option_entry(), open_option_entry(SECOND_QUESTION)],
        "record": item_record(title="Karte", state="open", kind="task"),
    }
    return block_body(body.render_block(data).removesuffix("\n")).encode()


@pytest.fixture(autouse=True)
def commit_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    set_git_identity(monkeypatch)


@pytest.fixture
def state_ref_board(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    logged: LoggedLines,
) -> Iterator[BoardClient]:
    """The real board server over a state-ref checkout holding `ITEM_ID`, read by aco's real
    context builder."""
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, {f"{ITEM_ID}.md": _item_file()}
    )
    monkeypatch.setattr(session, "run_context", _REAL_RUN_CONTEXT)
    with serving(AcoSource(directory=worktree)) as client:
        yield client


def _kept(capsys: pytest.CaptureFixture[str], line: int, *flags: str) -> CliRun:
    return end_attempt(ITEM_ID, capsys, "--shown-line", str(line), *flags, outcome="kept")


def test_a_kept_attempt_names_the_line_the_board_ruled_and_not_the_one_a_head_ruled_in_chat(
    state_ref_board: BoardClient,
    listed_items: Lister,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: OUTCOME-18, OUTCOME-19, BODY-174, BODY-175, BODY-176, E-OUTCOME-05"""
    first_hash = expectation_grammar.card_hash(open_option_entry())
    chat = ["rule", ITEM_ID, "--line", "1", "--option", "A", "--via", "chat"]
    assert run_cli([*chat, f"--card-hash={first_hash}"], capsys).status == 0
    [item] = [
        listed
        for listed in listed_items(state_ref_board)
        if listed["number"] == items.item_number(ITEM_ID)
    ]
    open_lines = [line for line in item["lines"] if line.get("ruling") is None]
    answered = state_ref_board.decide_card_through_api(item["number"], open_lines, ["A"])
    assert answered.status_and_message() == {"status": "ruled", "message": None}
    before = stored_item_file(bare_remote, worktree, ITEM_ID)

    refused = _kept(capsys, 1, "--json")

    assert refused.status == 2
    assert json.loads(refused.stdout) == {
        "ok": False,
        "reason": "invalid_usage",
        "message": LINE_ONE_REFUSAL,
    }
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == before
    ended = _kept(capsys, 2)
    assert (ended.status, ended.stdout.startswith(f"ENDED {ITEM_ID} kept "), ended.stderr) == (
        0,
        True,
        "",
    )
    stored = json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)["body"]
    assert stored_attempt(stored)["shown"] == {"line": 2}
