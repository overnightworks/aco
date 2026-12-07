"""`aco start` beside a live claim whose branch changed paths outside its scope: the
overlap such a path makes in a fresh start and in its resume, and the warning an unread
branch leaves while the start goes on. Real worktrees; the forge is the only fake."""

from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from claim_worktrees import ISSUE, StandIn, Standing, make_stand_in, serve_item
from cli_fixtures import real_git, set_agent_identity_env, stub_one_git_call

from aco import agent_identity
from aco import cli as issue_claim

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py", "src/work.py")
PEER_BRANCH = "bob/issue-55"
TRUNK = "refs/remotes/origin/main"


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    monkeypatch.setenv("LC_ALL", "C")
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def bob() -> tuple[Standing, ...]:
    """Bob's claim on issue 55 over `src/widget.py`, its branch committing `src/work.py`."""
    return (
        Standing(
            ("src/widget.py",),
            issue=55,
            branch=PEER_BRANCH,
            agent="Bob",
            commits=("src/work.py",),
        ),
    )


def start() -> int:
    return issue_claim.main(["--repo", REPOSITORY, "start", str(ISSUE)])


def test_start_names_a_touched_peer_and_its_resume_counts_the_lanes_own_commit(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-78, START-06"""
    standpoint = stand_in(branch="main", linked=False, standing=bob())
    serve_item(monkeypatch, ("src/work.py",))

    fresh_status = start()

    fresh = capsys.readouterr().out.splitlines()
    assert fresh_status == 0
    assert fresh[-1].endswith("; overlaps issue #55 on src/work.py")
    lane = (
        standpoint.directory.parent / f"{standpoint.directory.name}-worktrees" / "issue-72-claims"
    )
    (lane / "src" / "widget.py").write_text("changed on the lane\n")
    real_git(lane, "commit", "-q", "-am", "lane work")

    resumed_status = start()

    resumed = capsys.readouterr().out.splitlines()
    assert resumed_status == 0
    assert resumed[-1].endswith("; overlaps issue #55 on src/widget.py, src/work.py")


def test_start_warns_before_claimed_for_an_unread_branch_and_goes_on(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-80, CLAIM-81"""
    standpoint = stand_in(branch="main", linked=False, standing=bob())
    serve_item(monkeypatch, ("src/work.py",))
    tip = real_git(standpoint.directory, "rev-parse", PEER_BRANCH).stdout.strip()
    answered = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", "-z", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken",
    )

    status = start()

    lines = capsys.readouterr().out.splitlines()
    warning = (
        "WARNING: issue #55's branch is unread, so it overlaps on its scope alone: fatal: broken"
    )
    assert status == 0
    assert lines[lines.index(warning) + 1].startswith("CLAIMED issue #72: ")
    assert answered
