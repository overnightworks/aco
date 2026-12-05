"""`aco start` (and `aco claim --json`) beside the claims other agents hold whose branches changed
paths outside their scope: the overlap a touched path makes, and the warnings an
unread branch or trunk leaves, on real temporary git worktrees and the real
state ref. The forge is the only fake."""

import json
from pathlib import Path

import pytest
from claim_worktrees import (
    StandIn,
    Standing,
    Standpoint,
    claim,
    claimed_here,
    make_stand_in,
    serve_item,
    standing_claims,
    start,
)
from cli_fixtures import real_git, run_cli, stub_one_git_call

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py", "src/work.py", "docs/b.md", "README.md")
PEER_BRANCH = "bob/issue-55"
TRUNK = "refs/remotes/origin/main"


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    monkeypatch.setenv("LC_ALL", "C")
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def bob(*commits: str, pushed_only: bool = False, unrelated: bool = False) -> tuple[Standing, ...]:
    """Bob's claim on issue 55 over `src/widget.py`, its branch committing `commits`."""
    return (
        Standing(
            ("src/widget.py",),
            issue=55,
            branch=PEER_BRANCH,
            agent="Bob",
            commits=commits,
            pushed_only=pushed_only,
            unrelated=unrelated,
        ),
    )


def printed_lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    """What a start printed, less the worktree and branch it built."""
    return [
        line
        for line in capsys.readouterr().out.splitlines()
        if not line.startswith(("worktree: ", "branch: "))
    ]


def cost_line(capsys: pytest.CaptureFixture[str]) -> str:
    return printed_lines(capsys)[1]


@pytest.mark.parametrize(
    "peer",
    [
        pytest.param(bob("src/work.py"), id="a-local-branch"),
        pytest.param(bob("src/work.py", pushed_only=True), id="a-branch-only-on-origin"),
    ],
)
def test_a_touched_path_meets_a_claim_scope_without_a_rescope(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    peer: tuple[Standing, ...],
) -> None:
    """Spec: CLAIM-77, CLAIM-78"""
    stand_in(at_main=True, standing=peer)
    serve_item(monkeypatch, ("src/work.py",))

    status = start(monkeypatch, scope=("src/work.py",))

    assert status == 0
    assert cost_line(capsys).endswith("; overlaps issue #55 on src/work.py")


@pytest.mark.parametrize(
    ("peer", "board_config"),
    [
        pytest.param(bob("src/widget.py"), None, id="a-path-inside-its-own-scope"),
        pytest.param(
            bob("src/work.py"), 'lane_shared = ["src/work.py"]\n', id="a-lane-shared-path"
        ),
    ],
)
def test_a_touched_path_the_landing_covers_adds_no_overlap(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    peer: tuple[Standing, ...],
    board_config: str | None,
) -> None:
    """Spec: CLAIM-77"""
    stand_in(at_main=True, standing=peer, board_config=board_config)
    serve_item(monkeypatch, ("src/work.py", "docs/b.md"))

    status = start(monkeypatch, scope=("src/work.py", "docs/b.md"))

    assert status == 0
    assert cost_line(capsys).endswith("; overlaps no other open claims")


def test_the_claimants_own_branch_touched_paths_meet_a_peer_scope_in_claim_and_status(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-78"""
    standpoint = stand_in(standing=bob())
    (standpoint.directory / "src" / "widget.py").write_text("changed on the lane\n")
    real_git(standpoint.directory, "commit", "-q", "-am", "lane work")
    serve_item(monkeypatch, ("src/work.py",))

    status = claim(scope=("src/work.py",))

    assert status == 0
    assert cost_line(capsys).endswith("; overlaps issue #55 on src/widget.py")
    listing = run_cli(["status"], capsys).stdout
    assert listing.count("  overlaps issue #55 (held-0)\n") == 1
    assert listing.count("  overlaps issue #72 (") == 1


def test_a_claim_whose_branch_resolves_nowhere_overlaps_on_its_scope_alone_silently(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-79"""
    stand_in(at_main=True, standing=bob())
    serve_item(monkeypatch, ("src/work.py",))

    status = start(monkeypatch, scope=("src/work.py",))

    lines = printed_lines(capsys)
    assert status == 0
    assert "WARNING" not in "".join(lines)
    assert lines[1].endswith("; overlaps no other open claims")


def test_claim_json_lists_a_touched_peer_with_its_stored_scope(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-19, CLAIM-78"""
    stand_in(standing=bob("src/work.py"))
    serve_item(monkeypatch, ("src/work.py",))

    status = claim("--json", scope=("src/work.py",))

    assert status == 0
    assert json.loads(capsys.readouterr().out)["touches"] == [
        {
            "issue": 55,
            "lane": None,
            "claim_id": "held-0",
            "agent": "Bob",
            "scope": ["src/widget.py"],
        }
    ]


def unreadable_branch(
    monkeypatch: pytest.MonkeyPatch, standpoint: Standpoint
) -> tuple[list[list[str]], str]:
    """The diff of Bob's branch failing with a detail that holds ESC; the calls it
    answered, and the sentence the warning carries."""
    tip = real_git(standpoint.directory, "rev-parse", PEER_BRANCH).stdout.strip()
    calls = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", "-z", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken \x1b[31m",
    )
    warning = (
        "WARNING: issue #55's branch is unread, so it overlaps on its scope alone: "
        "fatal: broken \\x1b[31m"
    )
    return calls, warning


def test_an_unreadable_branch_warns_before_claimed_and_the_claim_stands(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-80, CLAIM-81"""
    standpoint = stand_in(at_main=True, standing=bob("src/work.py"))
    serve_item(monkeypatch, ("src/widget.py",))
    answered, warning = unreadable_branch(monkeypatch, standpoint)

    status = start(monkeypatch, scope=("src/widget.py",))

    lines = printed_lines(capsys)
    assert (status, lines[0], lines[1].startswith("CLAIMED issue #72: ")) == (0, warning, True)
    assert lines[2].endswith("; overlaps issue #55 on src/widget.py")
    assert answered
    assert claimed_here(standpoint).scope == ("src/widget.py",)


def test_an_unreadable_branch_warns_on_stderr_under_json_and_stdout_stays_one_object(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-81, CLM-16"""
    standpoint = stand_in(standing=bob("src/work.py"))
    serve_item(monkeypatch, ("src/widget.py",))
    _answered, warning = unreadable_branch(monkeypatch, standpoint)

    status = claim("--json", scope=("src/widget.py",))

    captured = capsys.readouterr()
    assert (status, captured.err) == (0, warning + "\n")
    assert json.loads(captured.out)["ok"] is True
    assert captured.out.count("\n") == 1


def test_a_refused_claim_reads_no_branch_and_warns_of_none(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-81"""
    standpoint = stand_in(standing=bob("src/work.py"))
    (standpoint.directory / "src" / "widget.py").write_text("edited before the claim\n")
    serve_item(monkeypatch, ("src/widget.py",))
    answered, _warning = unreadable_branch(monkeypatch, standpoint)

    status = claim(scope=("src/widget.py",))

    captured = capsys.readouterr()
    assert status == 2
    assert "WARNING" not in captured.err + captured.out
    assert answered == []


def test_an_unread_lane_shared_reading_warns_once_and_every_claim_overlaps_on_its_scope_alone(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-82"""
    standpoint = stand_in(
        at_main=True, standing=bob("src/work.py"), board_config='lane_shared = ["docs/b.md"]\n'
    )
    serve_item(monkeypatch, ("src/work.py", "src/widget.py"))
    answered = stub_one_git_call(
        monkeypatch,
        ["cat-file", "blob", f"{TRUNK}:.aco/board.toml"],
        exit_status=128,
        stderr="fatal: no trunk",
    )

    status = start(monkeypatch, scope=("src/work.py", "src/widget.py"))

    lines = printed_lines(capsys)
    assert (status, lines[0]) == (
        0,
        "WARNING: the trunk is unread, so every claim overlaps on its scope alone: fatal: no trunk",
    )
    assert lines[2].endswith("; overlaps issue #55 on src/widget.py")
    assert answered
    assert claimed_here(standpoint).scope == ("src/widget.py", "src/work.py")


def test_a_branch_sharing_no_history_with_the_trunk_prints_gits_own_detail(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-80"""
    standpoint = stand_in(at_main=True, standing=bob("README.md", unrelated=True))
    serve_item(monkeypatch, ("README.md",))
    oid = real_git(standpoint.directory, "rev-parse", PEER_BRANCH).stdout.strip()

    status = start(monkeypatch, scope=("README.md",))

    lines = printed_lines(capsys)
    assert (status, lines[0]) == (
        0,
        "WARNING: issue #55's branch is unread, so it overlaps on its scope alone: "
        f"fatal: {TRUNK}...{oid}: no merge base",
    )
    assert len(standing_claims(standpoint)) == 2


def test_a_touched_path_holding_a_display_control_prints_escaped_in_the_overlap_line(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-34"""
    standpoint = stand_in(at_main=True, standing=bob("src/a\u202eb.py"))
    real_git(standpoint.directory, "config", "core.quotePath", "false")
    serve_item(monkeypatch, ("src",))

    status = start(monkeypatch, scope=("src",))

    assert status == 0
    assert cost_line(capsys).endswith("; overlaps issue #55 on src/a\\u202eb.py, src/widget.py")


def test_a_touched_path_longer_than_forty_characters_prints_in_full_in_the_overlap_line(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-31, CLAIM-34"""
    long_path = "src/a-very-long-directory-name/with-a-long-file-name.py"
    stand_in(at_main=True, standing=bob(long_path))
    serve_item(monkeypatch, ("src",))

    status = start(monkeypatch, scope=("src",))

    assert status == 0
    assert cost_line(capsys).endswith(f"; overlaps issue #55 on {long_path}, src/widget.py")


def test_a_touched_path_with_an_ascii_control_meets_a_claim_scope(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-78"""
    controlled_path = "src/a\x1bb.py"
    peer = Standing(
        ("docs/b.md",), issue=55, branch=PEER_BRANCH, agent="Bob", commits=(controlled_path,)
    )
    stand_in(at_main=True, standing=(peer,))
    serve_item(monkeypatch, ("src",))

    status = start(monkeypatch, scope=("src",))

    assert status == 0
    assert "; overlaps issue #55 on src/a" in cost_line(capsys)
