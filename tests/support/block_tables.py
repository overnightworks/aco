"""Bodies that carry any table of a block written key by key, and the defects the codec reads
out of a refused body."""

import json
from datetime import date

from board_fixtures import MINIMAL_BLOCK_TOML, block_body

from aco import body
from aco.untyped_data import is_table


def _toml_value(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else json.dumps(value)


def _table_lines(header: str, table: dict[str, object]) -> list[str]:
    scalars = [(key, value) for key, value in table.items() if not is_table(value)]
    tables = [(key, value) for key, value in table.items() if is_table(value)]
    lines = [f"[{header}]", *(f"{key} = {_toml_value(value)}" for key, value in scalars)]
    for key, value in tables:
        lines.extend(["", *_table_lines(f"{header}.{key}", value)])
    return lines


def written_by_hand(header: str, table: dict[str, object]) -> str:
    """A body whose `[header]` table, nested tables included, is written key by key as an
    author would, so a table the production writer cannot render still reaches the reader."""
    lines = _table_lines(header, table)
    return block_body(MINIMAL_BLOCK_TOML + "\n" + "\n".join(lines) + "\n")


def body_defects(raw_body: str) -> list[tuple[str, str]]:
    """The `(field, message)` defects of `raw_body`, which must be one the codec refuses."""
    parsed = body.parse_body(raw_body)
    assert parsed.read_state is not body.BodyReadState.VALID
    return [(defect.field, defect.message) for defect in parsed.contract.defects]
