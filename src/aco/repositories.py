"""The repositories aco serves: every checkout directly under the root aco's config
file names that tracks the board configuration, one per forge repository.

The root is `root = "<absolute path>"` in `$XDG_CONFIG_HOME/aco/config.toml`
(else `~/.config/aco/config.toml`). Every call to `discover` scans afresh, so a
checkout cloned or removed since the last call shows at once.
"""

import os
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import board_config, checkout, protocol, session

_GIT_DIRECTORY = ".git"
_CONFIG_FILE = Path("aco") / "config.toml"
_CONFIG_HOME_VARIABLE = "XDG_CONFIG_HOME"
_STATE_HOME_VARIABLE = "XDG_STATE_HOME"
_CACHE_HOME_VARIABLE = "XDG_CACHE_HOME"
_ROOT_KEY = "root"
_BOARD_PORT_KEY = "board_port"
_HIGHEST_PORT = 65535


class RootConfigError(protocol.ClaimError):
    """The config file does not name a usable root."""


class MissingRootConfigError(RootConfigError):
    """The config file does not exist."""


class NoRepositoriesFoundError(protocol.ClaimError):
    """Nothing under the root tracks the board configuration."""

    def __init__(self, root: Path) -> None:
        super().__init__(
            f"no repository tracking {board_config.CONFIG_PATH.as_posix()} under {root}"
        )


@dataclass(frozen=True)
class Repository:
    label: str
    """The forge repository, `owner/repo`."""
    directory: Path


@dataclass(frozen=True)
class UnavailableCheckout:
    directory: Path
    reason: str
    label: str | None = None
    """The forge repository `origin` names, `None` where that URL cannot be read."""


@dataclass(frozen=True)
class Discovery:
    root: Path
    repositories: tuple[Repository, ...]
    """One per forge repository, in label order."""
    unavailable: tuple[UnavailableCheckout, ...]
    """Direct children of the root, or the root itself, that could not be read, in path order."""


def _xdg_directory(
    environment: Mapping[str, str], variable: str, home: Path, *home_relative: str
) -> Path:
    """`$variable` when that is absolute, else `home` joined with `home_relative`."""
    base = environment.get(variable, "")
    return Path(base) if Path(base).is_absolute() else home.joinpath(*home_relative)


def state_directory(environment: Mapping[str, str], home: Path) -> Path:
    """aco's own state directory: `$XDG_STATE_HOME/aco` when that is absolute, else
    `~/.local/state/aco`. The item locks and the board token live under it."""
    return _xdg_directory(environment, _STATE_HOME_VARIABLE, home, ".local", "state") / "aco"


def cache_directory(environment: Mapping[str, str], home: Path) -> Path:
    """aco's own cache directory: `$XDG_CACHE_HOME/aco` when that is absolute, else
    `~/.cache/aco`. Whatever lives under it can be deleted without changing a result."""
    return _xdg_directory(environment, _CACHE_HOME_VARIABLE, home, ".cache") / "aco"


def run_directories(environment: Mapping[str, str], home: Path) -> tuple[Path, Path]:
    """The state directory and the cache directory a run opens its call record and its response
    store in."""
    return state_directory(environment, home), cache_directory(environment, home)


def config_path(environment: Mapping[str, str], home: Path) -> Path:
    return _xdg_directory(environment, _CONFIG_HOME_VARIABLE, home, ".config") / _CONFIG_FILE


def _config_table(path: Path) -> dict[str, object]:
    """The TOML table `path` holds; a missing file raises `FileNotFoundError`."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as error:
        raise RootConfigError(f"{path} cannot be read as UTF-8 text: {error}") from error
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise RootConfigError(f"{path} is not valid TOML: {error}") from error


def configured_root(path: Path) -> Path:
    """The root `path` names, refused by name when it names none that exists."""
    try:
        root = _config_table(path).get(_ROOT_KEY)
    except FileNotFoundError:
        raise MissingRootConfigError(
            f'{path} does not exist; create it with {_ROOT_KEY} = "<absolute path>"'
        ) from None
    if not isinstance(root, str):
        raise RootConfigError(f'{path} sets no {_ROOT_KEY} = "<absolute path>"')
    if not Path(root).is_absolute():
        raise RootConfigError(f"{path}: {_ROOT_KEY} {root} is not an absolute path")
    if not Path(root).is_dir():
        raise RootConfigError(f"{path}: {_ROOT_KEY} {root} is not a directory")
    return Path(root)


def configured_board_port(path: Path) -> int | None:
    """The port the board listens on, `board_port` in `path`; `None` when the
    file or the key is absent, refused by name when the value is no port."""
    try:
        port = _config_table(path).get(_BOARD_PORT_KEY)
    except FileNotFoundError:
        return None
    if port is None:
        return None
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= _HIGHEST_PORT:
        raise RootConfigError(
            f"{path}: {_BOARD_PORT_KEY} {port!r} is not an integer from 1 to {_HIGHEST_PORT}"
        )
    return port


def discover(root: Path) -> Discovery:
    """Every checkout directly under `root`, scanned afresh; refused when it finds none.

    The scan reads the root's own entries and opens no directory below one, and
    follows no symlink. A checkout is a direct child holding a `.git` directory,
    so the root itself, linked worktrees and submodules drop out. Among clones
    of one repository the first sorted path wins.
    """
    directories, unreadable = _checkout_directories(root)
    winners: dict[str, Repository] = {}
    unavailable = list(unreadable)
    for directory in directories:
        try:
            repository = _tracking_repository(directory)
        except (protocol.ClaimError, OSError) as error:
            unavailable.append(UnavailableCheckout(directory, str(error), _origin_label(directory)))
            continue
        if repository is not None:
            winners.setdefault(repository.label, repository)
    if not winners and not unavailable:
        raise NoRepositoriesFoundError(root)
    repositories = tuple(winners[label] for label in sorted(winners))
    return Discovery(
        root, repositories, tuple(sorted(unavailable, key=lambda entry: entry.directory))
    )


def repository_holding(discovery: Discovery, directory: Path) -> Repository | None:
    """The repository of `discovery` whose checkout holds `directory`, compared as
    resolved paths; None when `directory` is inside none, the root itself included."""
    resolved = directory.resolve()
    for repository in discovery.repositories:
        checkout_directory = repository.directory.resolve()
        if resolved == checkout_directory or checkout_directory in resolved.parents:
            return repository
    return None


def _origin_label(directory: Path) -> str | None:
    """The repository path `directory`'s `origin` URL names, read without the
    board configuration, or None when the URL cannot be read."""
    try:
        return checkout.parse_remote_location(
            checkout.remote_url("origin", directory=directory)
        ).path
    except protocol.ClaimError, OSError:
        return None


def _checkout_directories(root: Path) -> tuple[list[Path], list[UnavailableCheckout]]:
    checkouts: list[Path] = []
    unreadable: list[UnavailableCheckout] = []
    try:
        children = [
            Path(entry.path) for entry in os.scandir(root) if entry.is_dir(follow_symlinks=False)
        ]
    except OSError as error:
        return [], [_unreadable(root, error)]
    for child in children:
        try:
            if stat.S_ISDIR(os.lstat(child / _GIT_DIRECTORY).st_mode):
                checkouts.append(child)
        except FileNotFoundError:
            continue
        except OSError as error:
            unreadable.append(_unreadable(child, error))
    return sorted(checkouts), unreadable


def _unreadable(directory: Path, error: OSError) -> UnavailableCheckout:
    return UnavailableCheckout(directory, error.strerror or str(error))


def _tracking_repository(directory: Path) -> Repository | None:
    """The forge repository `directory` is a checkout of, read from its remote
    URL, or None when it does not track the board configuration."""
    if not checkout.path_is_tracked(board_config.CONFIG_PATH.as_posix(), directory=directory):
        return None
    # Looked up on the module at every call, so a replaced `run_context` (the
    # board's test forge) reaches every scan.
    context = session.run_context(None).for_directory(directory)
    # The remote URL alone names the repository: `repository_id` would ask `gh`
    # about a URL shape the GitHub pattern misses, a network call per scan.
    return Repository(context.remote_repository_id.path, directory)
