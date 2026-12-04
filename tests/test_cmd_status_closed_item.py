"""`aco status` and `aco board` on a closed item a live claim still sits on, on a real
`storage = "state-ref"` checkout and a bare `file://` remote."""

import json
from pathlib import Path

import pytest
from attempt_tables import state_ref_attempt_file
from cli_fixtures import run_cli
from store_fixtures import SEEDED_ITEM_ID, SeedItem, fresh_observation

from aco import items, protocol, store

ITEM_NUMBER = items.item_number(SEEDED_ITEM_ID)


def test_a_closed_item_stays_claimed_in_status_but_drops_from_the_board(
    capsys: pytest.CaptureFixture[str], seed_item: SeedItem, bare_remote: Path, worktree: Path
) -> None:
    """Spec: CLAIM-52."""
    seed_item(state_ref_attempt_file(None, closed=True))
    store.commit_transition(
        observed=fresh_observation(worktree, f"file://{bare_remote}"),
        subject=store.TransitionSubject(f"claim issue {ITEM_NUMBER}"),
        intent=protocol.ClaimIntent(
            identity=protocol.IssueIdentity(ITEM_NUMBER),
            agent="Codex Sol",
            role="builder",
            base=protocol.ObjectId("c" * 40),
            branch="codex/closed-and-claimed",
            scope=("README",),
            claim_id=protocol.ClaimId("closed-and-claimed"),
            operation_id="closed-and-claimed-op",
        ),
    )

    status = run_cli(["status", str(ITEM_NUMBER)], capsys).expect_success()
    board = json.loads(run_cli(["board", "--json"], capsys).expect_success())

    assert status.startswith(f"CLAIMED issue {SEEDED_ITEM_ID}: Codex Sol (builder)")
    assert board["items"] == []
