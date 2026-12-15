"""Settling standard output once a command is done (OUT-20)."""

import errno
import io
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from aco import terminal


def full_device_warning() -> str:
    full_device_error = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
    return f"WARNING: standard output failed: {full_device_error}\n"


class UnflushableStream(io.StringIO):
    """A text stream without a descriptor whose flush fails."""

    def flush(self) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


@contextmanager
def stdout_on(descriptor: int) -> Iterator[io.TextIOWrapper]:
    """Standard output writing through `descriptor`, with unflushed text in its buffer."""
    stream = io.TextIOWrapper(io.BufferedWriter(io.FileIO(descriptor, "w", closefd=False)))
    stream.write("unflushed")
    yield stream
    os.close(descriptor)


def test_a_stream_without_a_descriptor_that_fails_is_reported_and_left_alone(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", UnflushableStream())

    terminal.settle_stdout()

    assert capsys.readouterr().err == full_device_warning()


@pytest.mark.parametrize(
    ("reader_gone", "warning"),
    [
        pytest.param(True, "", id="a-closed-pipe-says-nothing"),
        pytest.param(
            False,
            full_device_warning(),
            id="a-full-device-is-reported",
        ),
    ],
)
def test_a_failed_flush_leaves_standard_output_writing_to_the_null_device(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    reader_gone: bool,
    warning: str,
) -> None:
    if reader_gone:
        read_end, descriptor = os.pipe()
        os.close(read_end)
    else:
        descriptor = os.open("/dev/full", os.O_WRONLY)

    with stdout_on(descriptor) as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        terminal.settle_stdout()
        stream.flush()

    assert capsys.readouterr().err == warning
