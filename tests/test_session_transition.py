"""`RunContext.transition`: the writes of one run chain onto each other's result."""

from collections import Counter
from pathlib import Path

import pytest
from board_fixtures import searchless
from cli_fixtures import fresh_observation, stub_board_config_tracked
from store_fixtures import claim_intent

from aco import forge, protocol, store
from aco.session import RunContext


def _forge_never_built(_context: RunContext) -> forge.ForgeReader:
    pytest.fail("a transition must not build the forge")


def _claim(issue: int) -> protocol.ClaimIntent:
    return claim_intent(
        identity=protocol.IssueIdentity(issue),
        branch=f"claude/issue-{issue}-cut",
        claim_id=f"c{issue}",
        operation_id=f"op-{issue}",
    )


def _transition_subject(issue: int) -> store.TransitionSubject:
    return store.TransitionSubject(f"claim issue {issue}")


def test_a_later_write_chains_onto_the_one_before_and_reads_afresh_only_after_a_rejection(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_call_spy: Counter[str],
) -> None:
    """Spec: CAS-58."""
    stub_board_config_tracked(monkeypatch)
    store.bootstrap(worktree=clone, remote=str(bare_remote))
    context = searchless(None, build_forge=_forge_never_built).for_directory(clone)
    _ = context.observation
    git_call_spy.clear()

    context.transition(_transition_subject(1), _claim(1))
    reads_after_the_first_write = (git_call_spy["ls-remote"], git_call_spy["fetch"])
    store.commit_transition(
        observed=fresh_observation(clone, bare_remote),
        subject=_transition_subject(3),
        intent=_claim(3),
    )
    git_call_spy.clear()
    written = context.transition(_transition_subject(2), _claim(2))

    assert reads_after_the_first_write == (0, 0)
    assert (git_call_spy["ls-remote"], git_call_spy["fetch"]) == (1, 1)
    assert set(written.claims) == {"issue-1", "issue-2", "issue-3"}
