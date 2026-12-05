"""The four top-level subtrees of `refs/aco/state` as the state read accepts them."""

from pathlib import Path

import pytest
from store_fixtures import blob, push_raw_state_tree

from aco import protocol, store

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "directory",
    [
        pytest.param(store.CLAIMS_DIRECTORY, id="claims"),
        pytest.param(store.IDS_DIRECTORY, id="ids"),
        pytest.param(store.ITEMS_DIRECTORY, id="items"),
        pytest.param(store.RUNS_DIRECTORY, id="runs"),
    ],
)
def test_fetch_state_refuses_a_top_level_entry_that_is_not_a_directory(
    bare_remote: Path, worktree: Path, directory: str
) -> None:
    """Spec: CAS-28."""
    tip = push_raw_state_tree(
        bare_remote,
        worktree,
        [
            ("100644", "blob", blob(worktree, b"version = 2\n"), "schema.toml"),
            ("100644", "blob", blob(worktree, b"not a tree\n"), directory),
        ],
    )

    with pytest.raises(protocol.MalformedStateTreeError) as refusal:
        store.fetch_state(worktree=worktree, remote=str(bare_remote))

    assert str(refusal.value) == f"{directory} at {tip} is not a directory"
