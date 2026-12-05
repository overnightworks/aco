"""`aco reset` reads the remote's tip directly, leaving this worktree's observation of it alone."""

from pathlib import Path

import pytest
from cli_fixtures import real_git, run_cli
from store_fixtures import commit_tree, lineage_observation

from aco import store

pytestmark = pytest.mark.integration


def test_reset_names_the_remotes_current_tip_and_moves_neither_anchor_nor_stamp(
    clone: Path,
    bare_remote: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`reset`'s read of the remote tip, a later one than this worktree observed."""
    observed_tip = store.bootstrap(worktree=clone, remote="origin")
    store.fetch_state(worktree=clone, remote="origin")
    tree = real_git(clone, "rev-parse", f"{observed_tip}^{{tree}}").stdout.strip()
    later_tip = commit_tree(clone, tree=tree, parent=observed_tip, message="a later transition")
    real_git(clone, "push", str(bare_remote), f"{later_tip}:{store.STATE_REF}")
    observation_before = lineage_observation(clone)
    assert observation_before == (observed_tip, observed_tip)

    result = run_cli(["reset", "--export-dir", str(tmp_path)], capsys)

    assert result.status == 0
    assert lineage_observation(clone) == observation_before
    assert f"would: delete {store.STATE_REF} on origin (lease {later_tip})\n" in result.stdout
