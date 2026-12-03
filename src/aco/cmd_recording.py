"""The `recording` command (`docs/specs/recording.spec.md`): a recording of a real surface is
stored on this machine under its digest."""
# ruff: noqa: T201 - the recording command writes its result line to stdout

import argparse
import os
from enum import StrEnum
from pathlib import Path

from . import recordings, report, repositories, usage
from .session import RunContext


class _AddReason(StrEnum):
    """`aco recording add`'s success `--json` `reason`; its refusals use
    `recordings.RefusalReason`."""

    ADDED = "added"


def add_parser(commands: usage.Subcommands, name: str) -> None:
    command = commands.add_parser(name, help="store a recording of a real surface")
    command.subcommands = usage.Subcommands(command, "recording_command")
    add = command.subcommands.add_parser(
        "add", help="store a WebM or MP4 file under its digest and print the digest"
    )
    add.add_argument("file", metavar="FILE", type=Path, help="the recording file to store")
    report.add_json_flag(add)


def run(parsed: argparse.Namespace, _context: RunContext) -> int:
    state = repositories.state_directory(os.environ, Path.home())
    try:
        digest = recordings.add(state, parsed.file)
    except recordings.RecordingRefusedError as error:
        return report.refuse(error.reason, error, as_json=parsed.json)
    if parsed.json:
        report.emit_json(True, _AddReason.ADDED, digest=digest)
    else:
        print(digest)
    return 0
