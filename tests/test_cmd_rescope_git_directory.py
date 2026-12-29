"""`aco rescope` refuses a path inside a git directory that only git's own recognition rules
see (`docs/specs/rescope.spec.md`): one an environment variable selects, or one whose layout
git or the plain layout rule takes for a git directory."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_fixtures import (
    GIT_FAILURE_INJECTIONS,
    inject_exit_128,
    real_git,
    set_agent_identity_env,
)
from fixed_answers import FixedAnswer
from rescope_fixtures import rescope_json_refusal, rescope_refusal

from aco import agent_identity

pytestmark = pytest.mark.integration


def _committed_repository(tmp_path: Path) -> Path:
    repository = tmp_path / "repo"
    repository.mkdir()
    real_git(repository, "init", "-q", "-b", "main")
    real_git(
        repository,
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@e.c",
        "commit",
        "-q",
        "-m",
        "x",
        "--allow-empty",
    )
    return repository


def _select_git_directory_and_work_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path]:
    repository = _committed_repository(tmp_path)
    work_tree = tmp_path / "plain"
    work_tree.mkdir()
    monkeypatch.setenv("GIT_DIR", str(repository / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(work_tree))
    return repository / ".git", work_tree


def _select_external_objects(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    repository = _committed_repository(tmp_path)
    external_objects = tmp_path / "objects-elsewhere"
    (repository / ".git" / "objects").rename(external_objects)
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(external_objects))
    return repository / ".git", repository


def _select_common_directory_layout(
    _monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path]:
    repository = _committed_repository(tmp_path)
    git_directory = repository / ".git"
    common_directory = tmp_path / "common"
    common_directory.mkdir()
    for name in ("objects", "refs"):
        (git_directory / name).rename(common_directory / name)
    (git_directory / "commondir").write_text("../../common\n")
    return git_directory, repository


def _select_unborn_symlinked_head(
    _monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path]:
    repository = tmp_path / "repo"
    repository.mkdir()
    real_git(repository, "init", "-q", "-b", "main")
    (repository / ".git" / "HEAD").unlink()
    (repository / ".git" / "HEAD").symlink_to("refs/heads/main")
    return repository / ".git", repository


@pytest.fixture(
    params=[
        _select_git_directory_and_work_tree,
        _select_external_objects,
        _select_common_directory_layout,
        _select_unborn_symlinked_head,
    ]
)
def _environment_selected_repository(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Path, Path]:
    """A repository only git's own recognition rules see -- no complete
    `.git` of plain files and directories sits above the work tree: `GIT_DIR`
    with `GIT_WORK_TREE`, `GIT_OBJECT_DIRECTORY` with the objects moved out of
    `.git`, a `commondir` file naming the directory holding `objects/` and
    `refs/`, or a `HEAD` symlink naming an unborn branch. Returns
    `(git_directory, work_tree)`."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    return request.param(monkeypatch, tmp_path)


def _git_directory_layout(directory: Path) -> Path:
    for name in ("objects", "refs"):
        (directory / name).mkdir(parents=True)
    (directory / "HEAD").write_text("ref: refs/heads/main\n")
    return directory


def _move_common_files_into(directory: Path, name: str) -> None:
    """Moves `objects/` and `refs/` into `directory/name`, where a `commondir`
    file naming `name` makes git look for them."""
    (directory / name).mkdir()
    for moved in ("objects", "refs"):
        (directory / moved).rename(directory / name / moved)


def _write_commondir(directory: Path, content: bytes, *, moved_into: bytes | None = None) -> None:
    if moved_into is not None:
        _move_common_files_into(directory, os.fsdecode(moved_into))
    (directory / "commondir").write_bytes(content)


def _write_head(directory: Path, content: bytes) -> None:
    (directory / "HEAD").write_bytes(content)


def _link_head_to(directory: Path, target: str) -> None:
    (directory / "HEAD").unlink()
    (directory / "HEAD").symlink_to(target)


def _link_head_to_existing_file(directory: Path) -> None:
    (directory / "elsewhere").write_text("content")
    _link_head_to(directory, str(directory / "elsewhere"))


def _make_objects_an_executable_file(directory: Path) -> None:
    (directory / "objects").rmdir()
    (directory / "objects").write_text("#!/bin/sh\n")
    (directory / "objects").chmod(0o755)


def _provide_executable_file(directory: Path) -> None:
    (directory / "executable").write_text("#!/bin/sh\n")
    (directory / "executable").chmod(0o755)


def _move_common_files_away(directory: Path) -> None:
    _move_common_files_into(directory, "c")


def _make_commondir_unreadable(directory: Path) -> None:
    _move_common_files_away(directory)
    (directory / "commondir").mkdir()


def _write_head_beside_commondir_without_local_objects(directory: Path, head: bytes) -> None:
    _write_commondir(directory, b"c", moved_into=b"c")
    _write_head(directory, head)


def _write_commondir_naming_a_symlink_loop(directory: Path) -> None:
    (directory / "loop").symlink_to("loop")
    _write_commondir(directory, b"loop")


_NON_UTF8_NAME = b"c\xff"


def _layout_row(
    arrange_layout: Callable[[Path], object],
    environment: dict[str, str],
    recognized: bool,
    *,
    id: str,
):
    return pytest.param(arrange_layout, environment, recognized, id=id)


# Each row's answer is what git 2.43 itself measured for the layout
# (`git --git-dir=D rev-parse --git-dir`); a `commondir` git dies reading
# counts as recognized, so rescope refuses it as a git directory (RESC-31).
# Where a row's layout keeps `HEAD`, `objects/` and `refs/` in the directory
# itself, the plain layout rule (`checkout.has_plain_git_directory_layout`,
# kept from before the port of git's recognition) recognizes it whatever git
# says.
_GIT_DIRECTORY_RECOGNITION_ROWS = [
    _layout_row(FixedAnswer(None), {}, True, id="head-names-a-ref"),
    _layout_row(
        lambda directory: _link_head_to(directory, "refs/heads/unborn"),
        {},
        True,
        id="head-symlink-to-a-dangling-ref",
    ),
    _layout_row(
        _link_head_to_existing_file, {}, True, id="head-symlink-to-a-non-ref-file-mains-rule"
    ),
    _layout_row(
        lambda directory: _write_head(directory, b"ref:   \trefs/x"),
        {},
        True,
        id="head-ref-after-whitespace",
    ),
    _layout_row(
        lambda directory: _write_head(directory, b"ref: other/x"),
        {},
        True,
        id="head-ref-outside-refs-mains-rule",
    ),
    _layout_row(
        lambda directory: _write_head(directory, b"0123456789abcdef0123456789abcdef01234567\n"),
        {},
        True,
        id="head-sha1-object-id",
    ),
    _layout_row(
        lambda directory: _write_head(directory, b"0123456789abcdef" * 4),
        {},
        True,
        id="head-sha256-object-id",
    ),
    _layout_row(
        lambda directory: _write_head(directory, b"garbage"),
        {},
        True,
        id="head-garbage-mains-rule",
    ),
    _layout_row(
        lambda directory: _write_head(directory, b""), {}, True, id="head-empty-mains-rule"
    ),
    _layout_row(lambda directory: (directory / "HEAD").unlink(), {}, False, id="head-missing"),
    _layout_row(_make_objects_an_executable_file, {}, True, id="objects-an-executable-file"),
    _layout_row(lambda directory: (directory / "objects").rmdir(), {}, False, id="no-objects"),
    _layout_row(lambda directory: (directory / "refs").rmdir(), {}, False, id="no-refs"),
    _layout_row(
        FixedAnswer(None), {"GIT_OBJECT_DIRECTORY": ""}, True, id="empty-objects-mains-rule"
    ),
    _layout_row(
        _provide_executable_file,
        {"GIT_OBJECT_DIRECTORY": "{directory}/executable"},
        True,
        id="object-directory-an-executable-file",
    ),
    _layout_row(FixedAnswer(None), {"GIT_COMMON_DIR": ""}, True, id="empty-common-dir-mains-rule"),
    _layout_row(_move_common_files_away, {"GIT_COMMON_DIR": ""}, False, id="empty-common-dir"),
    _layout_row(_move_common_files_away, {"GIT_OBJECT_DIRECTORY": ""}, False, id="empty-objects"),
    _layout_row(
        lambda directory: _write_commondir(directory, b"c ", moved_into=b"c "),
        {},
        True,
        id="commondir-name-with-trailing-space",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"c\r\n", moved_into=b"c"),
        {},
        True,
        id="commondir-with-crlf",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, _NON_UTF8_NAME, moved_into=_NON_UTF8_NAME),
        {},
        True,
        id="commondir-non-utf8-name",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"\n"), {}, True, id="commondir-line-break"
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"nowhere"),
        {},
        True,
        id="commondir-to-a-missing-directory-mains-rule",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"nowhere", moved_into=b"c"),
        {},
        False,
        id="commondir-to-a-missing-directory",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"", moved_into=b"c"),
        {},
        True,
        id="commondir-empty-fails-closed",
    ),
    _layout_row(
        _make_commondir_unreadable,
        {},
        True,
        id="commondir-unreadable-fails-closed",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"nowhere/below", moved_into=b"c"),
        {},
        True,
        id="commondir-below-a-missing-directory-fails-closed",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"missing/"),
        {},
        True,
        id="commondir-naming-a-missing-directory-with-a-slash-mains-rule",
    ),
    _layout_row(
        _write_commondir_naming_a_symlink_loop,
        {},
        True,
        id="commondir-naming-a-symlink-loop-mains-rule",
    ),
    _layout_row(
        lambda directory: _write_head_beside_commondir_without_local_objects(
            directory, b"ref:\vrefs/heads/main"
        ),
        {},
        False,
        id="head-ref-after-a-vertical-tab",
    ),
    _layout_row(
        lambda directory: _write_head_beside_commondir_without_local_objects(
            directory, b"ref:\frefs/heads/main"
        ),
        {},
        False,
        id="head-ref-after-a-form-feed",
    ),
    _layout_row(
        lambda directory: _write_head_beside_commondir_without_local_objects(directory, b"garbage"),
        {},
        False,
        id="head-garbage-without-local-objects",
    ),
    _layout_row(
        lambda directory: _write_commondir(directory, b"missing\0ignored", moved_into=b"c"),
        {},
        False,
        id="commondir-cut-at-a-null-byte",
    ),
]


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize(
    "failing_read",
    [
        pytest.param(
            [
                "rev-parse",
                "--path-format=absolute",
                "--show-toplevel",
                "--git-dir",
                "--git-common-dir",
            ],
            id="discovery",
        ),
        pytest.param(["rev-parse", "--verify", "--quiet", "HEAD"], id="commit"),
    ],
)
@pytest.mark.parametrize(("inject", "detail"), GIT_FAILURE_INJECTIONS)
def test_rescope_refuses_a_failed_read_in_a_checkout_gits_own_recognition_sees(
    monkeypatch: pytest.MonkeyPatch,
    _environment_selected_repository: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    failing_read: list[str],
    inject: Callable[[pytest.MonkeyPatch, list[str]], list[list[str]]],
    detail: str,
) -> None:
    """Spec: RESC-32. A checkout only git's own recognition sees -- a local
    git variable, a `commondir` file, a symlinked `HEAD` -- has no plain
    `.git` marker above it. A failed read of its discovery or its commit
    refuses with git's own text, never reads as a path outside every
    repository."""
    _, work_tree = _environment_selected_repository
    injected = inject(monkeypatch, failing_read)

    outcome = rescope_refusal(capsys, work_tree / "widget.py")

    assert injected
    assert outcome == (2, detail)


@pytest.mark.usefixtures("isolated_global_git_config")
def test_rescope_names_a_git_directory_when_a_branch_read_fails_in_an_environment_selected_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: RESC-31. A path inside the git directory refuses with `not a
    checkout: ...`, never git's own error text, even when the read after
    discovery fails."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    git_directory, _ = _select_git_directory_and_work_tree(monkeypatch, tmp_path)
    injected = inject_exit_128(monkeypatch, ["branch", "--show-current"])

    outcome = rescope_refusal(capsys, git_directory / "objects" / "widget")

    assert injected
    assert outcome == (2, f"not a checkout: {git_directory.resolve()} is a git directory")


@pytest.mark.usefixtures("isolated_global_git_config")
def test_rescope_judges_a_git_directory_the_environment_selects_when_no_git_read_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: RESC-31, RESC-32. The git-directory sentence names a refusal
    only: where every git read succeeds in a valid `GIT_DIR` with its
    `GIT_WORK_TREE`, `rescope` judges the path as it does any other."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    git_directory, _ = _select_git_directory_and_work_tree(monkeypatch, tmp_path)

    outcome = rescope_json_refusal(capsys, git_directory / "objects" / "widget")

    assert outcome == (
        2,
        "unavailable",
        "cannot determine the trunk: canonical remote 'origin' is not configured",
        "ERROR: cannot determine the trunk: canonical remote 'origin' is not configured\n",
    )


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize("rescope_directory", ["", "elsewhere"])
def test_rescope_resolves_a_relative_object_directory_from_the_directory_git_runs_in(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    rescope_directory: str,
) -> None:
    """Spec: RESC-31. A relative `GIT_OBJECT_DIRECTORY` is relative to the
    directory `git -C` runs in -- the path's -- whichever directory rescope
    runs in."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    git_directory, _ = _select_external_objects(monkeypatch, tmp_path)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / rescope_directory)
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", "../../../objects-elsewhere")

    outcome = rescope_refusal(capsys, git_directory / "refs" / "widget")

    assert outcome == (2, f"not a checkout: {git_directory.resolve()} is a git directory")


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize(
    ("arrange_layout", "environment", "recognized"), _GIT_DIRECTORY_RECOGNITION_ROWS
)
def test_rescope_names_a_directory_a_git_directory_when_git_or_plain_layout_takes_it_for_one(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    arrange_layout: Callable[[Path], None],
    environment: dict[str, str],
    recognized: bool,
) -> None:
    """Spec: RESC-31, RESC-32. A path in a directory refuses with the
    git-directory sentence when git 2.43 (setup.c `is_git_directory`) or
    the plain layout rule (`HEAD` file beside `objects/` and `refs/`) takes that
    directory for a git directory; where neither does, the path is outside
    every repository or the environment's own variable makes git's text the
    refusal."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})
    directory = _git_directory_layout(tmp_path / "git-directory")
    arrange_layout(directory)
    for name, value in environment.items():
        monkeypatch.setenv(name, value.format(directory=directory))
    sentence = f"not a checkout: {directory.resolve()} is a git directory"

    status, reason, message, _stderr = rescope_json_refusal(capsys, directory / "widget")

    assert (status, reason) == (2, "unavailable")
    assert (sentence in message) is recognized
