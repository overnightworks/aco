"""The arrangement of the repositories aco finds under its configured root:
the config file, the root and one board checkout holding one open card."""

import itertools
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from aco_board_fixtures import board_checkout
from board_fixtures import write_repository_config
from board_forge import BoardForge, item_body
from cli_fixtures import (
    init_bare_repository,
    push_repository_trunk,
    real_git,
    set_git_identity,
    track_board_config,
)
from github_fixtures import FakeForge
from option_cards import open_option_entry

from aco import (
    board_config,
    cmd_peer,
    forge,
    forge_records,
    github,
    peer_mailbox,
    protocol,
    repositories,
)

FORGE_DOWN = "the forge is down"


def isolated_xdg_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str, *relative: str
) -> Path:
    """`relative` under a home `variable` names, a directory of this test: the run
    stays off the operator's own file, which is absent until a test writes it."""
    home = tmp_path / variable.lower()
    monkeypatch.setenv(variable, str(home))
    return home.joinpath(*relative)


def isolate_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """aco's config file, which a test writes itself."""
    return isolated_xdg_file(tmp_path, monkeypatch, "XDG_CONFIG_HOME", "aco", "config.toml")


def write_config(config_file: Path, content: str) -> None:
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(content, encoding="utf-8")


def _a_missing_config_file(config_file: Path, _tmp_path: Path) -> str:
    return f'{config_file} does not exist; create it with root = "<absolute path>"'


def _a_malformed_config_file(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, "root = ")
    return f"{config_file} is not valid TOML: "


def _a_config_file_without_a_root(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, 'directory = "/somewhere"\n')
    return f'{config_file} sets no root = "<absolute path>"'


def _a_relative_root(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, 'root = "repositories"\n')
    return f"{config_file}: root repositories is not an absolute path"


def _a_root_that_is_no_directory(config_file: Path, tmp_path: Path) -> str:
    missing = tmp_path / "no-such-root"
    write_config(config_file, f'root = "{missing}"\n')
    return f"{config_file}: root {missing} is not a directory"


# Each arranges `config_file` (and its tmp dir) with one defect and returns the refusal that
# names it.
CONFIG_DEFECTS = [
    pytest.param(_a_missing_config_file, id="no-file"),
    pytest.param(_a_malformed_config_file, id="malformed"),
    pytest.param(_a_config_file_without_a_root, id="no-root"),
    pytest.param(_a_relative_root, id="relative-root"),
    pytest.param(_a_root_that_is_no_directory, id="no-directory"),
]


def configure_root(tmp_path: Path, config_file: Path) -> Path:
    """The configured root, an existing empty directory."""
    directory = tmp_path / "root"
    directory.mkdir()
    write_config(config_file, f'root = "{directory}"\n')
    return directory


def repository_with_card(directory: Path, item: int, title: str) -> BoardForge:
    """A board checkout at `directory` holding `item`, one open option card."""
    checkout = board_checkout(directory)
    checkout.put_item(item, item_body(open_option_entry()), title=title)
    return checkout


def non_members_item(directory: Path, entry: dict[str, object]) -> BoardForge:
    """A board checkout at `directory` whose item 3, `entry` as its one line, was written by a
    non-member."""
    elsewhere = repository_with_card(directory, 2, "Elsewhere")
    elsewhere.put_item(3, item_body(entry), author_is_member=False)
    return elsewhere


def untracked_repository(directory: Path, entry: dict[str, object]) -> BoardForge:
    """A board checkout at `directory` that no configuration tracks, holding `entry` as the one
    line of its item 3."""
    stranger = board_checkout(directory)
    stranger.put_item(3, item_body(entry), title="Fremd")
    return stranger


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return isolate_config_file(tmp_path, monkeypatch)


@dataclass(frozen=True)
class BoardUnit:
    """What a started board leaves for `aco board --url`: its port and token."""

    port: int
    token: str
    token_file: Path


@pytest.fixture
def board_unit(config_file: Path, tmp_path: Path) -> BoardUnit:
    """The config file names a `board_port` beside whatever else a test writes
    to it, and the token file exists, both in this test's own homes."""
    unit = BoardUnit(8765, "t" * 43, tmp_path / "state" / "aco" / "board-token")
    unit.token_file.parent.mkdir(parents=True)
    unit.token_file.write_text(unit.token, encoding="utf-8")
    config_file.parent.mkdir(parents=True, exist_ok=True)
    with config_file.open("a", encoding="utf-8") as handle:
        handle.write(f"board_port = {unit.port}\n")
    return unit


@pytest.fixture
def root(tmp_path: Path, config_file: Path) -> Path:
    return configure_root(tmp_path, config_file)


@pytest.fixture
def here(root: Path) -> BoardForge:
    return repository_with_card(root / "here", 1, "Here")


def discovered_checkout(
    directory: Path, remote_url: str, bare_remote: Path, board_config: str
) -> Path:
    """A real checkout at `directory` whose `origin` is `remote_url`, routed to
    `bare_remote` for transport, tracking `board_config` with its trunk pushed,
    so a scan under the root finds it as the repository `remote_url` names."""
    directory.mkdir(parents=True)
    real_git(directory, "init", "-q", "-b", "main")
    real_git(directory, "config", f"url.{bare_remote}.insteadOf", remote_url)
    real_git(directory, "remote", "add", "origin", remote_url)
    track_board_config(directory, board_config)
    push_repository_trunk(directory, "origin")
    return directory


def unreadable_checkout(directory: Path, remote_url: str) -> Path:
    """A checkout at `directory` whose `origin` is `remote_url` and whose tracked
    board configuration holds an unknown key, so a scan lists it as unavailable."""
    directory.mkdir(parents=True)
    real_git(directory, "init", "--quiet")
    real_git(directory, "remote", "add", "origin", remote_url)
    write_repository_config(directory, 'unknown_key = "x"\n')
    real_git(directory, "add", board_config.CONFIG_PATH.as_posix())
    return directory


@dataclass
class Fleet:
    """The repositories under the configured root, each a real checkout with its own
    bare remote and the fake forge that answers for it."""

    root: Path
    bare_parent: Path
    forges: dict[str, FakeForge] = field(default_factory=dict)

    def add(self, name: str, fake: FakeForge, board_config: str = "") -> Path:
        self.forges[f"example/{name}"] = fake
        return discovered_checkout(
            self.root / name,
            f"https://github.com/example/{name}",
            init_bare_repository(self.bare_parent / f"{name}.git"),
            board_config,
        )

    def refs(self) -> list[str]:
        return [
            real_git(directory, "for-each-ref").stdout
            for directory in (*self.root.iterdir(), *self.bare_parent.iterdir())
            if directory.is_dir()
        ]

    def aco_files(self) -> list[Path]:
        """Every file aco keeps inside the checkouts' git directories."""
        return sorted(path for path in self.root.glob("*/.git/aco/**/*") if path.is_file())


@pytest.fixture
def fleet(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fleet:
    set_git_identity(monkeypatch)
    bare_parent = tmp_path / "remotes"
    bare_parent.mkdir()
    world = Fleet(root, bare_parent)

    def forge_of(repository: forge.RepositoryId) -> FakeForge:
        return world.forges[repository.path]

    monkeypatch.setattr(github, "GitHubForge", forge_of)
    return world


@dataclass
class DownForge(FakeForge):
    """A forge whose open listing is refused with `FORGE_DOWN`."""

    def list_open_board_issues(self) -> tuple[forge_records.Issue, ...]:
        raise protocol.ClaimError(FORGE_DOWN)


ALPHA = "example/alpha"
BETA = "example/beta"
PEER_SENT_AT = datetime(2026, 12, 7, 9, 30, 15, tzinfo=UTC)


@dataclass(frozen=True)
class Heads:
    """The main checkouts of two repositories under the configured root."""

    alpha: Path
    beta: Path


@pytest.fixture
def heads(fleet: Fleet) -> Heads:
    return Heads(fleet.add("alpha", FakeForge()), fleet.add("beta", FakeForge()))


@pytest.fixture
def peer_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every message `aco peer send` makes is sent a millisecond after the one before, with the
    same token: its id is known and sorts after theirs."""
    milliseconds = itertools.count()
    monkeypatch.setattr(
        cmd_peer, "clock", lambda: PEER_SENT_AT + timedelta(milliseconds=next(milliseconds))
    )
    monkeypatch.setattr(cmd_peer, "random_token", lambda: "0a1b2c3d")


def peer_message(
    address: str, body: str = "hello", *, sender: str = "probe-agy", token: str = "0a1b2c3d"
) -> peer_mailbox.Message:
    return peer_mailbox.Message(
        peer_mailbox.message_id(PEER_SENT_AT, token), sender, address, PEER_SENT_AT, body
    )


def peer_mailbox_of(address: str) -> Path:
    """The directory of `address`'s mailbox under this test's state directory."""
    return peer_mailbox.mailbox_directory(
        repositories.state_directory(os.environ, Path.home()), address
    )


def deliver_peer_message(message: peer_mailbox.Message) -> Path:
    """`message` in its address's mailbox, the way a sender leaves it; the mailbox's directory
    is returned."""
    peer_mailbox.deliver(repositories.state_directory(os.environ, Path.home()), message)
    return peer_mailbox_of(message.to)


def arriving_peer_message(
    address: str, *, token: str = "0a1b2c3d", sender: str = "probe-agy"
) -> tuple[peer_mailbox.Message, Callable[[], None]]:
    """A message for `address` and the change that puts it into its mailbox."""
    message = peer_message(address, token=token, sender=sender)

    def arrive() -> None:
        deliver_peer_message(message)

    return message, arrive
