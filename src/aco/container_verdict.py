"""What a container with no open child is up for: the one verdict `next`, `board`, the parent
hint and the landing check read."""

from dataclasses import dataclass

from .body import ParsedBody, unprintable_slice_line_key
from .item_attempt import OUTCOME_MISSING, AttemptStage, missing_outcome
from .item_wait import waits_on_operator


@dataclass(frozen=True)
class CutVerdict:
    """A container with no open child whose uncut row `cut` accepts, that
    row titled `title`."""

    title: str


@dataclass(frozen=True)
class UnprintableRowVerdict:
    """The first uncut row, the one `cut` links, has a one-line field, `key`,
    holding a line break or another control character: a `cut` command naming its title would spread
    over two printed lines or reach the terminal raw, and `cut` refuses its
    `done_when`, so only making that field one printable line helps.
    `row` is the index `cut --row` names that row by."""

    row: int
    key: str


@dataclass(frozen=True)
class CloseVerdict:
    """No uncut row: closable whatever its `Next` line, blocker or `wait` says."""


@dataclass(frozen=True)
class ContainerHold:
    """What keeps a container with no uncut row open: the reason `SKIPPED` gives and the
    refusal that follows `closes parent <ref> ` when a landing closes it."""

    skipped_reason: str
    close_refusal: str


_OPTION_LINE_HOLD = ContainerHold(
    "held by an option line sent back to its head",
    "although it still holds an open option line or an operator wait; "
    "rule the line or answer the step first",
)
_RUNNING_SENTENCE = missing_outcome(AttemptStage.RUNNING, "it")
assert _RUNNING_SENTENCE is not None  # noqa: S101 - a running stage always yields the sentence
_MISSING_OUTCOME_HOLD = ContainerHold(OUTCOME_MISSING, f"although {_RUNNING_SENTENCE}")


@dataclass(frozen=True)
class HeldVerdict:
    """No uncut row, but `hold` keeps it open: an option line, an operator `wait` or a
    running attempt."""

    hold: ContainerHold


# What a container with no open child is up for, with each answer's data.
ChildlessContainerVerdict = CutVerdict | UnprintableRowVerdict | HeldVerdict | CloseVerdict


def childless_container_verdict(parsed: ParsedBody) -> ChildlessContainerVerdict:
    """The one decider for a container with no open child, read by `next` and
    `release --merged`: an uncut `[[slice]]` row is cut unless a line break or control
    character forbids it; with no row left the container closes unless an option
    line or `wait`, then a running attempt, holds it."""
    if parsed.slices:
        first = parsed.slices[0]
        unprintable_key = unprintable_slice_line_key(first)
        if unprintable_key is not None:
            return UnprintableRowVerdict(first.index, unprintable_key)
        return CutVerdict(first.title)
    if parsed.expectation_progress.open or waits_on_operator(parsed.wait):
        return HeldVerdict(_OPTION_LINE_HOLD)
    if parsed.attempt is AttemptStage.RUNNING:
        return HeldVerdict(_MISSING_OUTCOME_HOLD)
    return CloseVerdict()


def verdict_if_childless(
    parsed: ParsedBody, open_count: int | None
) -> ChildlessContainerVerdict | None:
    """The verdict of an item that is a container (`open_count` is its number of open
    children) holding none, else none."""
    if open_count is None or open_count:
        return None
    return childless_container_verdict(parsed)
