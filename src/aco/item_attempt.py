"""The one typed `attempt` table of an item's `aco` block: what was tried and what came
before it and, once the attempt ended, its outcome with the day, the why, the evidence
and what would reopen it. The ending keys come all together or not at all. The grammar
reads no clock: a date in the future passes here."""

from collections.abc import Mapping, Sequence
from datetime import date
from enum import StrEnum
from typing import cast

from . import protocol
from .expectation_grammar import NOT_A_LOCAL_DATE
from .toml_text import toml_string

ATTEMPT_KEY = "attempt"
TRIED_KEY = "tried"
BEFORE_KEY = "before"
OUTCOME_KEY = "outcome"
ENDED_ON_KEY = "ended_on"
WHY_KEY = "why"
EVIDENCE_KEY = "evidence"
REOPENS_WHEN_KEY = "reopens_when"
_OPEN_KEYS = (TRIED_KEY, BEFORE_KEY)
_ENDING_KEYS = (OUTCOME_KEY, ENDED_ON_KEY, WHY_KEY, EVIDENCE_KEY, REOPENS_WHEN_KEY)
_KNOWN_KEYS = frozenset((*_OPEN_KEYS, *_ENDING_KEYS))


class AttemptOutcome(StrEnum):
    """How an attempt ended."""

    TAKEN_BACK = "taken_back"
    DROPPED = "dropped"
    REPLACED = "replaced"


_OUTCOMES = frozenset(AttemptOutcome)


def _listed(names: Sequence[str], word: str) -> str:
    """`names` as a sentence list: `a, b word c`."""
    return f"{', '.join(names[:-1])} {word} {names[-1]}"


_OUTCOME_NAMES = _listed(list(AttemptOutcome), "or")


def _is_one_line_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not protocol.has_line_control(value)


def _is_non_blank_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_evidence(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(map(_is_one_line_text, value))


def _is_outcome(value: object) -> bool:
    return isinstance(value, str) and value in _OUTCOMES


def _is_local_date(value: object) -> bool:
    return type(value) is date


def _one_line_reason(key: str) -> str:
    return f"{ATTEMPT_KEY}.{key} must be a non-empty one-line string"


# Each key beside the check its value passes and the sentence that refuses it.
_VALUE_RULES = (
    (TRIED_KEY, _is_one_line_text, _one_line_reason(TRIED_KEY)),
    (BEFORE_KEY, _is_one_line_text, _one_line_reason(BEFORE_KEY)),
    (OUTCOME_KEY, _is_outcome, f"{ATTEMPT_KEY}.{OUTCOME_KEY} must be {_OUTCOME_NAMES}"),
    (ENDED_ON_KEY, _is_local_date, f"{ATTEMPT_KEY}.{ENDED_ON_KEY} {NOT_A_LOCAL_DATE}"),
    (WHY_KEY, _is_non_blank_text, f"{ATTEMPT_KEY}.{WHY_KEY} must be a non-empty string"),
    (
        EVIDENCE_KEY,
        _is_evidence,
        f"{ATTEMPT_KEY}.{EVIDENCE_KEY} must be an array of one or more non-empty one-line strings",
    ),
    (REOPENS_WHEN_KEY, _is_one_line_text, _one_line_reason(REOPENS_WHEN_KEY)),
)


def _partial_ending_defects(table: Mapping[str, object]) -> list[tuple[str, str]]:
    missing = [key for key in _ENDING_KEYS if key not in table]
    if not missing or len(missing) == len(_ENDING_KEYS):
        return []
    return [
        (
            ATTEMPT_KEY,
            f"{ATTEMPT_KEY} lacks {', '.join(missing)}: the ending keys "
            f"{_listed(_ENDING_KEYS, 'and')} come all together or none",
        )
    ]


def attempt_defects(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the block's `attempt`, none when it is absent."""
    if ATTEMPT_KEY not in data:
        return []
    value = data[ATTEMPT_KEY]
    if not isinstance(value, dict):
        return [(ATTEMPT_KEY, f"{ATTEMPT_KEY} must be a table")]
    table = cast("dict[str, object]", value)
    defects = [
        (f"{ATTEMPT_KEY}.{key}", reason)
        for key, is_valid, reason in _VALUE_RULES
        if (key in table or key in _OPEN_KEYS) and not is_valid(table.get(key))
    ]
    defects.extend(_partial_ending_defects(table))
    defects.extend(
        (f"{ATTEMPT_KEY}.{key}", f"unknown key {ATTEMPT_KEY}.{key}")
        for key in sorted(set(table) - _KNOWN_KEYS)
    )
    return defects


def _rendered_value(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(toml_string(entry) for entry in value) + "]"
    return toml_string(value)


def render_attempt(data: Mapping[str, object]) -> list[str]:
    """The block lines of the `attempt` table, which `attempt_defects` has already found
    valid, none when absent."""
    if ATTEMPT_KEY not in data:
        return []
    table = cast("dict[str, object]", data[ATTEMPT_KEY])
    return [
        "",
        f"[{ATTEMPT_KEY}]",
        *(
            f"{key} = {_rendered_value(table[key])}"
            for key in (*_OPEN_KEYS, *_ENDING_KEYS)
            if key in table
        ),
    ]
