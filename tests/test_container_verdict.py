"""What a container with no open child is up for: an uncut row, an option line or operator
`wait`, and a running attempt each decide, in that order."""

from typing import Any

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import (
    OPERATOR_WAIT,
    TRIGGER_WAIT,
    complete_contract,
    ruled_expectation,
    slice_entries,
)
from option_cards import open_option_entry, returned_option_entry

from aco import container_verdict, workboard
from aco.body import BodyReadState, ItemKind, Storage, parse_body

CHILDREN = (workboard.ChildItem(80, workboard.ChildState.CLOSED, "Child"),)
PARENT = workboard.IssueReference("owner/repo", 5)


def describe(verdict: container_verdict.ChildlessContainerVerdict) -> tuple[object, ...]:
    """The verdict as a tuple of its kind and data, one literal to compare against."""
    match verdict:
        case container_verdict.CutVerdict(title=title):
            return ("cut", title)
        case container_verdict.UnprintableRowVerdict(row=row, key=key):
            return ("unprintable", row, key)
        case container_verdict.HeldVerdict(hold=hold):
            return ("held", hold.skipped_reason, hold.close_refusal)
        case container_verdict.CloseVerdict():
            return ("close",)


def option_line_held() -> tuple[object, ...]:
    return (
        "held",
        "held by an option line sent back to its head",
        "although it still holds an open option line or an operator wait; "
        "rule the line or answer the step first",
    )


def running_attempt_held() -> tuple[object, ...]:
    phrase = (
        "an attempt without its outcome: record it with aco outcome once it ended; "
        "while it runs, its work goes on a child or another item"
    )
    return ("held", phrase, f"although it is {phrase}")


@pytest.mark.parametrize(
    ("block_entries", "expected", "closable"),
    [
        pytest.param(
            {"expectation": [open_option_entry()]},
            option_line_held(),
            None,
            id="an-open-option-line-holds",
        ),
        pytest.param(
            {"expectation": [returned_option_entry()]},
            option_line_held(),
            None,
            id="a-returned-option-line-holds",
        ),
        pytest.param(
            {"expectation": [ruled_expectation("Alt")]},
            ("close",),
            5,
            id="a-ruled-line-closes",
        ),
        pytest.param(
            {"expectation": [ruled_expectation("Alt"), open_option_entry()]},
            option_line_held(),
            None,
            id="a-ruled-line-beside-an-open-one-holds",
        ),
        pytest.param(
            {"wait": OPERATOR_WAIT}, option_line_held(), None, id="an-operator-wait-holds"
        ),
        pytest.param({"wait": TRIGGER_WAIT}, ("close",), 5, id="a-trigger-wait-closes"),
        pytest.param(
            {"slice": slice_entries("Scheibe 1")},
            ("cut", "Scheibe 1"),
            None,
            id="an-uncut-row-is-cut",
        ),
        pytest.param(
            {"slice": slice_entries("Scheibe\nzwei")},
            ("unprintable", 1, "title"),
            None,
            id="an-unprintable-uncut-row-is-named",
        ),
        pytest.param(
            {
                "slice": slice_entries("Scheibe 1"),
                "attempt": OPEN_TABLE,
                "expectation": [open_option_entry()],
            },
            ("cut", "Scheibe 1"),
            None,
            id="an-uncut-row-beside-a-running-attempt-and-an-open-line-is-cut",
        ),
        pytest.param(
            {"expectation": [returned_option_entry()], "attempt": OPEN_TABLE},
            option_line_held(),
            None,
            id="a-returned-line-beside-a-running-attempt-keeps-its-sentences",
        ),
        pytest.param(
            {"attempt": OPEN_TABLE},
            running_attempt_held(),
            None,
            id="a-running-attempt-holds",
        ),
        pytest.param({"attempt": ENDED_TABLE}, ("close",), 5, id="an-ended-attempt-closes"),
        pytest.param({}, ("close",), 5, id="no-row-and-no-hold-closes"),
    ],
)
def test_a_childless_container_is_decided_by_its_first_hold(
    block_entries: dict[str, Any],
    expected: tuple[object, ...],
    closable: int | None,
) -> None:
    """Spec: NEXT-07, NEXT-73, NEXT-74, NEXT-76, LAND-92, LAND-93, LAND-96, LAND-97"""
    raw = complete_contract("keiner", **block_entries)
    parsed = parse_body(raw, storage=Storage.GITHUB)
    parent = workboard.ParentIssue(PARENT, raw, ItemKind.CONTAINER)

    assert parsed.read_state is BodyReadState.VALID
    assert (
        describe(container_verdict.childless_container_verdict(parsed)),
        workboard.closable_container_number(parent, CHILDREN, Storage.GITHUB),
    ) == (expected, closable)


@pytest.mark.parametrize(
    ("open_count", "expected"),
    [
        pytest.param(None, None, id="a-non-container-has-no-verdict"),
        pytest.param(2, None, id="a-container-with-open-children-has-no-verdict"),
        pytest.param(0, ("close",), id="a-childless-container-has-its-verdict"),
    ],
)
def test_a_verdict_is_read_only_of_a_container_without_open_children(
    open_count: int | None, expected: tuple[object, ...] | None
) -> None:
    """Spec: NEXT-07, NEXT-18"""
    parsed = parse_body(complete_contract("keiner"), storage=Storage.GITHUB)

    verdict = container_verdict.verdict_if_childless(parsed, open_count)

    assert (None if verdict is None else describe(verdict)) == expected


@pytest.mark.parametrize(
    ("next_step", "block_entries", "expected"),
    [
        pytest.param("keiner", {}, ("close",), id="no-row-closes-with-next-naming-no-work"),
        pytest.param("", {}, ("close",), id="no-row-closes-with-an-empty-next-line"),
        pytest.param("Cut slice 2.", {}, ("close",), id="no-row-closes-with-next-naming-work"),
        pytest.param(
            "Cut slice 2.",
            {"slice": slice_entries("Scheibe 1")},
            ("cut", "Scheibe 1"),
            id="an-uncut-row-is-cut-with-next-naming-work",
        ),
    ],
)
def test_only_the_uncut_rows_and_holds_decide_not_the_next_line(
    next_step: str, block_entries: dict[str, Any], expected: tuple[object, ...]
) -> None:
    """Spec: NEXT-07, LAND-21, LAND-22"""
    parsed = parse_body(complete_contract(next_step, **block_entries), storage=Storage.GITHUB)

    assert describe(container_verdict.childless_container_verdict(parsed)) == expected
