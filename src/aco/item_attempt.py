"""The one typed `attempt` table of an item's `aco` block: what was tried and what came
before it and, once the attempt ended, its outcome with the day, the why, the evidence
and what would reopen it. The ending keys come all together or not at all. A kept attempt
also names the line of the item he ruled on the board. The grammar reads no clock: a date
in the future passes here."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import cast

from .card_rules import is_non_blank_text, is_one_line_text
from .expectation_grammar import NOT_A_LOCAL_DATE, is_board_ruled_line, one_of
from .item_quote import render_quote, words_defects
from .toml_text import toml_string

ATTEMPT_KEY = "attempt"
ATTEMPT_LABEL = "attempt"
TRIED_KEY = "tried"
BEFORE_KEY = "before"
OUTCOME_KEY = "outcome"
ENDED_ON_KEY = "ended_on"
WHY_KEY = "why"
EVIDENCE_KEY = "evidence"
REOPENS_WHEN_KEY = "reopens_when"
SHOWN_KEY = "shown"
SHOWN_LINE_KEY = "line"
WORDS_KEY = "words"
WORDS_PATH = f"{ATTEMPT_KEY}.{WORDS_KEY}"
_OPEN_KEYS = (TRIED_KEY, BEFORE_KEY)
_ENDING_KEYS = (OUTCOME_KEY, ENDED_ON_KEY, WHY_KEY, EVIDENCE_KEY, REOPENS_WHEN_KEY)
_OWN_KEYS = (*_OPEN_KEYS, *_ENDING_KEYS, SHOWN_KEY)
_KNOWN_KEYS = frozenset((*_OWN_KEYS, WORDS_KEY))


KEPT = "kept"
UNSHOWN_OUTCOMES = ("taken_back", "dropped", "replaced")
OUTCOMES = (KEPT, *UNSHOWN_OUTCOMES)


_OUTCOME_NAMES = one_of(OUTCOMES)


def _is_evidence(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(map(is_one_line_text, value))


def _is_outcome(value: object) -> bool:
    return isinstance(value, str) and value in OUTCOMES


def _is_local_date(value: object) -> bool:
    return type(value) is date


def _one_line_reason(key: str) -> str:
    return f"{ATTEMPT_KEY}.{key} must be a non-empty one-line string"


# Each key beside the check its value passes and the sentence that refuses it.
_VALUE_RULES = (
    (TRIED_KEY, is_one_line_text, _one_line_reason(TRIED_KEY)),
    (BEFORE_KEY, is_one_line_text, _one_line_reason(BEFORE_KEY)),
    (OUTCOME_KEY, _is_outcome, f"{ATTEMPT_KEY}.{OUTCOME_KEY} must be {_OUTCOME_NAMES}"),
    (ENDED_ON_KEY, _is_local_date, f"{ATTEMPT_KEY}.{ENDED_ON_KEY} {NOT_A_LOCAL_DATE}"),
    (WHY_KEY, is_non_blank_text, f"{ATTEMPT_KEY}.{WHY_KEY} must be a non-empty string"),
    (
        EVIDENCE_KEY,
        _is_evidence,
        f"{ATTEMPT_KEY}.{EVIDENCE_KEY} must be an array of one or more non-empty one-line strings",
    ),
    (REOPENS_WHEN_KEY, is_one_line_text, _one_line_reason(REOPENS_WHEN_KEY)),
)


def _partial_ending_defects(table: Mapping[str, object]) -> list[tuple[str, str]]:
    missing = [key for key in _ENDING_KEYS if key not in table]
    if not missing or len(missing) == len(_ENDING_KEYS):
        return []
    return [
        (
            ATTEMPT_KEY,
            f"{ATTEMPT_KEY} lacks {', '.join(missing)}: the ending keys "
            f"{one_of(_ENDING_KEYS, 'and')} come all together or none",
        )
    ]


def _as_table(value: object) -> dict[str, object]:
    """A TOML table, whose keys are strings by the grammar of TOML."""
    return cast("dict[str, object]", value)


def _shown_line(shown: object) -> int | None:
    """The line of a `shown` that is a table whose one key is a positive integer `line`."""
    if not isinstance(shown, dict) or set(shown) != {SHOWN_LINE_KEY}:
        return None
    line = shown[SHOWN_LINE_KEY]
    return line if type(line) is int and line >= 1 else None


def _shown_defects(
    data: Mapping[str, object], table: Mapping[str, object]
) -> list[tuple[str, str]]:
    """The refusals of `shown`: required beside `kept`, allowed nowhere else, and then a
    table naming a line of the item that he ruled on the board."""
    field = f"{ATTEMPT_KEY}.{SHOWN_KEY}"
    kept = table.get(OUTCOME_KEY) == KEPT
    if SHOWN_KEY not in table:
        return [(field, f"{field} is required beside outcome {KEPT}")] if kept else []
    if not kept:
        return [(field, f"{field} belongs only to outcome {KEPT}")]
    line = _shown_line(table[SHOWN_KEY])
    if line is None:
        return [
            (field, f"{field} must be a table whose one key {SHOWN_LINE_KEY} is a positive integer")
        ]
    if not is_board_ruled_line(data, line):
        line_field = f"{field}.{SHOWN_LINE_KEY}"
        return [(line_field, f"{line_field} {line} names no line of this item ruled on the board")]
    return []


def _words_defects(table: Mapping[str, object]) -> list[tuple[str, str]]:
    """The refusals of `words`: an array of one or more tables, each a quote."""
    if WORDS_KEY not in table:
        return []
    entries = table[WORDS_KEY]
    if not isinstance(entries, list) or not entries:
        return [(WORDS_PATH, f"{WORDS_PATH} must be an array of one or more tables")]
    return [
        defect
        for index, entry in enumerate(entries)
        for defect in words_defects(entry, f"{WORDS_PATH}[{index}]")
    ]


def attempt_defects(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the block's `attempt`, none when it is absent."""
    if ATTEMPT_KEY not in data:
        return []
    value = data[ATTEMPT_KEY]
    if not isinstance(value, dict):
        return [(ATTEMPT_KEY, f"{ATTEMPT_KEY} must be a table")]
    table = _as_table(value)
    defects = [
        (f"{ATTEMPT_KEY}.{key}", reason)
        for key, is_valid, reason in _VALUE_RULES
        if (key in table or key in _OPEN_KEYS) and not is_valid(table.get(key))
    ]
    defects.extend(_partial_ending_defects(table))
    defects.extend(_shown_defects(data, table))
    defects.extend(_words_defects(table))
    defects.extend(
        (f"{ATTEMPT_KEY}.{key}", f"unknown key {ATTEMPT_KEY}.{key}")
        for key in sorted(set(table) - _KNOWN_KEYS)
    )
    return defects


def _rendered_value(value: object) -> str:
    if isinstance(value, dict):
        entries = ", ".join(f"{key} = {_rendered_value(entry)}" for key, entry in value.items())
        return "{ " + entries + " }"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(toml_string(entry) for entry in value) + "]"
    return toml_string(value)


def render_attempt(data: Mapping[str, object]) -> list[str]:
    """The block lines of the `attempt` table and its `[[attempt.words]]` entries, which
    `attempt_defects` has already found valid, none when absent."""
    if ATTEMPT_KEY not in data:
        return []
    table = _as_table(data[ATTEMPT_KEY])
    return [
        "",
        f"[{ATTEMPT_KEY}]",
        *(f"{key} = {_rendered_value(table[key])}" for key in _OWN_KEYS if key in table),
        *(
            line
            for entry in cast("list[dict[str, object]]", table.get(WORDS_KEY, []))
            for line in render_quote(entry, WORDS_PATH, in_array=True)
        ),
    ]


def attempt_table(data: Mapping[str, object]) -> dict[str, object] | None:
    """The `attempt` table of a block `attempt_defects` has found valid, none when absent."""
    return None if ATTEMPT_KEY not in data else _as_table(data[ATTEMPT_KEY])


def has_ended(table: Mapping[str, object]) -> bool:
    """Whether the table carries its ending, which comes with all five keys or none."""
    return OUTCOME_KEY in table


class AttemptStage(StrEnum):
    """Where an item's attempt stands: its ending keys are absent or present."""

    RUNNING = "running"
    ENDED = "ended"


OUTCOME_MISSING = (
    "an attempt without its outcome: record it with aco outcome once it ended; "
    "while it runs, its work goes on a child or another item"
)
_CLOSED_ITEM = "a closed item"


def attempt_stage(data: Mapping[str, object]) -> AttemptStage | None:
    """The stage of the `attempt` table of a block `attempt_defects` has found valid, none
    when the block has no table."""
    table = attempt_table(data)
    if table is None:
        return None
    return AttemptStage.ENDED if has_ended(table) else AttemptStage.RUNNING


def missing_outcome(stage: AttemptStage | None, subject: str) -> str | None:
    """The sentence that refuses to close, land or release `subject` while its attempt
    runs, none for any other stage."""
    return f"{subject} is {OUTCOME_MISSING}" if stage is AttemptStage.RUNNING else None


def closed_attempt_defects(data: Mapping[str, object], *, closed: bool) -> list[tuple[str, str]]:
    """The `(field, message)` refusal of a closed item whose attempt runs; none for an open
    item, an absent table or a table `attempt_defects` already refuses."""
    if not closed or attempt_defects(data):
        return []
    sentence = missing_outcome(attempt_stage(data), _CLOSED_ITEM)
    return [] if sentence is None else [(ATTEMPT_KEY, sentence)]


@dataclass(frozen=True)
class Ending:
    """How an attempt ended: the five ending keys' values and, for a kept attempt, the line
    that showed it."""

    outcome: str
    ended_on: date
    why: str
    evidence: tuple[str, ...]
    reopens_when: str
    shown_line: int | None = None


def ended_attempt(table: Mapping[str, object], ending: Ending) -> dict[str, object]:
    """`table` with the five ending keys written and `shown` when the ending names a line;
    every other key stays."""
    shown = {} if ending.shown_line is None else {SHOWN_KEY: {SHOWN_LINE_KEY: ending.shown_line}}
    return {
        **table,
        OUTCOME_KEY: ending.outcome,
        ENDED_ON_KEY: ending.ended_on,
        WHY_KEY: ending.why,
        EVIDENCE_KEY: list(ending.evidence),
        REOPENS_WHEN_KEY: ending.reopens_when,
        **shown,
    }


def quoted_attempt(table: Mapping[str, object], words: Mapping[str, str]) -> dict[str, object]:
    """`table` with the quote `words` appended after every entry of its `words`; every other
    key stays."""
    entries = cast("list[object]", table.get(WORDS_KEY, []))
    return {**table, WORDS_KEY: [*entries, words]}
