"""The `quote` command (`specs/quote.spec.md`): one quote of his words on an item's attempt."""
# ruff: noqa: T201 - the quote command writes its result line to stdout

import argparse
from enum import StrEnum
from functools import partial

from . import decide, item_attempt, item_quote, protocol, report, usage, workboard
from .cmd_item_common import (
    NotAnAttemptError,
    PartialWriteError,
    attempt_table_of,
    block_with_attempt,
    refuse_partial_write,
    write_attempt_block,
)
from .session import RepoMeaninglessUnderStateRefError, RunContext


def add_parser(commands: usage.Subcommands, name: str) -> None:
    parser = commands.add_parser(
        name, help="record his words on an item's attempt, with their hash"
    )
    parser.add_argument(
        "item", type=workboard.parse_item_reference, help="the item whose attempt he spoke of"
    )
    parser.add_argument(
        "--text",
        required=True,
        metavar="TEXT",
        help="his words as he said them, stored as given",
    )
    parser.add_argument(
        "--source",
        required=True,
        metavar="SOURCE",
        help="one line saying where he said them",
    )
    report.add_json_flag(parser)


class _QuoteReason(StrEnum):
    """`aco quote`'s own `--json` `reason` vocabulary (`specs/quote.spec.md`): `quoted` is
    the success."""

    QUOTED = "quoted"
    NOT_AN_ATTEMPT = "not_an_attempt"
    INVALID_ITEM = "invalid_item"
    INVALID_USAGE = "invalid_usage"
    PARTIAL_WRITE = "partial_write"
    UNAVAILABLE = "unavailable"


class InvalidQuoteError(protocol.ClaimError):
    """QUOTE-02: a quote the grammar refuses."""


# Each refusal's `--json` `reason`, by its type; any other refusal is a forge that failed,
# `unavailable`; the forge's check of a write that landed is `report.refusing_by_type`'s
# own answer.
_REFUSAL_REASONS: report.RefusalReasons[_QuoteReason] = (
    (decide.InvalidTargetError, _QuoteReason.INVALID_ITEM),
    (NotAnAttemptError, _QuoteReason.NOT_AN_ATTEMPT),
    (InvalidQuoteError, _QuoteReason.INVALID_USAGE),
    (RepoMeaninglessUnderStateRefError, _QuoteReason.INVALID_USAGE),
)


def _quoted_data(fresh: decide.FreshItem, words: dict[str, str]) -> dict[str, object]:
    """The fresh item's block with `words` appended to its attempt, refused when it holds no
    attempt or the grammar refuses the quote."""
    table = attempt_table_of(fresh)
    return block_with_attempt(
        fresh, item_attempt.quoted_attempt(table, words), refusal=InvalidQuoteError
    )


def _emit_quoted(number: int, words_hash: str, label: str, *, as_json: bool) -> None:
    if as_json:
        report.emit_json(True, _QuoteReason.QUOTED, item=number, hash=words_hash)
        return
    print(f"QUOTED {label} {words_hash}")


def _quote_the_attempt(parsed: argparse.Namespace, context: RunContext) -> int:
    """`quote`'s own work, every refusal raised by name for `run` to report: the quote
    appended in the item's turn, then the `attempt` label under `github`."""
    words = item_quote.quote_table(parsed.text, parsed.source)
    number = int(parsed.item)
    try:
        storage = write_attempt_block(
            context, number, command="quote", compose=partial(_quoted_data, words=words)
        )
    except PartialWriteError as error:
        return refuse_partial_write(error, _QuoteReason.PARTIAL_WRITE, as_json=parsed.json)
    label = workboard.item_label(number, storage)
    _emit_quoted(number, words[item_quote.HASH_KEY], label, as_json=parsed.json)
    return 0


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`quote`'s own `--json` refusals for the whole command, the body write inside the
    shared path included; the forge's check of a write that landed is `overwritten` or
    `not_verified`."""
    return report.refusing_by_type(
        partial(_quote_the_attempt, parsed, context),
        _REFUSAL_REASONS,
        _QuoteReason.UNAVAILABLE,
        as_json=parsed.json,
    )
