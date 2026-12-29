"""Shared test isolation.

Only isolation fixtures live here -- the autouse ones and the isolation more
than one module asks for by name -- plus `git_call_spy`, the git call counter two store
modules share; everything else stays local to its test
module. The one exception is registration: `cli_fixtures`, `github_fixtures`, `adoption_world`,
`release_cleanup_world`, `check_pull_request_fixtures`, `lane_record_runs_world`,
`claim_worktrees`, `discovery_fixtures`, `wait_fixtures`, `audit_world`, `caller_world`,
`store_fixtures` and `landing_over_gh` are loaded as pytest plugins (`pytest_plugins` below), as
is pytest's own `pytester`, which the board server's test of its fixture module runs a nested
pytest through.
`cli_fixtures` gives every test module its `bare_remote` and `worktree` fixtures,
and its autouse `_isolate_agent_identity` applies to every test;
`github_fixtures` gives every module its `github_world`, the GitHub-checkout world check, and
`frozen_today`;
`claim_worktrees` gives the real-worktree `aco start` and `aco rescope` tests their
`stand_in`, over the `trunk_files` a module names;
`adoption_world` gives every module its `world` fixture, and
`release_cleanup_world` gives the release cleanup modules their `cleanup_check`;
`check_pull_request_fixtures` gives the `aco check <pr>` tests their `check_pull_request`;
`landing_over_gh` gives the `aco land` tests their `landing` and `landing_without_runs`;
`lane_record_runs_world` gives the `aco lane-record begin` and `add` tests their world;
`discovery_fixtures` gives the modules that run aco over a configured root their
`config_file`, `root` and `here`, and every module its `fleet`; `wait_fixtures` gives the
`aco wait` and board-read tests their `frozen_wait_world`, and `caller_world` the `--caller` and
`--now-append` tests of `item new` and `item edit` their board under either storage;
`store_fixtures` gives every module `seed_item`, the state-ref checkout holding one item.
"""

from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from aco import process, store
from aco.agent_identity import ROLE_ENV

# Registers `cli_fixtures` (`bare_remote`, `worktree`, the autouse identity
# isolation), `adoption_world` (`world`) and `release_cleanup_world`
# (`cleanup_check`) for every module by name: an import
# of a fixture only to receive it as a parameter reads as unused to ruff.
pytest_plugins = [
    "cli_fixtures",
    "store_fixtures",
    "github_fixtures",
    "claim_worktrees",
    "adoption_world",
    "release_cleanup_world",
    "check_pull_request_fixtures",
    "landing_over_gh",
    "lane_record_runs_world",
    "discovery_fixtures",
    "wait_fixtures",
    "audit_world",
    "fake_gh",
    "caller_world",
    "aco_board_fixtures",
    "pytester",
]


@pytest.fixture(autouse=True)
def _start_outside_every_checkout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Every test starts in its own empty directory. A command started from the
    checkout pytest runs in reads and writes that checkout's board
    configuration, remotes and object store, so a test that needs a checkout
    builds one and stands in it."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def _start_without_a_session_role(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test inherits the role of the session it runs in: `aco mcp` stores the role
    `ACO_ROLE` names, so a test that needs one sets it itself."""
    monkeypatch.delenv(ROLE_ENV, raising=False)


@pytest.fixture
def isolated_global_git_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Real git reads an empty global configuration, never the operator's
    own: an operator's `remote.hub.url` or
    `[remote "hub"]` line would otherwise answer whether a test's checkout
    configures its canonical remote. A test that needs a global line
    writes it into the returned file."""
    global_config = tmp_path / "global.gitconfig"
    global_config.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    return global_config


@pytest.fixture(autouse=True)
def _isolate_state_and_cache_homes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """aco's state directory (item locks, the board token, the peer mailboxes), cache directory
    (the kept GitHub answers) and config directory (the root's config file) are the test's own,
    never the operator's."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_config_home"))


@pytest.fixture
def git_call_spy(monkeypatch: pytest.MonkeyPatch) -> Counter[str]:
    """Counts real git subprocess invocations by subcommand, patched at the
    `process` chokepoint both of `store`'s call shapes go through --
    `run_git` (`process.run_captured`) and `_run_git_with_input`
    (`process.run_bounded`) -- the proof that a transition's or a read's
    git-invocation count is independent of how many claims the state tree
    holds.
    """
    counts: Counter[str] = Counter()

    def record(command: list[str]) -> None:
        if command[0] == "git":
            counts[command[3]] += 1

    def spy(real: Callable[..., object]) -> Callable[..., object]:
        def wrapped(command: list[str], **kwargs: object) -> object:
            record(command)
            return real(command, **kwargs)

        return wrapped

    monkeypatch.setattr(store.process, "run_captured", spy(process.run_captured))
    monkeypatch.setattr(store.process, "run_bounded", spy(process.run_bounded))
    return counts
