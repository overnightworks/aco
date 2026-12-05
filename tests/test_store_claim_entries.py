"""The claim's entry in the state ref's tree, on real git against a real bare remote."""

from pathlib import Path

import pytest
from cli_fixtures import fresh_observation, set_git_identity
from store_fixtures import claim_intent, state_ref_listing

from aco import protocol, store


@pytest.fixture(autouse=True)
def _git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    set_git_identity(monkeypatch)


@pytest.mark.parametrize(
    ("identity", "branch", "entry"),
    [
        pytest.param(
            protocol.IssueIdentity(42),
            "claude/anything-else",
            "claims/issue-42.toml",
            id="issue-claim-is-named-by-its-number-whatever-its-branch",
        ),
        pytest.param(
            protocol.LaneIdentity(),
            "issue-1",
            "claims/lane-issue-1.toml",
            id="lane-branch-named-issue-1-never-takes-the-entry-of-issue-1",
        ),
    ],
)
def test_a_claim_lands_as_one_tree_entry_under_its_key(
    bare_remote: Path,
    worktree: Path,
    identity: protocol.ClaimIdentity,
    branch: str,
    entry: str,
) -> None:
    """Spec: CLAIM-02, CLAIM-04."""
    store.bootstrap(worktree=worktree, remote=str(bare_remote))
    store.commit_transition(
        observed=fresh_observation(worktree, bare_remote),
        subject=store.TransitionSubject("claim"),
        intent=claim_intent(identity=identity, branch=branch),
    )

    claim_entries = [
        path.decode() for path in state_ref_listing(bare_remote) if path.startswith(b"claims/")
    ]
    assert claim_entries == [entry]
