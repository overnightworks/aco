"""`aco status` where the state ref's own history cannot be read for a claim's age."""

from pathlib import Path

import pytest
from cli_fixtures import run_cli
from store_fixtures import (
    claim_intent,
    fail_git_subprocesses_carrying,
    publish_claims_from_a_second_clone,
    state_ref_tip,
)

pytestmark = pytest.mark.integration


def test_status_refuses_when_the_log_walk_of_the_state_history_fails(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: CAS-37 -- a status age read whose `git log --first-parent` walk fails."""
    publish_claims_from_a_second_clone(clone, bare_remote, (claim_intent(),))
    tip = state_ref_tip(bare_remote)
    fail_git_subprocesses_carrying(monkeypatch, "log", stderr=b"fatal: bad object")

    result = run_cli(["status"], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ERROR: cannot read the commit history of {tip}: fatal: bad object\n",
    )
