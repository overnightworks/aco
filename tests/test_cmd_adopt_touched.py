"""`aco start --pr` beside a live claim whose branch changed paths outside its scope: the
overlap such a path makes with the adopted listing, and the warning an unread branch
leaves while the adoption goes on."""

from dataclasses import replace

import pytest
from adoption_world import (
    ADOPTED_BODY,
    AdoptionWorld,
    adopt,
    adopted_claim,
    hold_a_peer_branch,
)
from cli_fixtures import ADOPTED_BRANCH, ADOPTED_PULL_REQUEST, real_git, stub_one_git_call

pytestmark = pytest.mark.integration


PEER_BRANCH = "claude/issue-9-lock"
TRUNK = "refs/remotes/origin/main"


def test_adopt_names_a_live_claim_whose_branch_touched_a_path_of_the_listing(
    world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-78, ADOPT-14"""
    hold_a_peer_branch(world, PEER_BRANCH, scope=("docs/guide.md",), commits=("pyproject.toml",))

    result = adopt(capsys)

    assert (result.status, result.stderr) == (0, "")
    assert "; overlaps issue #9 on pyproject.toml\n" in result.stdout
    assert world.forge.body_writes == [(ADOPTED_PULL_REQUEST, ADOPTED_BODY)]


def test_adopt_warns_before_claimed_for_an_unread_branch_and_still_writes_the_line(
    world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: CLAIM-80, CLAIM-81"""
    tip = hold_a_peer_branch(world, PEER_BRANCH, scope=("uv.lock",), commits=("pyproject.toml",))
    answered = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", "-z", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken",
    )

    result = adopt(capsys)

    lines = result.stdout.splitlines()
    warning = (
        "WARNING: issue #9's branch is unread, so it overlaps on its scope alone: fatal: broken"
    )
    assert result.status == 0
    assert lines[lines.index(warning) + 1].startswith("CLAIMED lane ")
    assert answered
    assert world.forge.body_writes == [(ADOPTED_PULL_REQUEST, ADOPTED_BODY)]


def test_adopt_warns_once_for_a_trunk_resolving_nowhere_and_still_claims_and_writes_the_line(
    world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-82, START-47"""
    real_git(world.clone, "push", "-q", "origin", "HEAD:refs/heads/renamed")
    world.forge.default_branch_name = "renamed"
    world.serve(lambda landing: replace(landing, target_branch="renamed", default_branch="renamed"))
    real_git(world.clone, "update-ref", "-d", TRUNK)
    real_git(world.clone, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")

    result = adopt(capsys)

    lines = result.stdout.splitlines()
    warnings = [line for line in lines if line.startswith("WARNING: the trunk is unread, so ")]
    assert result.status == 0
    assert len(warnings) == 1
    assert warnings[0].startswith(
        "WARNING: the trunk is unread, so every claim overlaps on its scope alone: "
        "cannot determine the trunk: "
    )
    assert lines[lines.index(warnings[0]) + 1].startswith("CLAIMED lane ")
    assert lines[lines.index(warnings[0]) + 3].startswith(
        "ahead of caller: unavailable "
        "(.aco/ahead-of-caller.toml cannot be read: cannot determine the trunk: "
    )
    assert adopted_claim(world).branch == ADOPTED_BRANCH
    assert world.forge.body_writes == [(ADOPTED_PULL_REQUEST, ADOPTED_BODY)]
