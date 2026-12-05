"""`aco status` where the state ref's own history cannot be read for a claim's age."""

from pathlib import Path

import pytest
from cli_fixtures import run_cli
from store_fixtures import claim_intent, publish_claims_from_a_second_clone, state_ref_tip

from aco import process, store


def test_status_refuses_when_the_log_walk_of_the_state_history_fails(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: CAS-37 -- a status age read whose `git log --first-parent` walk fails."""
    publish_claims_from_a_second_clone(clone, bare_remote, (claim_intent(),))
    tip = state_ref_tip(bare_remote)
    real_run_captured = process.run_captured

    def failing_log(arguments: list[str]) -> process.CapturedResult:
        if "log" in arguments:
            return process.CapturedResult(exit_status=128, stdout=b"", stderr=b"fatal: bad object")
        return real_run_captured(arguments)

    monkeypatch.setattr(store.process, "run_captured", failing_log)

    result = run_cli(["status"], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ERROR: cannot read the commit history of {tip}: fatal: bad object\n",
    )
