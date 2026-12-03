"""The argument parser every `aco` command line is read with: it raises a
refusal instead of exiting inside the parse, so one place decides its shape."""

import argparse
import sys
from collections.abc import Callable, Iterable
from typing import NoReturn, TypedDict, Unpack, cast, overload

from . import protocol

ITEM_OR_BRANCH_SENTENCE = "name either an item or --branch, not both and not neither"
ITEM_REF_HELP = "an item, as aco-xxxxxx, #n, or the bare number n"
WHOLE_HELP = (
    "one sentence why this wide scope does not split; required for more than "
    "three paths, any directory, or, once the repository has at least twelve "
    "versioned files, more than a quarter of them"
)
# Shared by `claim` and `start`: CLM-09's own contract, spelled once so `start`'s pass-through
# help text can never drift from what `claim` does with the flag (the reason is never stored).
OUT_OF_ORDER_HELP = (
    "refuses a claim without a reason when a higher-priority actionable item is free or "
    "an open blocker remains; the reason is never stored, only downgrading the check"
)


def positive_int(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {text!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a positive number")
    return number


class UsageError(protocol.ClaimError):
    """One refusal the argument parser itself raises -- an unknown flag, a
    missing required option, a mutually exclusive pair -- carried out of the
    parse instead of exiting inside it, so a `--json` caller
    still gets the shared envelope. `parser` is the one that refused, a
    subcommand's own rather than the root's, because only it can print the
    usage block the plain-text path still prints byte for byte."""

    def __init__(self, parser: argparse.ArgumentParser, message: str) -> None:
        super().__init__(message)
        self.parser = parser


class _ArgumentOptions(TypedDict, total=False):
    """The `add_argument` options `aco` parsers declare, as typeshed types them."""

    action: str | type[argparse.Action]
    nargs: int | str | None
    const: object
    default: object
    type: Callable[[str], object] | argparse.FileType | str
    choices: Iterable[object] | None
    required: bool
    help: str | None
    metavar: str | tuple[str, ...] | None
    dest: str | None
    version: str


class UsageErrorParser(argparse.ArgumentParser):
    """Every `aco` parser and subparser -- argparse hands this class down to
    each subparser it builds. Its own refusal path prints usage and exits
    inside the parse, before `--json` was ever read off a namespace, so this
    raises instead and lets one place decide the refusal's shape.

    No parser reads an abbreviated long option (OUT-09): a
    prefix unique today targets another option once one is added, and
    `reset --conf --f` must never stand for a destructive flag pair.

    It also remembers what a refused parse would otherwise lose:
    Python parses a subcommand into a throwaway namespace and copies the
    values back only once that parse succeeds, yet `--json` is exactly the
    flag the refusal's own shape depends on. So each parser keeps the tokens
    it was handed and the arguments declared on it, and `subcommands` names
    the parsers one level down."""

    def __init__(
        self, *, prog: str | None = None, description: str | None = None, color: bool = True
    ) -> None:
        self.declared_actions: list[argparse.Action] = []
        self.received_tokens: tuple[str, ...] | None = None
        self.subcommands: Subcommands | None = None
        # The sentence refusing a parsed combination of options that no group can express.
        self.refused_combination: Callable[[argparse.Namespace], str | None] | None = None
        super().__init__(prog=prog, description=description, allow_abbrev=False)
        # Python 3.14 hands every subparser `color=` and its formatter reads
        # this attribute; earlier versions never read it.
        self.color = color

    def add_argument(
        self, *name_or_flags: str, **options: Unpack[_ArgumentOptions]
    ) -> argparse.Action:
        action = super().add_argument(*name_or_flags, **options)
        self.declared_actions.append(action)
        return action

    @overload
    def parse_known_args(
        self, args: Iterable[str] | None = None, namespace: None = None
    ) -> tuple[argparse.Namespace, list[str]]: ...

    @overload
    def parse_known_args[NamespaceT](
        self, args: Iterable[str] | None, namespace: NamespaceT
    ) -> tuple[NamespaceT, list[str]]: ...

    @overload
    def parse_known_args[NamespaceT](
        self, *, namespace: NamespaceT
    ) -> tuple[NamespaceT, list[str]]: ...

    def parse_known_args[NamespaceT](
        self, args: Iterable[str] | None = None, namespace: NamespaceT | None = None
    ) -> tuple[NamespaceT | argparse.Namespace, list[str]]:
        if self.subcommands:
            self.subcommands.forget_received_tokens()
        self.received_tokens = tuple(sys.argv[1:] if args is None else args)
        parsed = super().parse_known_args(self.received_tokens, namespace)
        sentence = (
            None
            if self.refused_combination is None
            else self.refused_combination(cast("argparse.Namespace", parsed[0]))
        )
        if sentence is not None:
            self.error(sentence)
        return cast("tuple[NamespaceT | argparse.Namespace, list[str]]", parsed)

    def error(self, message: str) -> NoReturn:
        raise UsageError(self, message)


class Subcommands:
    """The subcommand level of one `aco` parser: builders add their command
    through it, and a refused parse can ask which command was chosen (the
    one that was handed tokens)."""

    def __init__(self, parent: UsageErrorParser, dest: str) -> None:
        self._action = parent.add_subparsers(dest=dest, required=True)

    def add_parser(
        self, name: str, *, help: str, description: str | None = None
    ) -> UsageErrorParser:
        return self._action.add_parser(name, help=help, description=description)

    def chosen(self) -> tuple[UsageErrorParser, tuple[str, ...]] | None:
        return next(
            (
                (parser, parser.received_tokens)
                for parser in self._action.choices.values()
                if parser.received_tokens is not None
            ),
            None,
        )

    def forget_received_tokens(self) -> None:
        """A reused parser must not report the command an earlier parse chose."""
        for parser in self._action.choices.values():
            parser.received_tokens = None
            if parser.subcommands:
                parser.subcommands.forget_received_tokens()
