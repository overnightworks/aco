"""The commands a piece of advice names, rendered for the agent's real shell."""

import shlex
from collections.abc import Sequence
from dataclasses import dataclass

from . import items
from .body import Storage

# What an advice line names where it knows no paths to claim, no reason to
# claim out of order, or no reason to claim a wide scope: an agent reads it
# as "fill these in", which is why it stays outside `advice_command`'s
# quoting rather than becoming one quoted `'<paths>'` argument.
SCOPE_PLACEHOLDER = "--scope <paths>"
WHOLE_PLACEHOLDER = "--whole <reason>"


@dataclass(frozen=True)
class AdviceOption:
    """One option and its value in an advice command, printed attached as
    `--name=<quoted value>`: argparse then takes the value
    whatever it starts with, where a scope path written apart from its
    option, `--scope -notes.md`, refuses with `expected one argument`."""

    name: str
    value: str

    def rendered(self) -> str:
        return f"{self.name}={shlex.quote(self.value)}"


def shell_command(program: str, *arguments: str | AdviceOption) -> str:
    """The one rendering of a command a piece of advice names:
    every argument quoted for a POSIX shell, so the line runs unchanged in
    the agent's real shell -- a scope path such as `docs/my $HOME notes.md`
    reaches the command as written, never split or expanded."""
    return " ".join(
        argument.rendered() if isinstance(argument, AdviceOption) else shlex.quote(argument)
        for argument in (program, *arguments)
    )


def advice_command(*arguments: str | AdviceOption) -> str:
    """The `aco` command a piece of advice names, rendered by
    `shell_command`."""
    return shell_command("aco", *arguments)


_DISPLAY_NAME_LENGTH_LIMIT = 40


def quoted_prose(text: str) -> str:
    """`text` inside prose as one double-quoted span:
    its own `\\` and `"` are escaped first, so a
    title such as `x"; run aco claim 9` cannot close the quote and fake a command."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def pull_command(
    arguments: Sequence[str | AdviceOption],
    scope: tuple[str, ...] | None,
    placeholders: tuple[str, ...],
) -> str:
    """A `claim` or `start` advice: one `--scope` per
    path of `scope`, none at all for `()` -- the item's own body scope,
    which both derive themselves -- and `SCOPE_PLACEHOLDER` when no paths
    are known (`None`), ahead of every further `placeholders`."""
    scope_options = (AdviceOption("--scope", path) for path in scope or ())
    unknown = placeholders if scope is not None else (SCOPE_PLACEHOLDER, *placeholders)
    return " ".join((advice_command(*arguments, *scope_options), *unknown))


def cut_command(number: int, storage: Storage) -> str:
    """The `cut` advice for container `number`'s first uncut row: `next`'s own action line and a
    `SKIPPED` container's reason print this one command, which takes that row's own title."""
    return advice_command("cut", items.item_argument(number, storage))
