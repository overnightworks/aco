"""Made-up `[attempt]` tables of a block and the bodies and stored files that carry them."""

from datetime import date, timedelta

import pytest
from block_tables import written_by_hand
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import FROZEN_CLI_NOW, CliRun, run_cli
from store_fixtures import state_ref_body

from aco import body, item_attempt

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


def hand_written(table: dict[str, object]) -> str:
    """The body `written_by_hand` makes of `table` as the block's `[attempt]`."""
    return written_by_hand("attempt", table)


def state_ref_attempt_file(
    table: dict[str, object] | None,
    *,
    closed: bool = False,
    kind: str = "task",
    parent: str | None = None,
) -> bytes:
    """The stored file of a state-ref item `Karte` carrying `table` as its `[attempt]`, none
    for an item that is no attempt, open or closed, of `kind` under `parent`."""
    return state_ref_body(
        "Prose before.",
        tables={} if table is None else {"attempt": table},
        state="closed" if closed else "open",
        closed_at="2026-09-20T00:00:00Z" if closed else None,
        kind=kind,
        parent=parent,
    ).encode()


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
