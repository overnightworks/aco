"""What was tried on a board (`docs/specs/mcp.spec.md`): the rows made of a repository's listed
items, as `read_attempts` answers them."""

from typing import cast

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, hand_written
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, board_issue

from aco import attempts, body, forge, forge_records, inbox, item_attempt

pytestmark = pytest.mark.integration


_REPOSITORY = forge.RepositoryId("github.com", ("example",), "work")
_LABELLED = (item_attempt.ATTEMPT_LABEL,)
_RUNNING_BODY = hand_written(OPEN_TABLE)
_ENDED_BODY = hand_written(ENDED_TABLE)
_UNREADABLE_BODY = hand_written({"tried": "A top role."})
_PLAIN_BODY = block_body(MINIMAL_BLOCK_TOML)


def _rows(
    open_issues: tuple[forge_records.Issue, ...] = (),
    closed_issues: tuple[forge_records.Issue, ...] = (),
    storage: body.Storage = body.Storage.GITHUB,
) -> list[dict[str, object]]:
    listed = inbox.listed_members(open_issues, closed_issues)
    return attempts.attempt_rows(listed, repository=_REPOSITORY, storage=storage)


def test_an_open_attempt_that_runs_has_its_table_and_null_ending_keys() -> None:
    """Spec: MCP-151"""
    rows = _rows(open_issues=(board_issue(12, "Top role", _RUNNING_BODY, labels=_LABELLED),))

    assert rows == [
        {
            "number": 12,
            "title": "Top role",
            "url": "https://github.com/example/work/issues/12",
            "state": "open",
            "defects": [],
            "tried": "A top role.",
            "before": "none",
            "outcome": None,
            "ended_on": None,
            "why": None,
            "evidence": None,
            "reopens_when": None,
        }
    ]


def test_a_closed_ended_attempt_has_its_ending_with_the_day_as_text() -> None:
    """Spec: MCP-151"""
    rows = _rows(
        closed_issues=(board_issue(11, "Top role", _ENDED_BODY, labels=_LABELLED, is_open=False),)
    )

    assert rows[0]["state"] == "closed"
    assert {key: rows[0][key] for key in ("outcome", "ended_on", "why", "evidence")} == {
        "outcome": "dropped",
        "ended_on": "2026-11-01",
        "why": "It drifted.\nSee the record.",
        "evidence": ["commit 89c3f5041", "overnightworks/aco#1080"],
    }
    assert rows[0]["reopens_when"] == "The record is trusted again."


def test_a_closed_item_whose_attempt_runs_has_no_outcome() -> None:
    """Spec: MCP-152"""
    rows = _rows(
        closed_issues=(board_issue(10, "By hand", _RUNNING_BODY, labels=_LABELLED, is_open=False),)
    )

    assert (rows[0]["state"], rows[0]["outcome"]) == ("closed", None)


def test_a_labelled_item_whose_block_does_not_read_lists_its_defects_with_empty_keys() -> None:
    """Spec: MCP-152"""
    unreadable = board_issue(9, "Broken", _UNREADABLE_BODY, labels=_LABELLED)

    [row] = _rows(open_issues=(unreadable,))

    assert row["defects"] == [
        "body malformed: attempt.before: attempt.before must be a non-empty one-line string"
    ]
    assert (row["tried"], row["before"], row["outcome"]) == (None, None, None)


@pytest.mark.parametrize(
    "issue",
    [
        pytest.param(board_issue(5, "No table", _PLAIN_BODY, labels=_LABELLED), id="no-table"),
        pytest.param(
            board_issue(5, "Stranger", _ENDED_BODY, labels=_LABELLED, author_is_member=False),
            id="non-member",
        ),
        pytest.param(board_issue(5, "Unlabelled broken", _UNREADABLE_BODY), id="broken-unlabelled"),
    ],
)
def test_an_item_that_is_no_members_attempt_is_not_listed(issue: forge_records.Issue) -> None:
    """Spec: MCP-150, MCP-152"""
    assert _rows(open_issues=(issue,)) == []


def test_an_open_item_with_the_table_and_no_label_is_listed() -> None:
    """Spec: MCP-150"""
    rows = _rows(open_issues=(board_issue(4, "Unlabelled", _RUNNING_BODY),))

    assert [row["number"] for row in rows] == [4]


def test_every_open_attempt_and_the_thirty_newest_closed_ones_are_listed_newest_first() -> None:
    """Spec: MCP-153"""
    closed = tuple(
        board_issue(number, f"Closed {number}", _ENDED_BODY, labels=_LABELLED, is_open=False)
        for number in range(1, 33)
    )
    running = board_issue(100, "Open", _RUNNING_BODY, labels=_LABELLED)

    answer = attempts.attempts_json(_rows(open_issues=(running,), closed_issues=closed))

    listed = cast("list[dict[str, object]]", answer["attempts"])
    assert [row["number"] for row in listed] == [100, *range(32, 2, -1)]
    assert answer["more"] == 2
