"""The one fake `quality`: a script on `PATH` that stands for `quality merge`, behaving as a test
scripts it. It logs its arguments, writes the rows a test gives it, signals its parent when told
to, reacts to SIGINT by exiting or by ignoring it (every SIGINT it receives is logged), and exits
with the scripted status. Whether the door "merged" is a marker the fake forge reads, and a ready
marker says its SIGINT handler is in place and its signals are sent, so a test never races the
interpreter's start-up."""

import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from types import SimpleNamespace

import pytest

from aco import process

_READY_POLLS = 6000
_READY_POLL_SECONDS = 0.005

_SCRIPT = """#!{python}
import json, os, signal, sys
from pathlib import Path

directory = Path(os.environ["FAKE_QUALITY_DIRECTORY"])
script = json.loads((directory / "script.json").read_text())
calls_file = directory / "calls.json"
calls = json.loads(calls_file.read_text()) if calls_file.exists() else []
calls_file.write_text(json.dumps([*calls, sys.argv[1:]]))


def finish():
    sys.exit(script["exit_status"])


def on_interrupt(number, frame):
    with (directory / "interrupts.log").open("a") as log:
        log.write("SIGINT\\n")
    if script["on_interrupt"] == "exit":
        finish()


signal.signal(signal.SIGINT, on_interrupt)
if script["merges"]:
    (directory / "merged").touch()
sys.stdout.write(script["stdout"])
sys.stdout.flush()
sys.stderr.write(script["stderr"])
sys.stderr.flush()
for number in script["signal_parent"]:
    os.kill(os.getppid(), number)
(directory / "ready").touch()
while script["hang"]:
    signal.pause()
finish()
"""


class OnInterrupt(StrEnum):
    EXIT = "exit"
    IGNORE = "ignore"


@dataclass(frozen=True)
class Door:
    """What one run of `quality merge` does: the text it writes, the signals it sends its
    parent, whether it then runs until it is interrupted or killed, whether it merges (before it
    writes or hangs) and the status it exits with. A SIGINT ends it with that status (`EXIT`) or
    changes nothing."""

    stdout: str = ""
    stderr: str = ""
    exit_status: int = 0
    merges: bool = True
    signal_parent: tuple[int, ...] = ()
    hang: bool = False
    on_interrupt: OnInterrupt = OnInterrupt.EXIT
    message: str = ""


@dataclass(frozen=True)
class FakeQuality:
    """A `quality` on `PATH` that behaves as its `Door` says."""

    directory: Path
    door: Door

    def calls(self) -> list[list[str]]:
        log = self.directory / "calls.json"
        return json.loads(log.read_text()) if log.exists() else []

    def interrupts(self) -> int:
        """How many SIGINT the door received."""
        log = self.directory / "interrupts.log"
        return len(log.read_text().splitlines()) if log.exists() else 0

    @property
    def ready(self) -> bool:
        return (self.directory / "ready").exists()

    def wait_until_ready(self) -> None:
        """Return once the door has installed its SIGINT handler and sent its signals."""
        for _ in range(_READY_POLLS):
            if self.ready:
                return
            time.sleep(_READY_POLL_SECONDS)
        raise AssertionError("the fake quality never became ready")

    def cap_clock(self, interrupt_after: float, kill_after: float) -> Callable[[], float]:
        """A clock for `process.run_attached` that starts at 0, however late its first reading
        comes, and reaches the interrupt cap only once the door is ready. It passes the kill grace
        only for a door that ignores SIGINT and logged one, so a door that exits on it is never
        killed, whatever the machine's speed."""
        started = False

        def now() -> float:
            nonlocal started
            if not started or not self.ready:
                started = True
                return 0.0
            ignored_interrupt = (
                self.door.on_interrupt is OnInterrupt.IGNORE and self.interrupts() > 0
            )
            return interrupt_after + kill_after if ignored_interrupt else interrupt_after

        return now

    @property
    def merged(self) -> bool:
        return (self.directory / "merged").exists()


def install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, door: Door) -> FakeQuality:
    shims = tmp_path / "quality-bin"
    shims.mkdir()
    directory = tmp_path / "quality-world"
    directory.mkdir()
    (directory / "script.json").write_text(json.dumps(asdict(door)))
    script = shims / "quality"
    script.write_text(_SCRIPT.format(python=sys.executable))
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_QUALITY_DIRECTORY", str(directory))
    return FakeQuality(directory, door)


def run_attached_on_a_cap_clock(
    monkeypatch: pytest.MonkeyPatch, quality: FakeQuality, interrupt_after: float, kill_after: float
) -> None:
    """`process.run_attached` measures its caps on `quality.cap_clock`; the real clock stays for
    every other module."""
    clock = quality.cap_clock(interrupt_after, kill_after)
    monkeypatch.setattr(process, "time", SimpleNamespace(monotonic=clock))
