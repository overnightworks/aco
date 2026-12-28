"""The single typed tables of an item's `aco` block that render after the empty slice table
and before the first `[[expectation]]`, in one ordered list: a new table is one entry here.
`wait` and `handover` render earlier and stay with the block."""

from collections.abc import Callable, Mapping
from typing import NamedTuple

from .item_attempt import ATTEMPT_KEY, attempt_defects, render_attempt
from .item_caller import CALLER_KEY, caller_defects, render_caller
from .item_said_twice import SAID_TWICE_KEY, WORDS_PATH, render_said_twice, said_twice_defects
from .item_step import STEP_KEY, render_step, step_defects
from .item_wait import OPERATOR_KEY, valid_wait, waits_on_operator

_Defects = Callable[[Mapping[str, object]], list[tuple[str, str]]]
_Render = Callable[[Mapping[str, object]], list[str]]


class _Table(NamedTuple):
    key: str
    defects: _Defects
    render: _Render
    # The header names refused below the fence; `step` has none, it reads as prose there.
    outside_headers: tuple[str, ...]


def _step_defects_with_wait(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The refusals of `step`, or of its absence: an operator `wait` needs one."""
    if STEP_KEY not in data and waits_on_operator(valid_wait(data)):
        return [(STEP_KEY, f"{STEP_KEY} is required when wait names {OPERATOR_KEY}")]
    return step_defects(data)


_TABLES = (
    _Table(CALLER_KEY, caller_defects, render_caller, (CALLER_KEY,)),
    _Table(STEP_KEY, _step_defects_with_wait, render_step, ()),
    _Table(ATTEMPT_KEY, attempt_defects, render_attempt, (ATTEMPT_KEY,)),
    _Table(
        SAID_TWICE_KEY,
        said_twice_defects,
        render_said_twice,
        (SAID_TWICE_KEY, WORDS_PATH),
    ),
)

TABLE_KEYS = tuple(table.key for table in _TABLES)
OUTSIDE_HEADERS = tuple(header for table in _TABLES for header in table.outside_headers)


def table_defects(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of every table, in the order of the list."""
    return [defect for table in _TABLES for defect in table.defects(data)]


def render_tables(data: Mapping[str, object]) -> list[str]:
    """The block lines of every table `table_defects` has found valid, in the order of the
    list."""
    return [line for table in _TABLES for line in table.render(data)]
