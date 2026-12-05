"""Which reads of `refs/aco/state` move this worktree's fetch anchor and lineage stamp."""

from pathlib import Path

import pytest
from cli_fixtures import fresh_observation, real_git, run_cli
from github_fixtures import landed_world
from store_fixtures import claim_intent, commit_tree, lineage_observation

from aco import protocol, store

pytestmark = pytest.mark.integration


NUMBER = 12


def test_land_and_reset_reads_move_no_anchor_or_stamp_a_fetch_both_a_landed_write_the_stamp(
    bare_remote: Path,
    github_clone: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: CAS-49 -- driven through `land`'s preflight, `reset`'s dry run, a fetch and a
    landed write against one worktree."""
    landing = landed_world(github_clone, bare_remote, monkeypatch).landing
    clone = landing.clone
    peeked: list[tuple[object, object]] = []
    peek_state = store.peek_state

    def peeking(*, worktree: Path, remote: str) -> protocol.ClaimState:
        peeked.append(lineage_observation(worktree))
        return peek_state(worktree=worktree, remote=remote)

    monkeypatch.setattr(store, "peek_state", peeking)

    land = run_cli(["land", str(NUMBER), "--head", landing.head], capsys)

    assert land.status == 0
    assert set(peeked) == {(None, None)}
    landed_tip, anchor = lineage_observation(clone)
    assert landed_tip is not None
    assert anchor is not None
    tree = real_git(clone, "rev-parse", f"{landed_tip}^{{tree}}").stdout.strip()
    later_tip = commit_tree(clone, tree=tree, parent=landed_tip, message="a later transition")
    real_git(clone, "push", str(bare_remote), f"{later_tip}:{store.STATE_REF}")

    reset = run_cli(["reset", "--export-dir", str(tmp_path)], capsys)

    assert reset.status == 0
    assert f"(lease {later_tip})" in reset.stdout
    assert lineage_observation(clone) == (landed_tip, anchor)

    store.fetch_state(worktree=clone, remote=str(bare_remote))

    assert lineage_observation(clone) == (later_tip, later_tip)

    written = store.commit_transition(
        observed=fresh_observation(clone, bare_remote),
        subject=store.TransitionSubject("a landed write"),
        intent=claim_intent(),
    )

    assert written.tip not in (None, later_tip)
    assert lineage_observation(clone) == (written.tip, later_tip)
