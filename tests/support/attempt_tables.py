"""Made-up `[attempt]` tables of a block, the body that carries any table written key by key,
and the defects the codec reads out of a refused body."""

import json
import tomllib
from datetime import date, timedelta
from typing import cast

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import FROZEN_CLI_NOW, CliRun, run_cli
from label_witness import LabelWitnessForge
from store_fixtures import item_record

from aco import body, forge, item_attempt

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
TODAY = FROZEN_CLI_NOW.date()
TOMORROW = TODAY + timedelta(days=1)
YESTERDAY = TODAY - timedelta(days=1)
ENDING_FLAGS = [
    "--why",
    "It drifted.",
    "--evidence",
    "commit 89c3f5041",
    "--reopens-when",
    "Never.",
]
ENDED_AT_TODAY = {
    "outcome": "dropped",
    "ended_on": TODAY,
    "why": "It drifted.",
    "evidence": ["commit 89c3f5041"],
    "reopens_when": "Never.",
}


def end_attempt(
    item: str, capsys: pytest.CaptureFixture[str], *flags: str, outcome: str = "dropped"
) -> CliRun:
    """`aco outcome` on `item` with the ending flags `ENDING_FLAGS` names, `flags` after them."""
    return run_cli(["outcome", item, outcome, *ENDING_FLAGS, *flags], capsys)


def _toml_value(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else json.dumps(value)


def _is_array_of_tables(value: object) -> bool:
    return (
        isinstance(value, list) and bool(value) and all(isinstance(entry, dict) for entry in value)
    )


def _is_nested(value: object) -> bool:
    return isinstance(value, dict) or _is_array_of_tables(value)


def _entries(value: object) -> list[dict[str, object]]:
    """The tables a nested value stands for: itself, or each entry of an array of tables."""
    if isinstance(value, list):
        return cast("list[dict[str, object]]", value)
    return [cast("dict[str, object]", value)]


def _table_lines(header: str, table: dict[str, object], *, in_array: bool = False) -> list[str]:
    nested = [(key, value) for key, value in table.items() if _is_nested(value)]
    scalars = [(key, value) for key, value in table.items() if not _is_nested(value)]
    lines = [
        f"[[{header}]]" if in_array else f"[{header}]",
        *(f"{key} = {_toml_value(value)}" for key, value in scalars),
    ]
    for key, value in nested:
        for entry in _entries(value):
            lines.extend(
                ["", *_table_lines(f"{header}.{key}", entry, in_array=isinstance(value, list))]
            )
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


def hand_written(table: dict[str, object]) -> str:
    """The body `written_by_hand` makes of `table` as the block's `[attempt]`."""
    return written_by_hand("attempt", table)


def state_ref_attempt_file(table: dict[str, object] | None, *, closed: bool = False) -> bytes:
    """The stored file of a state-ref item `Karte` carrying `table` as its `[attempt]`, none
    for an item that is no attempt, open or closed."""
    record = item_record(
        title="Karte",
        state="closed" if closed else "open",
        kind="task",
        closed_at="2026-09-20T00:00:00Z" if closed else None,
    )
    data = {**tomllib.loads(MINIMAL_BLOCK_TOML), "record": record}
    if table is not None:
        data["attempt"] = table
    return block_body(body.render_block(data).removesuffix("\n")).encode()


def stored_attempt(raw_body: str) -> dict[str, object]:
    """The `[attempt]` table of `raw_body`'s block, which must carry one."""
    table = item_attempt.attempt_table(body.locate_block(raw_body).data)
    assert table is not None
    return table


def missing_outcome_sentence(subject: str) -> str:
    """The refusal of a running attempt as BODY-158 and BODY-159 print it for `subject`."""
    return (
        f"{subject} is an attempt without its outcome: record it with aco outcome once it "
        "ended; while it runs, its work goes on a child or another item"
    )


def ended_attempt_toml(outcome: str, shown: str | None = None) -> str:
    """The raw TOML keys of an ended `[attempt]` with `outcome`, then `shown = <shown>` as the
    table's last key when given, written as a person types it."""
    keys = (
        'tried = "A top role."\nbefore = "none"\n'
        f'outcome = "{outcome}"\nended_on = 2026-11-01\nwhy = "It was shown."\n'
        'evidence = ["commit 89c3f5041"]\nreopens_when = "Never."\n'
    )
    return keys if shown is None else f"{keys}shown = {shown}\n"


def attempt_beside_lines(attempt_toml: str, *lines: str) -> str:
    """A body whose `[attempt]` is the raw TOML `attempt_toml`, ahead of the `[[expectation]]`
    `lines` in the order given."""
    return block_body(
        MINIMAL_BLOCK_TOML + "\n[attempt]\n" + attempt_toml + "".join(f"\n{line}" for line in lines)
    )


def served_issue(
    raw_body: str, *, state: forge.ItemState = forge.ItemState.OPEN, is_landing: bool = False
) -> LabelWitnessForge:
    """A forge whose issue 7 holds `raw_body`."""
    reference = forge.ItemReference(state, "Karte", raw_body, is_landing, author_is_member=True)
    return LabelWitnessForge(issue_references={7: reference})
