"""The `outcome` command (`docs/specs/outcome.spec.md`): how an item's attempt ended."""

import argparse
import os
from datetime import date
from enum import StrEnum
from functools import partial
from pathlib import Path

from . import body, decide, item_attempt, protocol, report, terminal, usage, workboard
from .cmd_item_common import PartialWriteError, label_as_an_attempt, refuse_partial_write
from .session import RepoMeaninglessUnderStateRefError, RunContext


def _ended_on(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{value!r} is not a date as YYYY-MM-DD") from error


# Each required text flag of the ending, whether it repeats, and its help line.
_ENDING_TEXT_FLAGS = (
    ("--why", False, "why the attempt ended"),
    (
        "--evidence",
        True,
        "one line pointing at what shows it, a commit or an item; repeat it for more",
    ),
    ("--reopens-when", False, "one line saying what would reopen the attempt"),
)


def add_parser(commands: usage.Subcommands, name: str) -> None:
    parser = commands.add_parser(
        name, help="record how an attempt ended: kept, taken back, dropped or replaced"
    )
    parser.add_argument(
        "item", type=workboard.parse_item_reference, help="the item whose attempt ended"
    )
    parser.add_argument("outcome", choices=item_attempt.OUTCOMES, help="how the attempt ended")
    for flag, repeats, meaning in _ENDING_TEXT_FLAGS:
        parser.add_argument(
            flag,
            action="append" if repeats else "store",
            required=True,
            metavar="TEXT",
            help=meaning,
        )
    parser.add_argument(
        "--ended-on",
        type=_ended_on,
        metavar="DATE",
        help="the day it ended as YYYY-MM-DD, not after today; default today (UTC)",
    )
    parser.add_argument(
        "--shown-line",
        type=int,
        metavar="N",
        help="for kept: the line of this item he ruled on the board",
    )
    report.add_json_flag(parser)


class _OutcomeReason(StrEnum):
    """`aco outcome`'s own `--json` `reason` vocabulary (`docs/specs/outcome.spec.md`):
    `ended` is the success."""

    ENDED = "ended"
    NOT_AN_ATTEMPT = "not_an_attempt"
    ALREADY_ENDED = "already_ended"
    INVALID_ITEM = "invalid_item"
    INVALID_USAGE = "invalid_usage"
    PARTIAL_WRITE = "partial_write"
    UNAVAILABLE = "unavailable"


class NotAnAttemptError(protocol.ClaimError):
    """OUTCOME-05: an item whose block holds no `attempt` table."""


class AlreadyEndedError(protocol.ClaimError):
    """OUTCOME-06: an attempt that already carries its ending."""


class InvalidEndingError(protocol.ClaimError):
    """OUTCOME-04, OUTCOME-03, OUTCOME-16, OUTCOME-17, OUTCOME-19: an ending the command line,
    the grammar or the clock refuses."""


# Each refusal's `--json` `reason`, by its type; any other refusal is a forge that failed,
# `unavailable`; the forge's check of a body write, before or after it, is
# `report.refusing_by_type`'s own answer.
_REFUSAL_REASONS: report.RefusalReasons[_OutcomeReason] = (
    (decide.InvalidTargetError, _OutcomeReason.INVALID_ITEM),
    (NotAnAttemptError, _OutcomeReason.NOT_AN_ATTEMPT),
    (AlreadyEndedError, _OutcomeReason.ALREADY_ENDED),
    (InvalidEndingError, _OutcomeReason.INVALID_USAGE),
    (RepoMeaninglessUnderStateRefError, _OutcomeReason.INVALID_USAGE),
)


def _ending(parsed: argparse.Namespace, today: date) -> item_attempt.Ending:
    """The ending the command line names, `--ended-on` defaulting to `today`; later refuses."""
    ended_on = today if parsed.ended_on is None else parsed.ended_on
    if ended_on > today:
        raise InvalidEndingError(
            f"--ended-on {ended_on} is after today's UTC date {today}; "
            "an attempt cannot end later than today"
        )
    kept = parsed.outcome == item_attempt.KEPT
    if kept and parsed.shown_line is None:
        raise InvalidEndingError(
            f"{item_attempt.KEPT} needs --shown-line N, the line of this item he ruled on the board"
        )
    if parsed.shown_line is not None and not kept:
        raise InvalidEndingError(f"--shown-line belongs only to the outcome {item_attempt.KEPT}")
    return item_attempt.Ending(
        parsed.outcome,
        ended_on,
        parsed.why,
        tuple(parsed.evidence),
        parsed.reopens_when,
        parsed.shown_line,
    )


def _ended_data(fresh: decide.FreshItem, ending: item_attempt.Ending) -> dict[str, object]:
    """The fresh item's block with its attempt ended, refused when it holds no attempt, an
    ended one, or an ending the grammar refuses."""
    label = workboard.item_label(fresh.number, fresh.storage)
    table = item_attempt.attempt_table(fresh.located.data)
    if table is None:
        raise NotAnAttemptError(f"{label} is no attempt: its block holds no attempt table")
    if item_attempt.has_ended(table):
        raise AlreadyEndedError(
            f"{label} already ended as {table[item_attempt.OUTCOME_KEY]} "
            f"on {table[item_attempt.ENDED_ON_KEY]}"
        )
    ended = item_attempt.ended_attempt(table, ending)
    data = {**fresh.located.data, item_attempt.ATTEMPT_KEY: ended}
    defects = item_attempt.attempt_defects(data)
    if defects:
        raise InvalidEndingError(defects[0][1])
    return data


def _emit_ended(
    number: int, ending: item_attempt.Ending, storage: body.Storage, *, as_json: bool
) -> None:
    ended_on = ending.ended_on.isoformat()
    if as_json:
        report.emit_json(
            True,
            _OutcomeReason.ENDED,
            item=number,
            outcome=ending.outcome,
            ended_on=ended_on,
        )
        return
    terminal.say(f"ENDED {workboard.item_label(number, storage)} {ending.outcome} {ended_on}")


def _end_the_attempt(parsed: argparse.Namespace, context: RunContext) -> int:
    """`outcome`'s own work, every refusal raised by name for `run` to report: the ending
    written in the item's turn, then the `attempt` label under `github`. The item's wait
    signal stays, since no card is answered."""
    ending = _ending(parsed, context.today())
    number = int(parsed.item)
    try:
        with decide.turn(
            context, number, command="outcome", environment=os.environ, home=Path.home()
        ) as fresh:
            new_body = body.replace_block(fresh.body, fresh.located, _ended_data(fresh, ending))
            decide.write_item_body(context.forge_writer, number, new_body, replacing=fresh.body)
            label_as_an_attempt(context, number, new_body)
    except PartialWriteError as error:
        return refuse_partial_write(error, _OutcomeReason.PARTIAL_WRITE, as_json=parsed.json)
    _emit_ended(number, ending, fresh.storage, as_json=parsed.json)
    return 0


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`outcome`'s own `--json` refusals for the whole command, the body write inside the
    shared path included; the forge's check of a body write is `changed` or `not_written`
    before it and `overwritten` or `not_verified` after it."""
    return report.refusing_by_type(
        partial(_end_the_attempt, parsed, context),
        _REFUSAL_REASONS,
        _OutcomeReason.UNAVAILABLE,
        as_json=parsed.json,
    )
