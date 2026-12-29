"""What `adopt` does when the fetch of the pull request's head branch moves or fails."""

from pathlib import Path

import pytest
from adoption_world import AdoptionWorld, adopt
from cli_fixtures import ADOPTED_BRANCH, ADOPTED_PULL_REQUEST, real_git

from aco import checkout, protocol

pytestmark = pytest.mark.integration


def test_adopt_refuses_as_moved_when_the_remote_deletes_the_head_branch_during_the_fetch(
    world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: ADOPT-10 -- a branch that vanishes between the remote's answer and the fetch
    is the same refusal, not git's own error."""
    fetch_remote_branches = checkout.fetch_remote_branches

    def fetch_after_the_branch_vanishes(
        remote: str, branches: tuple[str, ...], *, directory: Path
    ) -> None:
        real_git(world.clone, "push", "-q", "origin", f":{ADOPTED_BRANCH}")
        fetch_remote_branches(remote, branches, directory=directory)

    monkeypatch.setattr(checkout, "fetch_remote_branches", fetch_after_the_branch_vanishes)
    before = world.effects()

    result = adopt(capsys)

    sentence = f"pull request #{ADOPTED_PULL_REQUEST} moved while adopt read it; run start again"
    assert (result.status, result.stdout, result.stderr) == (2, "", f"ERROR: {sentence}\n")
    assert world.effects() == before


def test_adopt_passes_git_fetch_error_through_while_the_head_branch_remains(
    world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: ADOPT-10 -- a failed fetch of a branch the remote still has is git's own error."""
    sentence = "the remote hung up unexpectedly"

    def fail_the_fetch(remote: str, branches: tuple[str, ...], *, directory: Path) -> None:
        raise protocol.ClaimError(sentence)

    monkeypatch.setattr(checkout, "fetch_remote_branches", fail_the_fetch)
    before = world.effects()

    result = adopt(capsys)

    assert (result.status, result.stdout, result.stderr) == (2, "", f"ERROR: {sentence}\n")
    assert world.effects() == before


def test_a_fetch_of_a_branch_the_remote_lacks_fails_loud(world: AdoptionWorld) -> None:
    """Spec: ADOPT-10 -- `adopt` asks the remote first; the fetch itself never passes silently."""
    with pytest.raises(protocol.ClaimError, match="no-such-branch"):
        checkout.fetch_remote_branches("origin", ("no-such-branch",), directory=world.clone)
