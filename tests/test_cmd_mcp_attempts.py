"""`aco mcp`'s `read_attempts` tool (`docs/specs/mcp.spec.md`), run through the real CLI over real
checkouts with bare remotes under one configured root; the forge is the only fake."""

import json
from dataclasses import dataclass
from typing import Any

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, hand_written
from attempt_world import state_ref_attempt_file
from board_fixtures import board_issue
from discovery_fixtures import FORGE_DOWN, DownForge, Fleet
from github_fixtures import FakeForge
from mcp_lines import call_line, serve_mcp
from store_fixtures import push_item_tree

from aco import forge_records, github, item_attempt

pytestmark = [
    pytest.mark.usefixtures("config_file", "isolated_global_git_config"),
    pytest.mark.integration,
]

_READ_ATTEMPTS = call_line(1, "read_attempts")
_LABELLED = (item_attempt.ATTEMPT_LABEL,)
_STATE_REF_CONFIG = 'storage = "state-ref"\ncanonical_remote = "origin"\n'
_ENDING = {
    "outcome": "dropped",
    "ended_on": "2026-11-01",
    "why": "It drifted.\nSee the record.",
    "evidence": ["commit 89c3f5041", "overnightworks/aco#1080"],
    "reopens_when": "The record is trusted again.",
}


@dataclass
class _CountingForge(FakeForge):
    open_listings: int = 0

    def list_open_board_issues(self) -> tuple[forge_records.Issue, ...]:
        self.open_listings += 1
        return super().list_open_board_issues()


def _attempt_row(number: int, title: str, **changes: object) -> dict[str, object]:
    """A row of the answer: the keys of a running attempt on a GitHub board, `changes` over them."""
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/example/a/issues/{number}",
        "state": "open",
        "defects": [],
        "tried": "A top role.",
        "before": "none",
        "outcome": None,
        "ended_on": None,
        "why": None,
        "evidence": None,
        "reopens_when": None,
        **changes,
    }


def _github_board() -> _CountingForge:
    running = board_issue(12, "Running", hand_written(OPEN_TABLE), labels=_LABELLED)
    ended = board_issue(11, "Ended", hand_written(ENDED_TABLE), labels=_LABELLED, is_open=False)
    by_hand = board_issue(10, "By hand", hand_written(OPEN_TABLE), labels=_LABELLED, is_open=False)
    broken = board_issue(
        9, "Broken", hand_written({"tried": "A top role."}), labels=_LABELLED, is_open=False
    )
    return _CountingForge(
        repository=github.repository_id("example/a"),
        board_issues=(running,),
        labelled_issues={"attempt": (running, ended, by_hand, broken)},
    )


def _add_state_ref_board(fleet: Fleet) -> None:
    checkout = fleet.add("b", FakeForge(), _STATE_REF_CONFIG)
    ended = state_ref_attempt_file(ENDED_TABLE, closed=True)
    running = state_ref_attempt_file(OPEN_TABLE)
    push_item_tree(
        fleet.bare_parent / "b.git", checkout, {"aco-000001.md": ended, "aco-000002.md": running}
    )


def _read_attempts(monkeypatch: pytest.MonkeyPatch, line: str = _READ_ATTEMPTS) -> dict[str, Any]:
    [result] = serve_mcp(monkeypatch, line, run_context=None)
    return result


def test_every_board_is_answered_with_its_attempts_and_the_one_refused_with_the_sentence(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-149, MCP-150, MCP-151, MCP-152. Example: E-MCP-31."""
    fleet.add("a", _github_board())
    _add_state_ref_board(fleet)
    fleet.add("c", DownForge())

    result = _read_attempts(monkeypatch)

    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    assert result["structuredContent"] == {
        "root": str(fleet.root),
        "repositories": [
            {
                "repository": "example/a",
                "attempts": [
                    _attempt_row(12, "Running"),
                    _attempt_row(11, "Ended", state="closed", **_ENDING),
                    _attempt_row(10, "By hand", state="closed"),
                    _attempt_row(
                        9,
                        "Broken",
                        state="closed",
                        tried=None,
                        before=None,
                        defects=[
                            "body malformed: attempt.before: "
                            "attempt.before must be a non-empty one-line string"
                        ],
                    ),
                ],
                "more": 0,
            },
            {
                "repository": "example/b",
                "attempts": [
                    _attempt_row(2, "Karte", url=None),
                    _attempt_row(1, "Karte", url=None, state="closed", **_ENDING),
                ],
                "more": 0,
            },
            {"repository": "example/c", "unavailable": FORGE_DOWN},
        ],
        "unreadable": [],
    }


def test_a_github_board_costs_its_open_listing_and_one_labelled_page_and_no_single_item(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-154"""
    board = _github_board()
    fleet.add("a", board)

    _read_attempts(monkeypatch)

    assert (board.open_listings, board.labelled_listings, board.issue_reference_lookups) == (
        1,
        ["attempt"],
        [],
    )


def test_reading_writes_nothing_and_a_repeat_answers_the_same(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-155"""
    board = _github_board()
    fleet.add("a", board)
    _add_state_ref_board(fleet)
    refs_before = fleet.refs()

    first = _read_attempts(monkeypatch)
    second = _read_attempts(monkeypatch)

    assert fleet.refs() == refs_before
    assert fleet.aco_files() == []
    assert (board.body_writes, board.added_labels, board.created_issues) == ([], [], [])
    assert second == first


def test_a_call_with_an_argument_is_a_tool_error_and_nothing_is_read(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-156"""
    board = _github_board()
    fleet.add("a", board)

    result = _read_attempts(monkeypatch, call_line(1, "read_attempts", {"limit": 1}))

    assert result == {
        "content": [{"type": "text", "text": "read_attempts takes no arguments"}],
        "isError": True,
    }
    assert (board.open_listings, board.labelled_listings) == (0, [])
