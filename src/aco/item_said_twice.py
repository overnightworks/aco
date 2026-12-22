"""The one typed `said_twice` table of an item's `aco` block: the record that the operator
had to explain something again. It holds one event, its cause, one pointer, its day, the
role that recorded it and one quote; no key describes the person quoted. The pointer is
never resolved, and the grammar reads no clock: a day in the future passes."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import cast

from .agent_identity import asked_by_defect
from .card_rules import is_one_line_text
from .expectation_grammar import NOT_A_LOCAL_DATE, one_of
from .item_quote import HASH_KEY, quote_defects, quote_table, render_quote
from .toml_text import toml_string

SAID_TWICE_LABEL = "said-twice"
SAID_TWICE_KEY = "said_twice"
CAUSE_KEY = "cause"
CONCERNS_KEY = "concerns"
SAID_ON_KEY = "said_on"
RECORDED_BY_KEY = "recorded_by"
WORDS_KEY = "words"
WORDS_PATH = f"{SAID_TWICE_KEY}.{WORDS_KEY}"
_VALUE_KEYS = (CAUSE_KEY, CONCERNS_KEY, SAID_ON_KEY, RECORDED_BY_KEY)
_KNOWN_KEYS = frozenset((*_VALUE_KEYS, WORDS_KEY))

CAUSES = ("not_written", "not_found", "not_followed")

# The text a said-twice record carries beside its table: the same for every cause, and no
# field of the call but the day is in it.
PROSE = (
    "The operator had to explain this again; the block's said_twice table records the cause, "
    "the record concerned and his words."
)
NEXT = (
    "None: a said-twice record is closed when written; the fix of its cause is the item or "
    "record its concerns names."
)
DONE_WHEN = "Closed when written: a said-twice record is one event and owes no work."


def now_of_record(today: date) -> str:
    return f"Recorded and closed by record_said_twice on {today.isoformat()}."


@dataclass(frozen=True)
class SaidTwice:
    """What the session he told reports: the `title` of the record's item, the `cause`, what it
    `concerns`, his `words` and the `source` that places them, and the day (`None`: today)."""

    title: str
    cause: str
    concerns: str
    words: str
    source: str
    said_on: date | None


def words_hash_of(table: Mapping[str, object]) -> object:
    """The `hash` of the words of a valid `said_twice` table."""
    return _as_table(table[WORDS_KEY])[HASH_KEY]


def said_twice_table(told: SaidTwice, said_on: date, recorded_by: str | None) -> dict[str, object]:
    """The block's `said_twice` table of `told` said on `said_on`, the role that recorded it
    when there is one, his words stamped with their hash as stored, never stripped."""
    return {
        CAUSE_KEY: told.cause,
        CONCERNS_KEY: told.concerns,
        SAID_ON_KEY: said_on,
        **({} if recorded_by is None else {RECORDED_BY_KEY: recorded_by}),
        WORDS_KEY: quote_table(told.words, told.source),
    }


def _is_cause(value: object) -> bool:
    return isinstance(value, str) and value in CAUSES


def _is_local_date(value: object) -> bool:
    return type(value) is date


# Each required key beside the check its value passes and the sentence that refuses it.
_REQUIRED_RULES = (
    (CAUSE_KEY, _is_cause, f"must be {one_of(CAUSES)}"),
    (CONCERNS_KEY, is_one_line_text, "must be a non-empty one-line string"),
    (SAID_ON_KEY, _is_local_date, NOT_A_LOCAL_DATE),
)


def _as_table(value: object) -> dict[str, object]:
    """A TOML table, whose keys are strings by the grammar of TOML."""
    return cast("dict[str, object]", value)


def _recorded_by_defects(table: Mapping[str, object]) -> list[tuple[str, str]]:
    if RECORDED_BY_KEY not in table:
        return []
    reason = asked_by_defect(table[RECORDED_BY_KEY])
    if reason is None:
        return []
    path = f"{SAID_TWICE_KEY}.{RECORDED_BY_KEY}"
    return [(path, f"{path} {reason}")]


def said_twice_defects(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the block's `said_twice`, none when it is absent."""
    if SAID_TWICE_KEY not in data:
        return []
    value = data[SAID_TWICE_KEY]
    if not isinstance(value, dict):
        return [(SAID_TWICE_KEY, f"{SAID_TWICE_KEY} must be a table")]
    table = _as_table(value)
    defects = [
        (f"{SAID_TWICE_KEY}.{key}", f"{SAID_TWICE_KEY}.{key} {reason}")
        for key, is_valid, reason in _REQUIRED_RULES
        if not is_valid(table.get(key))
    ]
    defects.extend(_recorded_by_defects(table))
    defects.extend(quote_defects(table, WORDS_KEY, WORDS_PATH))
    defects.extend(
        (f"{SAID_TWICE_KEY}.{key}", f"unknown key {SAID_TWICE_KEY}.{key}")
        for key in sorted(set(table) - _KNOWN_KEYS)
    )
    return defects


def _rendered_value(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else toml_string(value)


def render_said_twice(data: Mapping[str, object]) -> list[str]:
    """The block lines of the `said_twice` table and its words table, which
    `said_twice_defects` has already found valid, none when absent."""
    if SAID_TWICE_KEY not in data:
        return []
    table = _as_table(data[SAID_TWICE_KEY])
    return [
        "",
        f"[{SAID_TWICE_KEY}]",
        *(f"{key} = {_rendered_value(table[key])}" for key in _VALUE_KEYS if key in table),
        *render_quote(_as_table(table[WORDS_KEY]), WORDS_PATH),
    ]
