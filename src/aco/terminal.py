"""The one writer of the aco program's standard output and standard error. A command that
writes while it waits, or before an attached child process runs, reaches the terminal
through here; the streams are read at call time so a redirected stream is honoured."""
# ruff: noqa: T201 - the one writer of the aco program's standard output and standard error

import sys


def say(text: str = "", *, end: str = "\n") -> None:
    """Write `text` to standard output."""
    print(text, end=end, file=sys.stdout)


def warn(text: str, *, end: str = "\n") -> None:
    """Write `text` to standard error and flush it, so it shows before whatever runs next."""
    print(text, end=end, file=sys.stderr)
    sys.stderr.flush()


def note(text: str, *, as_json: bool) -> None:
    """Write `text` to standard error under `--json`, which keeps standard output to one
    document, else to standard output."""
    if as_json:
        warn(text)
    else:
        say(text)


def flush() -> None:
    """Flush both streams, before a child process writes to the same terminal."""
    sys.stdout.flush()
    sys.stderr.flush()
