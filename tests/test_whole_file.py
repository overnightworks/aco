"""A file written through `whole_file` and the directories made for it are private to the user."""

import stat
from pathlib import Path

from aco import whole_file

NAME = "answer"


def test_a_write_makes_its_directories_and_its_file_private_to_the_user(tmp_path: Path) -> None:
    directory = tmp_path / "parent" / "store"

    whole_file.write(directory, NAME, b"content")

    modes = [stat.S_IMODE(path.stat().st_mode) for path in (directory.parent, directory)]
    assert (modes, stat.S_IMODE((directory / NAME).stat().st_mode)) == ([0o700, 0o700], 0o600)
