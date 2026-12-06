"""The attempt scenarios that drive `aco outcome` or store a state-ref item file."""

from datetime import timedelta

import pytest
from cli_fixtures import FROZEN_CLI_NOW, CliRun, run_cli
from store_fixtures import state_ref_body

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
