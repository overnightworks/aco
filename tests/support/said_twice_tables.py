"""Made-up `[said_twice]` tables of a block, and the body that carries one written key by key."""

import json
from datetime import date

from board_fixtures import MINIMAL_BLOCK_TOML, block_body

HASH = "sha256:" + "0123456789abcdef" * 4
WORDS: dict[str, object] = {
    "text": "I said this last week already.",
    "source": "chat with the head",
    "hash": HASH,
}
RECORD: dict[str, object] = {
    "cause": "not_found",
    "concerns": "example/repo#12, line 1",
    "said_on": date(2026, 11, 20),
    "recorded_by": "chief",
    "words": WORDS,
}
# A line of three backticks, a tilde line, a trailing space and a line break: what must not
# end the block's fence, and what a rewrite must not strip.
FENCE_TEXT = "first\n```\n~~~\nlast \n"


def _toml_value(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else json.dumps(value)


def _table_lines(header: str, table: dict[str, object]) -> list[str]:
    scalars = [(key, value) for key, value in table.items() if not isinstance(value, dict)]
    tables = [(key, value) for key, value in table.items() if isinstance(value, dict)]
    lines = [f"[{header}]", *(f"{key} = {_toml_value(value)}" for key, value in scalars)]
    for key, value in tables:
        lines.extend(["", *_table_lines(f"{header}.{key}", value)])
    return lines


def hand_written(table: dict[str, object]) -> str:
    """A body whose `[said_twice]` table, words table included, is written key by key as an
    author would, so a table the production writer cannot render still reaches the reader."""
    lines = _table_lines("said_twice", table)
    return block_body(MINIMAL_BLOCK_TOML + "\n" + "\n".join(lines) + "\n")
