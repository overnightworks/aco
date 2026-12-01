"""The block's one typed `attempt` table (`specs/body-block.spec.md`): which tables the
codec reads and how each wrong or partial one is refused."""

from datetime import date, datetime

import pytest
from attempt_tables import (
    ENDED_TABLE,
    ENDING_KEYS,
    OPEN_TABLE,
    hand_written,
    missing_outcome_sentence,
)
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from mcp_echoes import without

from aco import body, item_attempt

ONE_LINE = "must be a non-empty one-line string"


def _lacks(missing: str) -> tuple[str, str]:
    return (
        "attempt",
        f"attempt lacks {missing}: the ending keys outcome, ended_on, why, evidence, "
        "and reopens_when come all together or none",
    )


def _defects(raw_body: str) -> list[tuple[str, str]]:
    parsed = body.parse_body(raw_body)
    assert parsed.read_state is not body.BodyReadState.VALID
    return [(defect.field, defect.message) for defect in parsed.contract.defects]


@pytest.mark.parametrize(
    "table",
    [
        pytest.param(OPEN_TABLE, id="open"),
        pytest.param(ENDED_TABLE, id="ended-dropped"),
        pytest.param({**ENDED_TABLE, "outcome": "taken_back"}, id="ended-taken-back"),
        pytest.param({**ENDED_TABLE, "outcome": "replaced"}, id="ended-replaced"),
        pytest.param({**ENDED_TABLE, "ended_on": date(2999, 1, 1)}, id="ended-in-the-future"),
        pytest.param({**OPEN_TABLE, "before": "Another attempt."}, id="open-after-another"),
    ],
)
def test_a_well_formed_attempt_table_is_valid(table: dict[str, object]) -> None:
    """Spec: BODY-131, BODY-132, BODY-133, BODY-134, BODY-135, BODY-136"""
    parsed = body.parse_body(hand_written(table))

    assert parsed.read_state is body.BodyReadState.VALID


def test_a_block_without_an_attempt_table_is_valid() -> None:
    """Spec: BODY-129"""
    parsed = body.parse_body(block_body(MINIMAL_BLOCK_TOML))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        pytest.param(
            without(OPEN_TABLE, "tried"),
            [("attempt.tried", f"attempt.tried {ONE_LINE}")],
            id="no-tried",
        ),
        pytest.param(
            {**OPEN_TABLE, "tried": " "},
            [("attempt.tried", f"attempt.tried {ONE_LINE}")],
            id="blank-tried",
        ),
        pytest.param(
            {**OPEN_TABLE, "tried": "a\nb"},
            [("attempt.tried", f"attempt.tried {ONE_LINE}")],
            id="tried-over-two-lines",
        ),
        pytest.param(
            without(OPEN_TABLE, "before"),
            [("attempt.before", f"attempt.before {ONE_LINE}")],
            id="no-before",
        ),
        pytest.param(
            {**OPEN_TABLE, "before": ""},
            [("attempt.before", f"attempt.before {ONE_LINE}")],
            id="blank-before",
        ),
        pytest.param(
            {**OPEN_TABLE, "before": "a\tb"},
            [("attempt.before", f"attempt.before {ONE_LINE}")],
            id="before-with-a-tab",
        ),
    ],
)
def test_an_attempt_without_what_was_tried_or_what_came_before_is_refused(
    table: dict[str, object], expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-131"""
    assert _defects(hand_written(table)) == expected


@pytest.mark.parametrize("missing", ENDING_KEYS)
def test_an_attempt_with_four_of_the_five_ending_keys_is_refused_naming_the_missing_one(
    missing: str,
) -> None:
    """Spec: BODY-132"""
    table = without(ENDED_TABLE, missing)

    assert _defects(hand_written(table)) == [_lacks(missing)]


def test_an_attempt_with_one_of_the_five_ending_keys_is_refused_naming_the_four_missing() -> None:
    """Spec: BODY-132"""
    table = {**OPEN_TABLE, "why": "Because."}

    assert _defects(hand_written(table)) == [_lacks("outcome, ended_on, evidence, reopens_when")]


@pytest.mark.parametrize(
    "outcome",
    [
        pytest.param("kept", id="kept"),
        pytest.param("Dropped", id="misspelt"),
        pytest.param(1, id="number"),
        pytest.param(["dropped"], id="array"),
    ],
)
def test_an_outcome_beside_the_three_is_refused_naming_them(outcome: object) -> None:
    """Spec: BODY-133. Example: E-BODY-23."""
    table = {**ENDED_TABLE, "outcome": outcome}

    assert _defects(hand_written(table)) == [
        ("attempt.outcome", "attempt.outcome must be taken_back, dropped, or replaced")
    ]


@pytest.mark.parametrize(
    "ended_on",
    [
        pytest.param("2026-11-01", id="string"),
        pytest.param(datetime(2026, 11, 1, 10, 0), id="datetime"),
        pytest.param(20261101, id="number"),
    ],
)
def test_an_ended_on_that_is_no_local_date_is_refused(ended_on: object) -> None:
    """Spec: BODY-134"""
    table = {**ENDED_TABLE, "ended_on": ended_on}

    assert _defects(hand_written(table)) == [
        ("attempt.ended_on", "attempt.ended_on must be a TOML local date")
    ]


@pytest.mark.parametrize(
    ("key", "value", "sentence"),
    [
        pytest.param("why", " ", "attempt.why must be a non-empty string", id="blank-why"),
        pytest.param("why", 1, "attempt.why must be a non-empty string", id="why-number"),
        pytest.param(
            "reopens_when", "", f"attempt.reopens_when {ONE_LINE}", id="blank-reopens-when"
        ),
        pytest.param(
            "reopens_when", "a\nb", f"attempt.reopens_when {ONE_LINE}", id="reopens-when-two-lines"
        ),
    ],
)
def test_a_blank_why_or_reopening_is_refused(key: str, value: object, sentence: str) -> None:
    """Spec: BODY-135"""
    table = {**ENDED_TABLE, key: value}

    assert _defects(hand_written(table)) == [(f"attempt.{key}", sentence)]


@pytest.mark.parametrize(
    "evidence",
    [
        pytest.param([], id="empty"),
        pytest.param(1, id="number"),
        pytest.param("a pointer", id="string"),
        pytest.param(["a\nb"], id="entry-with-a-line-break"),
        pytest.param(["a", " "], id="blank-entry"),
        pytest.param(["a", 1], id="entry-number"),
    ],
)
def test_evidence_without_one_pointer_line_is_refused(evidence: object) -> None:
    """Spec: BODY-136"""
    table = {**ENDED_TABLE, "evidence": evidence}

    assert _defects(hand_written(table)) == [
        (
            "attempt.evidence",
            "attempt.evidence must be an array of one or more non-empty one-line strings",
        )
    ]


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        pytest.param(
            {**OPEN_TABLE, "shown": 1}, [("attempt.shown", "unknown key attempt.shown")], id="shown"
        ),
        pytest.param(
            {**ENDED_TABLE, "kept": "yes"},
            [("attempt.kept", "unknown key attempt.kept")],
            id="kept",
        ),
        pytest.param(
            {**OPEN_TABLE, "why": "Because.", "kept": 1, "colour": 2},
            [
                _lacks("outcome, ended_on, evidence, reopens_when"),
                ("attempt.colour", "unknown key attempt.colour"),
                ("attempt.kept", "unknown key attempt.kept"),
            ],
            id="several-in-key-order",
        ),
    ],
)
def test_a_key_beside_the_seven_is_refused_by_name(
    table: dict[str, object], expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-130"""
    assert _defects(hand_written(table)) == expected


@pytest.mark.parametrize(
    "line",
    [pytest.param("attempt = 1", id="number"), pytest.param('attempt = "tried"', id="string")],
)
def test_an_attempt_that_is_no_table_is_refused(line: str) -> None:
    """Spec: BODY-130"""
    assert _defects(block_body(MINIMAL_BLOCK_TOML + line + "\n")) == [
        ("attempt", "attempt must be a table")
    ]


def test_an_ending_written_into_an_open_table_is_a_valid_ended_one() -> None:
    """Spec: OUTCOME-01 -- the five ending keys join the open ones, which stay, and the
    grammar reads the result as valid."""
    ending = item_attempt.Ending(
        "dropped",
        date(2026, 11, 1),
        "It drifted.\nSee the record.",
        ("commit 89c3f5041", "overnightworks/aco#1080"),
        "The record is trusted again.",
    )
    ended = item_attempt.ended_attempt(OPEN_TABLE, ending)
    assert (ended, item_attempt.attempt_defects({"attempt": ended})) == (ENDED_TABLE, [])


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param({}, None, id="no-table"),
        pytest.param({"attempt": OPEN_TABLE}, item_attempt.AttemptStage.RUNNING, id="running"),
        pytest.param({"attempt": ENDED_TABLE}, item_attempt.AttemptStage.ENDED, id="ended"),
    ],
)
def test_the_stage_of_a_valid_block_is_running_ended_or_none(
    data: dict[str, object], expected: item_attempt.AttemptStage | None
) -> None:
    """Spec: BODY-158 -- an attempt without the ending keys runs, one with them has ended."""
    assert item_attempt.attempt_stage(data) is expected


@pytest.mark.parametrize(
    ("stage", "refused"),
    [
        pytest.param(None, False, id="no-table"),
        pytest.param(item_attempt.AttemptStage.RUNNING, True, id="running"),
        pytest.param(item_attempt.AttemptStage.ENDED, False, id="ended"),
    ],
)
def test_only_a_running_attempt_is_refused_with_its_subject_and_the_one_phrase(
    stage: item_attempt.AttemptStage | None, refused: bool
) -> None:
    """Spec: BODY-158, BODY-159"""
    expected = missing_outcome_sentence("work item #7") if refused else None
    assert item_attempt.missing_outcome(stage, "work item #7") == expected


@pytest.mark.parametrize("closed", [True, False], ids=["closed", "open"])
@pytest.mark.parametrize(
    ("data", "refused_when_closed"),
    [
        pytest.param({}, False, id="no-table"),
        pytest.param({"attempt": OPEN_TABLE}, True, id="running"),
        pytest.param({"attempt": ENDED_TABLE}, False, id="ended"),
        pytest.param({"attempt": "tried"}, False, id="not-a-table"),
        pytest.param({"attempt": {"tried": "A top role."}}, False, id="defective-table"),
    ],
)
def test_a_closed_item_with_a_running_attempt_alone_is_a_defect(
    data: dict[str, object], refused_when_closed: bool, closed: bool
) -> None:
    """Spec: BODY-158, BODY-160 -- one defect on `attempt`, none for an open item, an ended
    attempt or a table the grammar already refuses."""
    expected = [("attempt", missing_outcome_sentence("a closed item"))]
    refused = refused_when_closed and closed
    assert item_attempt.closed_attempt_defects(data, closed=closed) == (expected if refused else [])
