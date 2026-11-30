"""A file written through `whole_file` is seen whole or not at all, and is private to its user."""

import os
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


def test_a_write_replaces_the_file_of_that_name_whole(tmp_path: Path) -> None:
    whole_file.write(tmp_path, NAME, b"a longer first content")

    whole_file.write(tmp_path, NAME, b"second")

    assert [path.name for path in tmp_path.iterdir()] == [NAME]
    assert (tmp_path / NAME).read_bytes() == b"second"


def test_a_failed_write_keeps_the_old_file_and_leaves_no_temporary_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    whole_file.write(tmp_path, NAME, b"first")

    def fail_replace(*_arguments: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)

    with pytest.raises(OSError, match="simulated replace failure"):
        whole_file.write(tmp_path, NAME, b"second")

    assert [path.name for path in tmp_path.iterdir()] == [NAME]
    assert (tmp_path / NAME).read_bytes() == b"first"
