"""`aco start` through the real CLI: the lane branch tracks its own remote branch (START-31), and a
collision at the computed branch or path refuses (START-08..10, 13, 15)."""

from collections.abc import Callable
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, board_issue, complete_contract, write_repository_config
from cli_fixtures import (
    push_repository_trunk,
    real_git,
    real_repository_with_bare_remote,
    set_agent_identity_env,
)
from fixed_answers import FixedAnswer
from github_fixtures import FakeForge, serve_forge
from store_fixtures import refuse_every_state_write

from aco import agent_identity, board_config, checkout, forge, store
from aco import cli as issue_claim

pytestmark = pytest.mark.integration


_BRANCH = "codex/issue-314-fresh-slug-title"


def _start_scenario(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    """A real repository over a bare `origin` with a bootstrapped state ref
    and item #314 open on a fake forge; returns the repository and its remote."""
    repo, remote = real_repository_with_bare_remote(tmp_path)
    (repo / "base.txt").write_text("base\n")
    write_repository_config(repo)
    real_git(repo, "add", "base.txt", board_config.CONFIG_PATH.as_posix())
    real_git(repo, "commit", "-q", "-m", "initial")
    push_repository_trunk(repo, "origin")
    store.bootstrap(worktree=repo, remote=str(remote))
    item = board_issue(314, "Fresh Slug Title", complete_contract("Build it.", scope=["src/x.py"]))
    client = FakeForge(board_issues=(item,))
    client.issue_references[314] = forge.ItemReference(forge.ItemState.OPEN, item.title, item.body)
    serve_forge(monkeypatch, client)
    monkeypatch.setattr(checkout, "remote_url", FixedAnswer(f"git@github.com:{REPOSITORY}.git"))
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    monkeypatch.chdir(repo)
    return repo, remote


def _start() -> int:
    return issue_claim.main(["--repo", REPOSITORY, "start", "314"])


def _lane_config(repo: Path, key: str) -> str:
    return real_git(repo, "config", "--get", f"branch.{_BRANCH}.{key}").stdout.strip()


def _lane_worktree(repo: Path) -> Path:
    return repo.parent / f"{repo.name}-worktrees" / "issue-314-fresh-slug-title"


def test_start_leaves_the_lane_tracking_its_own_branch_so_a_bare_push_publishes_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """START-31: a fresh lane branch tracks its own remote branch, so a bare push publishes it."""
    repo, remote = _start_scenario(monkeypatch, tmp_path)
    trunk_before = real_git(remote, "rev-parse", "refs/heads/main").stdout

    assert _start() == 0

    lane = _lane_worktree(repo)
    assert _lane_config(repo, "remote") == "origin"
    assert _lane_config(repo, "merge") == f"refs/heads/{_BRANCH}"
    (lane / "lane.txt").write_text("lane\n")
    real_git(lane, "add", "lane.txt")
    real_git(lane, "commit", "-q", "-m", "lane work")
    real_git(lane, "push")
    assert (
        real_git(remote, "rev-parse", f"refs/heads/{_BRANCH}").stdout
        == real_git(lane, "rev-parse", "HEAD").stdout
    )
    assert real_git(remote, "rev-parse", "refs/heads/main").stdout == trunk_before


def test_start_rebuilding_a_gone_worktree_leaves_the_same_upstream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """START-31: a rebuilt lane branch tracks its own remote branch too."""
    repo, _remote = _start_scenario(monkeypatch, tmp_path)
    assert _start() == 0
    real_git(repo, "worktree", "remove", str(_lane_worktree(repo)))
    real_git(repo, "branch", "-D", _BRANCH)

    assert _start() == 0

    assert _lane_worktree(repo).is_dir()
    assert _lane_config(repo, "remote") == "origin"
    assert _lane_config(repo, "merge") == f"refs/heads/{_BRANCH}"


def test_a_refusal_after_the_build_removes_the_lane_while_the_main_checkout_stands_behind_the_trunk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, remote = _start_scenario(monkeypatch, tmp_path)
    other = tmp_path / "other"
    real_git(tmp_path, "clone", "-q", str(remote), str(other))
    real_git(other, "config", "user.name", "Test")
    real_git(other, "config", "user.email", "test@example.com")
    real_git(other, "commit", "-q", "--allow-empty", "-m", "the trunk moves on")
    real_git(other, "push", "-q", "origin", "HEAD:main")

    refuse_every_state_write(monkeypatch)

    assert _start() == 2

    assert (
        capsys.readouterr()
        .err.rstrip()
        .endswith(
            f"removed worktree {_lane_worktree(repo)} and branch '{_BRANCH}' this start created"
        )
    )
    assert not _lane_worktree(repo).exists()
    assert _BRANCH not in real_git(repo, "branch", "--list").stdout


_REPAIR = "remove it, or pass --slug to choose a different worktree"


def _branch_taken_elsewhere(repo: Path, tmp_path: Path) -> str:
    real_git(repo, "branch", _BRANCH)
    return f"branch '{_BRANCH}' already exists and is not this item's worktree; {_REPAIR}"


def _worktree_on_another_branch(repo: Path, tmp_path: Path) -> str:
    lane = _lane_worktree(repo)
    lane.parent.mkdir(parents=True)
    real_git(repo, "worktree", "add", "-q", str(lane), "-b", "codex/other-branch")
    return f"worktree {lane} exists on branch 'codex/other-branch', not '{_BRANCH}'; {_REPAIR}"


def _dirty_worktree(repo: Path, tmp_path: Path) -> str:
    lane = _lane_worktree(repo)
    lane.parent.mkdir(parents=True)
    real_git(repo, "worktree", "add", "-q", str(lane), "-b", _BRANCH)
    (lane / "scratch.txt").write_text("uncommitted\n")
    return f"worktree {lane} is dirty: scratch.txt; commit or clean it before resuming"


def _worktree_of_another_repository(repo: Path, tmp_path: Path) -> str:
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    real_git(foreign, "init", "-q", "-b", "main")
    real_git(foreign, "config", "user.name", "Test")
    real_git(foreign, "config", "user.email", "test@example.com")
    real_git(foreign, "commit", "-q", "--allow-empty", "-m", "initial")
    lane = _lane_worktree(repo)
    lane.parent.mkdir(parents=True)
    real_git(foreign, "worktree", "add", "-q", str(lane), "-b", _BRANCH)
    return f"worktree {lane} belongs to a different repository; {_REPAIR}"


def _directory_inside_a_foreign_root(repo: Path, tmp_path: Path) -> str:
    lane = _lane_worktree(repo)
    lane.mkdir(parents=True)
    real_git(lane.parent, "init", "-q", "-b", "main")
    return (
        f"worktree {lane} is not a checkout root by itself (its own toplevel is "
        f"{lane.parent}); {_REPAIR}"
    )


def _this_repositorys_own_main_checkout(repo: Path, tmp_path: Path) -> str:
    lane = _lane_worktree(repo)
    lane.parent.mkdir(parents=True)
    lane.symlink_to(repo)
    return f"worktree {lane} is a repository's own main checkout, not a linked worktree; {_REPAIR}"


def _plain_directory(repo: Path, tmp_path: Path) -> str:
    _lane_worktree(repo).mkdir(parents=True)
    return "path exists and is not a worktree of this repository"


def _plain_directory_with_content(repo: Path, tmp_path: Path) -> str:
    _lane_worktree(repo).mkdir(parents=True)
    (_lane_worktree(repo) / "keep.txt").write_text("not a worktree\n")
    return "path exists and is not a worktree of this repository"


@pytest.mark.parametrize(
    "collide",
    [
        pytest.param(_branch_taken_elsewhere, id="branch-taken-elsewhere"),
        pytest.param(_worktree_on_another_branch, id="worktree-on-another-branch"),
        pytest.param(_dirty_worktree, id="dirty-worktree"),
        pytest.param(_worktree_of_another_repository, id="worktree-of-another-repository"),
        pytest.param(_directory_inside_a_foreign_root, id="directory-inside-a-foreign-root"),
        pytest.param(_this_repositorys_own_main_checkout, id="this-repositorys-own-main-checkout"),
        pytest.param(_plain_directory, id="empty-directory-at-the-path"),
        pytest.param(_plain_directory_with_content, id="non-empty-directory-at-the-path"),
    ],
)
def test_start_refuses_a_collision_at_the_computed_branch_or_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    collide: Callable[[Path, Path], str],
) -> None:
    """START-08, START-09, START-10, START-13, START-15: each collision refuses with its
    sentence on stderr and exit 2, printing nothing on stdout."""
    repo, _remote = _start_scenario(monkeypatch, tmp_path)
    refusal = collide(repo, tmp_path)

    status = _start()

    captured = capsys.readouterr()
    assert (status, captured.out, captured.err) == (2, "", f"ERROR: {refusal}\n")
