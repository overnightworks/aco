"""The one write of a file that readers must see whole or not at all: the content goes to a
temporary file of its directory and is renamed into place, so that a reader never sees a part of
it and a crash leaves at most a temporary file."""

import os
import tempfile
from contextlib import suppress
from pathlib import Path

TEMPORARY_PREFIX = ".incoming-"
_DIRECTORY_MODE = 0o700


def write(directory: Path, name: str, content: bytes) -> None:
    """`content` in `directory` as `name`, `directory` and its parent made when missing. The
    file is `0600` (`mkstemp` makes it so) and a file of that name already there is replaced."""
    directory.parent.mkdir(mode=_DIRECTORY_MODE, parents=True, exist_ok=True)
    directory.mkdir(mode=_DIRECTORY_MODE, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(dir=directory, prefix=TEMPORARY_PREFIX)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.replace(temporary_name, directory / name)
    except BaseException:
        with suppress(OSError):
            os.remove(temporary_name)
        raise
