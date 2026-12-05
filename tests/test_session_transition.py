"""`RunContext.transition`: the writes of one run chain onto each other's result."""

from collections import Counter
from pathlib import Path

import pytest
from board_fixtures import forge_never_built, searchless
from cli_fixtures import fresh_observation, stub_board_config_tracked
from store_fixtures import claim_intent

from aco import protocol, store
from aco.session import RunContext

pytestmark = pytest.mark.integration


def _claim(issue: int) -> protocol.ClaimIntent:
    return claim_intent(
        identity=protocol.IssueIdentity(issue),
        branch=f"claude/issue-{issue}-cut",
        claim_id=f"c{issue}",
        operation_id=f"op-{issue}",
    )


def _transition_subject(issue: int) -> store.TransitionSubject:
    return store.TransitionSubject(f"claim issue {issue}")


def _context_observing_a_bootstrapped_store(
    clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch, git_call_spy: Counter[str]
) -> RunContext:
    stub_board_config_tracked(monkeypatch)
    store.bootstrap(worktree=clone, remote=str(bare_remote))
    context = searchless(None, build_forge=forge_never_built).for_directory(clone)
    _ = context.observation
    git_call_spy.clear()
    return context


def _reads(git_call_spy: Counter[str]) -> tuple[int, int]:
    return git_call_spy["ls-remote"], git_call_spy["fetch"]


def test_a_later_write_applies_to_the_state_the_write_before_it_wrote_without_reading(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_call_spy: Counter[str],
) -> None:
    """Spec: CAS-58 -- the first half: no read between two uncontended writes."""
    context = _context_observing_a_bootstrapped_store(clone, bare_remote, monkeypatch, git_call_spy)

    context.transition(_transition_subject(1), _claim(1))
    written = context.transition(_transition_subject(2), _claim(2))

    assert _reads(git_call_spy) == (0, 0)
    assert set(written.claims) == {"issue-1", "issue-2"}


def test_a_write_rejected_after_a_rival_reads_afresh_once_and_applies_to_what_it_read(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_call_spy: Counter[str],
) -> None:
    """Spec: CAS-58 -- the second half: a rejected write reads the ref afresh once."""
    context = _context_observing_a_bootstrapped_store(clone, bare_remote, monkeypatch, git_call_spy)
    context.transition(_transition_subject(1), _claim(1))
    store.commit_transition(
        observed=fresh_observation(clone, bare_remote),
        subject=_transition_subject(3),
        intent=_claim(3),
    )
    git_call_spy.clear()

    written = context.transition(_transition_subject(2), _claim(2))

    assert _reads(git_call_spy) == (1, 1)
    assert set(written.claims) == {"issue-1", "issue-2", "issue-3"}
