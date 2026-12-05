"""Repository discovery over temporary directories and real git checkouts."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from aco_board_fixtures import board_checkout
from board_fixtures import write_repository_config
from cli_fixtures import real_git
from store_fixtures import path_without_gh

from aco import repositories

_REMOTE = "https://github.com/owner/project"

pytestmark = pytest.mark.usefixtures("isolated_global_git_config")


def _labels(discovery: repositories.Discovery) -> list[str]:
    return [repository.label for repository in discovery.repositories]


def _directories(discovery: repositories.Discovery) -> list[Path]:
    return [repository.directory for repository in discovery.repositories]


def _checkout_without_board_configuration(directory: Path) -> None:
    directory.mkdir(parents=True)
    real_git(directory, "init", "--quiet")
    real_git(directory, "remote", "add", "origin", "https://github.com/owner/plain")


def _tracked_checkout(directory: Path, *, remote: str | None, board_toml: str = "") -> None:
    directory.mkdir(parents=True)
    real_git(directory, "init", "--quiet")
    if remote is not None:
        real_git(directory, "remote", "add", "origin", remote)
    write_repository_config(directory, board_toml)
    real_git(directory, "add", ".aco/board.toml")


def _git_directory_only(directory: Path) -> None:
    (directory / ".git").mkdir(parents=True)


def _without_remote(directory: Path) -> None:
    _tracked_checkout(directory, remote=None)


def _with_non_github_remote(directory: Path) -> None:
    _tracked_checkout(directory, remote="https://gitlab.com/owner/repo")


def _with_malformed_board_configuration(directory: Path) -> None:
    _tracked_checkout(directory, remote="https://github.com/owner/repo", board_toml="= nope")


def _with_unknown_board_key(directory: Path) -> None:
    _tracked_checkout(
        directory, remote="https://github.com/owner/repo", board_toml='unknown_key = "x"\n'
    )


def _untracked_board_configuration(directory: Path) -> None:
    _checkout_without_board_configuration(directory)
    board_file = directory / ".aco" / "board.toml"
    board_file.parent.mkdir()
    board_file.write_text("", encoding="utf-8")


def test_a_checkout_tracking_the_board_configuration_is_found_under_its_forge_name(
    tmp_path: Path,
) -> None:
    found = board_checkout(tmp_path / "project")

    discovery = repositories.discover(tmp_path)

    assert discovery.root == tmp_path
    assert _labels(discovery) == [str(found.repository)]
    assert _directories(discovery) == [found.directory]
    assert discovery.unavailable == ()


@pytest.mark.parametrize(
    "arrange",
    [_checkout_without_board_configuration, _untracked_board_configuration],
    ids=["no-board-file", "untracked-board-file"],
)
def test_a_checkout_not_tracking_the_board_configuration_is_not_found(
    tmp_path: Path, arrange: Callable[[Path], None]
) -> None:
    """ABRD-111."""
    kept = board_checkout(tmp_path / "kept")
    arrange(tmp_path / "other")

    discovery = repositories.discover(tmp_path)

    assert _labels(discovery) == [str(kept.repository)]


def test_a_linked_worktree_is_not_found_beside_its_checkout(tmp_path: Path) -> None:
    """ABRD-111."""
    main = board_checkout(tmp_path / "main")
    real_git(main.directory, "worktree", "add", "--quiet", str(tmp_path / "linked"))

    discovery = repositories.discover(tmp_path)

    assert _directories(discovery) == [main.directory]


def test_a_submodule_is_not_found_beside_the_checkout_that_holds_it(tmp_path: Path) -> None:
    """ABRD-111."""
    source = board_checkout(tmp_path / "source")
    real_git(source.directory, "commit", "-q", "--allow-empty", "-m", "second")
    root = tmp_path / "root"
    root.mkdir()
    real_git(root, "init", "--quiet")
    kept = board_checkout(root / "kept")
    real_git(
        root,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "--quiet",
        str(source.directory),
        "held",
    )

    discovery = repositories.discover(root)

    assert _directories(discovery) == [kept.directory]


def test_a_symlinked_directory_and_a_clone_inside_a_checkout_are_not_found(tmp_path: Path) -> None:
    """ABRD-111."""
    outside = tmp_path / "outside"
    board_checkout(outside / "linked-to")
    root = tmp_path / "root"
    root.mkdir()
    (root / "alias").symlink_to(outside / "linked-to", target_is_directory=True)
    kept = board_checkout(root / "kept")
    nested = kept.directory / "vendor" / "nested"
    board_checkout(nested)

    discovery = repositories.discover(root)

    assert _directories(discovery) == [kept.directory]


def test_among_clones_of_one_repository_the_first_sorted_path_wins(tmp_path: Path) -> None:
    """ABRD-14."""
    _tracked_checkout(tmp_path / "project-b", remote=_REMOTE)
    _tracked_checkout(tmp_path / "project-a", remote=_REMOTE)

    discovery = repositories.discover(tmp_path)

    assert _directories(discovery) == [tmp_path / "project-a"]


def test_a_clone_below_a_folder_of_the_root_is_never_taken(tmp_path: Path) -> None:
    """ABRD-111."""
    _tracked_checkout(tmp_path / "tmp" / "project" / "1", remote=_REMOTE)
    _tracked_checkout(tmp_path / "zz-project", remote=_REMOTE)

    discovery = repositories.discover(tmp_path)

    assert _directories(discovery) == [tmp_path / "zz-project"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every directory")
def test_an_unreadable_directory_below_a_folder_of_the_root_is_never_listed(
    tmp_path: Path,
) -> None:
    """ABRD-111."""
    kept = board_checkout(tmp_path / "kept")
    closed = tmp_path / "tmp" / "deep" / "closed"
    closed.mkdir(parents=True)
    closed.chmod(0)
    try:
        discovery = repositories.discover(tmp_path)
    finally:
        closed.chmod(0o700)

    assert _directories(discovery) == [kept.directory]
    assert discovery.unavailable == ()


def test_the_root_is_no_checkout_even_when_it_holds_a_git_directory(tmp_path: Path) -> None:
    _git_directory_only(tmp_path)

    with pytest.raises(repositories.NoRepositoriesFoundError, match=str(tmp_path)):
        repositories.discover(tmp_path)


def test_repositories_are_listed_in_label_order_not_path_order(tmp_path: Path) -> None:
    _tracked_checkout(tmp_path / "a", remote="https://github.com/owner/zebra")
    _tracked_checkout(tmp_path / "b", remote="https://github.com/owner/apple")

    discovery = repositories.discover(tmp_path)

    assert _labels(discovery) == ["owner/apple", "owner/zebra"]


@pytest.mark.parametrize(
    "arrange",
    [
        _git_directory_only,
        _without_remote,
        _with_non_github_remote,
        _with_malformed_board_configuration,
    ],
    ids=["git-directory-only", "no-remote", "non-github-remote", "malformed-board-file"],
)
def test_a_checkout_that_cannot_be_read_is_unavailable_with_its_path(
    tmp_path: Path, arrange: Callable[[Path], None]
) -> None:
    kept = board_checkout(tmp_path / "kept")
    broken = tmp_path / "broken"
    arrange(broken)

    discovery = repositories.discover(tmp_path)

    assert _directories(discovery) == [kept.directory]
    [unavailable] = discovery.unavailable
    assert unavailable.directory == broken
    assert unavailable.reason


@pytest.mark.parametrize(
    ("arrange", "label"),
    [
        pytest.param(_with_malformed_board_configuration, "owner/repo", id="malformed-board-file"),
        pytest.param(_with_unknown_board_key, "owner/repo", id="unknown-board-key"),
        pytest.param(_with_non_github_remote, "owner/repo", id="non-github-remote"),
        pytest.param(_without_remote, None, id="no-remote"),
        pytest.param(_git_directory_only, None, id="git-directory-only"),
    ],
)
def test_an_unavailable_checkout_knows_its_label_where_its_origin_url_can_be_read(
    tmp_path: Path, arrange: Callable[[Path], None], label: str | None
) -> None:
    arrange(tmp_path / "broken")

    [unavailable] = repositories.discover(tmp_path).unavailable

    assert unavailable.label == label


def test_a_state_ref_checkout_is_found_under_its_remote_path_on_any_host(tmp_path: Path) -> None:
    _tracked_checkout(
        tmp_path / "project",
        remote="https://gitlab.com/owner/repo",
        board_toml='storage = "state-ref"\n',
    )

    discovery = repositories.discover(tmp_path)

    assert _labels(discovery) == ["owner/repo"]


def test_a_remote_url_the_github_pattern_misses_is_read_without_asking_gh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", path_without_gh(tmp_path))
    _tracked_checkout(
        tmp_path / "root" / "project", remote="ssh://git@github.com:22/owner/repo.git"
    )

    discovery = repositories.discover(tmp_path / "root")

    assert _labels(discovery) == ["owner/repo"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every directory")
def test_a_direct_child_that_cannot_be_opened_is_unavailable_with_its_path(tmp_path: Path) -> None:
    """ABRD-110."""
    kept = board_checkout(tmp_path / "kept")
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0)
    try:
        discovery = repositories.discover(tmp_path)
    finally:
        closed.chmod(0o700)

    assert _directories(discovery) == [kept.directory]
    assert [entry.directory for entry in discovery.unavailable] == [closed]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every directory")
def test_a_root_that_cannot_be_listed_is_unavailable_with_its_path(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    board_checkout(root / "kept")
    root.chmod(0)
    try:
        discovery = repositories.discover(root)
    finally:
        root.chmod(0o700)

    assert [entry.directory for entry in discovery.unavailable] == [root]


def test_a_root_holding_no_checkout_is_refused_by_name(tmp_path: Path) -> None:
    with pytest.raises(repositories.NoRepositoriesFoundError, match=str(tmp_path)):
        repositories.discover(tmp_path)


def test_a_root_holding_only_an_unreadable_checkout_is_not_refused(tmp_path: Path) -> None:
    (tmp_path / "broken" / ".git").mkdir(parents=True)

    discovery = repositories.discover(tmp_path)

    assert discovery.repositories == ()
    assert [entry.directory for entry in discovery.unavailable] == [tmp_path / "broken"]


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({"XDG_CONFIG_HOME": "/xdg"}, Path("/xdg/aco/config.toml"), id="absolute-xdg"),
        pytest.param(
            {"XDG_CONFIG_HOME": "relative"},
            Path("/home/me/.config/aco/config.toml"),
            id="relative-xdg",
        ),
        pytest.param({}, Path("/home/me/.config/aco/config.toml"), id="no-xdg"),
    ],
)
def test_the_config_file_is_under_an_absolute_xdg_config_home_else_under_home(
    environment: dict[str, str], expected: Path
) -> None:
    assert repositories.config_path(environment, Path("/home/me")) == expected


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({"XDG_STATE_HOME": "/xdg"}, Path("/xdg/aco"), id="absolute-xdg"),
        pytest.param(
            {"XDG_STATE_HOME": "relative"}, Path("/home/me/.local/state/aco"), id="relative-xdg"
        ),
        pytest.param({}, Path("/home/me/.local/state/aco"), id="no-xdg"),
    ],
)
def test_the_state_directory_is_under_an_absolute_xdg_state_home_else_under_home(
    environment: dict[str, str], expected: Path
) -> None:
    assert repositories.state_directory(environment, Path("/home/me")) == expected


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({"XDG_CACHE_HOME": "/xdg"}, Path("/xdg/aco"), id="absolute-xdg"),
        pytest.param(
            {"XDG_CACHE_HOME": "relative"}, Path("/home/me/.cache/aco"), id="relative-xdg"
        ),
        pytest.param({}, Path("/home/me/.cache/aco"), id="no-xdg"),
    ],
)
def test_the_cache_directory_is_under_an_absolute_xdg_cache_home_else_under_home(
    environment: dict[str, str], expected: Path
) -> None:
    assert repositories.cache_directory(environment, Path("/home/me")) == expected


def test_a_config_file_names_its_root(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text(f'root = "{tmp_path}"\n', encoding="utf-8")

    assert repositories.configured_root(config) == tmp_path


def _unreadable_config(config: Path) -> None:
    config.write_bytes(b'root = "\xff\xfe"\n')


def _config_that_is_a_directory(config: Path) -> None:
    config.mkdir()


@pytest.mark.parametrize(
    "arrange",
    [_unreadable_config, _config_that_is_a_directory],
    ids=["not-utf-8", "directory"],
)
def test_a_config_file_that_cannot_be_read_is_refused_by_name(
    tmp_path: Path, arrange: Callable[[Path], None]
) -> None:
    """ABRD-108."""
    config = tmp_path / "config.toml"
    arrange(config)

    with pytest.raises(repositories.RootConfigError, match=str(config)):
        repositories.configured_root(config)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("board_port = 8765\n", 8765, id="set"),
        pytest.param("board_port = 65535\n", 65535, id="highest-port"),
        pytest.param('root = "/x"\n', None, id="key-absent"),
    ],
)
def test_a_config_file_names_its_board_port(
    tmp_path: Path, text: str, expected: int | None
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(text, encoding="utf-8")

    assert repositories.configured_board_port(config) == expected


def test_a_missing_config_file_names_no_board_port(tmp_path: Path) -> None:
    assert repositories.configured_board_port(tmp_path / "config.toml") is None


@pytest.mark.parametrize(
    "value",
    ["0", "65536", "-1", '"8765"', "true", "8765.0"],
)
def test_a_board_port_that_is_no_port_is_refused_naming_the_key(tmp_path: Path, value: str) -> None:
    """Spec: ABRD-190"""
    config = tmp_path / "config.toml"
    config.write_text(f"board_port = {value}\n", encoding="utf-8")

    with pytest.raises(repositories.RootConfigError, match=f"{config}: board_port .* 1 to 65535"):
        repositories.configured_board_port(config)


def test_a_config_file_that_is_not_toml_is_refused_when_reading_the_board_port(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config.toml"
    config.write_text("board_port = = 1\n", encoding="utf-8")

    with pytest.raises(repositories.RootConfigError, match="is not valid TOML"):
        repositories.configured_board_port(config)
