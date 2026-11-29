"""Made-up `[attempt]` tables of a block, and the body that carries one written key by key."""

import json
from datetime import date

from board_fixtures import MINIMAL_BLOCK_TOML, block_body

OPEN_TABLE: dict[str, object] = {"tried": "A top role.", "before": "none"}
ENDED_TABLE: dict[str, object] = {
    **OPEN_TABLE,
    "outcome": "dropped",
    "ended_on": date(2026, 11, 1),
    "why": "It drifted.\nSee the record.",
    "evidence": ["commit 89c3f5041", "overnightworks/aco#1080"],
    "reopens_when": "The record is trusted again.",
}
ENDING_KEYS = ("outcome", "ended_on", "why", "evidence", "reopens_when")


def without(table: dict[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in table.items() if name != key}


def _toml_value(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else json.dumps(value)


def hand_written(table: dict[str, object]) -> str:
    """A body whose `[attempt]` table is written key by key as an author would, so a table
    the production writer cannot render still reaches the reader."""
    lines = (f"{key} = {_toml_value(value)}" for key, value in table.items())
    return block_body(MINIMAL_BLOCK_TOML + "[attempt]\n" + "\n".join(lines) + "\n")
