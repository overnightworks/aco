"""How many times and when `aco land` observes `refs/aco/state`, against a real state ref."""

from pathlib import Path

import pytest
from cli_fixtures import run_cli
from github_fixtures import landed_world
from store_fixtures import lineage_observation

from aco import protocol, store

pytestmark = pytest.mark.integration


NUMBER = 12


def test_land_peeks_the_ref_in_its_preflight_and_observes_it_afresh_only_after_its_merge(
    bare_remote: Path,
    github_clone: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: CAS-54 -- the preflight's peek, before the merge, moves neither anchor nor
    stamp; the one fresh observation follows the merge."""
    landed = landed_world(github_clone, bare_remote, monkeypatch)
    landing = landed.landing
    observations: list[tuple[str, int, tuple[object, object]]] = []
    peek_state, fetch_state = store.peek_state, store.fetch_state

    def observe(kind: str) -> tuple[str, int, tuple[object, object]]:
        return kind, len(landing.forge.merge_calls), lineage_observation(landing.clone)

    def peeking(*, worktree: Path, remote: str) -> protocol.ClaimState:
        observations.append(observe("peek"))
        return peek_state(worktree=worktree, remote=remote)

    def fetching(*, worktree: Path, remote: str) -> protocol.ClaimState:
        observations.append(observe("fetch"))
        return fetch_state(worktree=worktree, remote=remote)

    monkeypatch.setattr(store, "peek_state", peeking)
    monkeypatch.setattr(store, "fetch_state", fetching)

    result = run_cli(["land", str(NUMBER), "--head", landing.head], capsys)

    assert result.status == 0
    assert {observation for observation in observations if observation[0] == "peek"} == {
        ("peek", 0, (None, None))
    }
    assert [observation for observation in observations if observation[0] == "fetch"] == [
        ("fetch", 1, (None, None))
    ]
