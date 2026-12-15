"""The one writer of the aco program's standard output and standard error. A command that
writes while it waits, or before an attached child process runs, reaches the terminal
through here; the streams are read at call time so a redirected stream is honoured."""
# ruff: noqa: T201 - the one writer of the aco program's standard output and standard error

import io
import os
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


def settle_stdout() -> None:
    """Flush standard output once the command is done; a failed flush leaves the command's
    exit status as it is, says so on standard error unless the reader closed the pipe, and
    abandons the stream so the interpreter's flush at exit has nothing left to fail on."""
    if sys.stdout is None:
        return
    try:
        sys.stdout.flush()
    except BrokenPipeError:
        pass
    except OSError as error:
        warn(f"WARNING: standard output failed: {error}")
    else:
        return
    abandon_stdout()


def require_stdout() -> None:
    """Refuse when standard output is closed, where `print` drops its text without a word."""
    if sys.stdout is None:
        raise OSError("standard output is closed")


def abandon_stdout() -> None:
    """Point standard output at the null device, so that a stream that failed leaves nothing
    for the interpreter's own flush at exit to fail on and change the exit status."""
    try:
        descriptor = sys.stdout.fileno()
    except AttributeError, io.UnsupportedOperation:
        return
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, descriptor)
    finally:
        os.close(devnull)
