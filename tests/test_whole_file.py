"""A file written through `whole_file` and the directories made for it are private to the user."""

import stat
from pathlib import Path

import pytest

from aco import whole_file

NAME = "answer"


def test_a_write_makes_its_directories_and_its_file_private_to_the_user(tmp_path: Path) -> None:
    directory = tmp_path / "parent" / "store"

    whole_file.write(directory, NAME, b"content")

    modes = [stat.S_IMODE(path.stat().st_mode) for path in (directory.parent, directory)]
    assert (modes, stat.S_IMODE((directory / NAME).stat().st_mode)) == ([0o700, 0o700], 0o600)


def test_a_failed_write_keeps_the_old_file_and_leaves_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole_file.write(tmp_path, NAME, b"old")

    def refuse_to_replace(source: str, destination: Path) -> None:
        raise OSError("rename refused")

    monkeypatch.setattr(whole_file.os, "replace", refuse_to_replace)
    with pytest.raises(OSError, match="rename refused"):
        whole_file.write(tmp_path, NAME, b"new")

    assert (tmp_path / NAME).read_bytes() == b"old"
    assert [
        path.name
        for path in tmp_path.iterdir()
        if path.name.startswith(whole_file.TEMPORARY_PREFIX)
    ] == []
