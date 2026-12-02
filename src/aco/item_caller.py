"""The one typed `caller` table of an item's `aco` block: the kind of caller the item
serves. A missing table means the kind is unknown. The grammar checks the form of the kind,
never whether it is true: the typing head judges that against the body's Caller section."""

from collections.abc import Mapping
from enum import StrEnum
from typing import cast

from .expectation_grammar import one_of
from .toml_text import toml_string

CALLER_KEY = "caller"
KIND_KEY = "kind"
KIND_PATH = f"{CALLER_KEY}.{KIND_KEY}"


class CallerKind(StrEnum):
    """The kinds of caller an item may serve, the one owner of their tokens."""

    OPERATOR = "operator"
    PERSON = "person"
    INCIDENT = "incident"
    RULING = "ruling"
    AGENT = "agent"


def caller_defects(data: Mapping[str, object]) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the block's `caller`, none when it is absent."""
    if CALLER_KEY not in data:
        return []
    value = data[CALLER_KEY]
    if not isinstance(value, dict):
        return [(CALLER_KEY, f"{CALLER_KEY} must be a table")]
    table = cast("dict[str, object]", value)
    defects: list[tuple[str, str]] = []
    if table.get(KIND_KEY) not in tuple(CallerKind):
        defects.append((KIND_PATH, f"{KIND_PATH} must be {one_of(tuple(CallerKind))}"))
    defects.extend(
        (f"{CALLER_KEY}.{key}", f"unknown key {CALLER_KEY}.{key}")
        for key in sorted(set(table) - {KIND_KEY})
    )
    return defects


def _kind_text(data: Mapping[str, object]) -> str | None:
    if CALLER_KEY not in data:
        return None
    return cast("Mapping[str, str]", data[CALLER_KEY])[KIND_KEY]


def caller_kind(data: Mapping[str, object]) -> CallerKind | None:
    """The kind of the `caller` table of a block `caller_defects` has found valid, none when
    the block has no table."""
    kind = _kind_text(data)
    return None if kind is None else CallerKind(kind)


def render_caller(data: Mapping[str, object]) -> list[str]:
    """The block lines of the `caller` table, none when absent. The text of the kind is
    written as given: refusing a wrong one is `caller_defects`' job."""
    kind = _kind_text(data)
    if kind is None:
        return []
    return ["", f"[{CALLER_KEY}]", f"{KIND_KEY} = {toml_string(kind)}"]
