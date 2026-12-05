"""`process.run_attached`: a command that writes to this process's own streams, which forwards at
most one SIGINT to it however many signals reach this process, and which the cap interrupts and
then kills with its whole group. Each case runs the fake `quality`, which reports the SIGINT it
received."""

import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from fake_quality import Door, OnInterrupt, install, run_attached_on_a_cap_clock

from aco import process

pytestmark = pytest.mark.integration


COMMAND = ["quality", "merge", "example/repository#12", "--head", "a" * 40]
NEVER = 120.0
INTERRUPT_AFTER = 0.8
KILL_AFTER = 0.4
KILLED = -signal.SIGKILL
HANGING = {"hang": True, "on_interrupt": OnInterrupt.IGNORE}


@dataclass(frozen=True)
class AttachedCase:
    """A door, the cap it runs under and what comes of it: the result and the SIGINT it saw."""

    door: Door
    result: process.AttachedResult
    interrupts: int
    interrupt_after: float = NEVER
    kill_after: float = NEVER


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            AttachedCase(Door(exit_status=3), process.AttachedResult(3, False, False), 0),
            id="a-status-comes-back-untouched",
        ),
        pytest.param(
            AttachedCase(
                Door(**HANGING, signal_parent=(signal.SIGINT, signal.SIGTERM)),
                process.AttachedResult(KILLED, True, True),
                1,
                INTERRUPT_AFTER,
                KILL_AFTER,
            ),
            id="two-signals-forward-one-sigint-and-the-cap-adds-none",
        ),
        pytest.param(
            AttachedCase(
                Door(**HANGING),
                process.AttachedResult(KILLED, False, True),
                1,
                INTERRUPT_AFTER,
                KILL_AFTER,
            ),
            id="the-cap-interrupts-once-and-kills-the-group-a-grace-later",
        ),
        pytest.param(
            AttachedCase(
                Door(hang=True, exit_status=2),
                process.AttachedResult(2, False, False),
                1,
                INTERRUPT_AFTER,
                KILL_AFTER,
            ),
            id="a-door-that-ends-on-the-cap-sigint-is-not-killed",
        ),
        pytest.param(
            AttachedCase(
                Door(hang=True, signal_parent=(signal.SIGTERM,)),
                process.AttachedResult(0, True, False),
                1,
            ),
            id="one-sigterm-is-forwarded-as-the-sigint-the-door-restores-on",
        ),
    ],
)
def test_run_attached_forwards_at_most_one_sigint_and_kills_on_the_cap(
    case: AttachedCase, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LANDCMD-82, LANDCMD-87, LANDCMD-90."""
    quality = install(monkeypatch, tmp_path, case.door)
    if case.interrupt_after != NEVER:
        run_attached_on_a_cap_clock(monkeypatch, quality, case.interrupt_after, case.kill_after)

    result = process.run_attached(
        COMMAND, interrupt_after=case.interrupt_after, kill_after=case.kill_after
    )

    assert (result, quality.interrupts()) == (case.result, case.interrupts)


def test_a_signal_before_the_command_exists_is_forwarded_once_it_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LANDCMD-87."""
    quality = install(monkeypatch, tmp_path, Door(hang=True))

    start = subprocess.Popen

    def start_after_a_signal(
        command: list[str], *, stdin: int, start_new_session: bool
    ) -> subprocess.Popen[bytes]:
        os.kill(os.getpid(), signal.SIGTERM)
        started = start(command, stdin=stdin, start_new_session=start_new_session)
        quality.wait_until_ready()
        return started

    monkeypatch.setattr(process.subprocess, "Popen", start_after_a_signal)

    result = process.run_attached(COMMAND, interrupt_after=NEVER, kill_after=NEVER)

    assert (result, quality.interrupts()) == (process.AttachedResult(0, True, False), 1)


def test_the_handlers_in_place_before_the_run_are_back_after_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LANDCMD-87."""
    install(monkeypatch, tmp_path, Door())
    before = (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM))

    process.run_attached(COMMAND, interrupt_after=NEVER, kill_after=NEVER)

    assert before == (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM))


def test_the_command_writes_to_the_streams_of_this_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANDCMD-82."""
    install(monkeypatch, tmp_path, Door(stdout="a row\n", stderr="a line\n"))

    process.run_attached(COMMAND, interrupt_after=NEVER, kill_after=NEVER)

    captured = capfd.readouterr()
    assert (captured.out, captured.err) == ("a row\n", "a line\n")


def test_a_missing_command_raises_before_anything_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LANDCMD-83."""
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(process.ExecutableMissingError):
        process.run_attached(COMMAND, interrupt_after=NEVER, kill_after=NEVER)


def test_a_command_that_cannot_run_raises_with_its_reason(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LANDCMD-83."""
    (tmp_path / "quality").write_text("not a program\n")
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(process.ProcessStartFailedError) as attempt:
        process.run_attached(COMMAND, interrupt_after=NEVER, kill_after=NEVER)

    assert attempt.value.detail == "[Errno 13] Permission denied: 'quality'"
