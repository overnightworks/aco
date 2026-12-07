"""What `aco land` makes of a pull request's own checks and of the default branch's: the names still
running, the first that failed, and the refusal their state earns (`docs/specs/land.spec.md`)."""

from collections.abc import Callable
from dataclasses import dataclass

from . import forge, protocol, refusal_text, report


def pending_check_names(checks: tuple[forge.CheckRun, ...]) -> tuple[str, ...]:
    return tuple(
        refusal_text.truncated_display_name(check.name)
        for check in checks
        if check.conclusion is None
    )


@dataclass(frozen=True)
class FailedCheck:
    """A check that finished without a tolerated conclusion."""

    name: str
    conclusion: str


def failed_check(
    checks: tuple[forge.CheckRun, ...],
    tolerated: frozenset[str] = forge.CHECK_CONCLUSIONS_PASSING,
) -> FailedCheck | None:
    return next(
        (
            FailedCheck(check.name, check.conclusion)
            for check in checks
            if check.conclusion is not None and check.conclusion not in tolerated
        ),
        None,
    )


def failed_trunk_check(checks: tuple[forge.CheckRun, ...]) -> FailedCheck | None:
    """The first failed check of the trunk: a skipped or neutral one is not a failure."""
    return failed_check(checks, forge.CHECK_CONCLUSIONS_NOT_FAILED)


@dataclass(frozen=True)
class TrunkRed:
    """The first failed check of the trunk at `sha`."""

    sha: str
    check: FailedCheck


@dataclass(frozen=True)
class TrunkUnreadable:
    """The trunk's checks at `sha` that could not be read, and why."""

    sha: str
    error: str


def read_trunk(
    sha: str, read_checks: Callable[[str], tuple[forge.CheckRun, ...]]
) -> TrunkRed | TrunkUnreadable | None:
    """LANDCMD-54, LANDCMD-55: what the default branch's checks at `sha` say, `None` when the
    trunk is not red."""
    try:
        failed = failed_trunk_check(read_checks(sha))
    except protocol.ClaimError as error:
        return TrunkUnreadable(sha, str(error))
    return None if failed is None else TrunkRed(sha, failed)


def trunk_line(reading: TrunkRed | TrunkUnreadable) -> str:
    """The one line that names a red or unreadable trunk."""
    if isinstance(reading, TrunkUnreadable):
        return f"trunk: unreadable at {reading.sha[:7]}: {protocol.terminal_text(reading.error)}"
    name = protocol.terminal_text(reading.check.name)
    conclusion = protocol.terminal_text(reading.check.conclusion)
    return f"trunk: red at {reading.sha[:7]}: {name} ({conclusion})"


def checks_refusal(number: int, checks: tuple[forge.CheckRun, ...]) -> str | None:
    """Why `aco land`'s preflight refuses on `checks` alone, or `None` when
    every one of them proves green: no checks at all, a check
    still running, then a check that finished without success -- in that
    order, since a still-running check is not yet a failure."""
    if not checks:
        return f"pull request #{number} exposes no CI checks; cannot verify green CI"
    pending = pending_check_names(checks)
    if pending:
        # Capped the same way `next`'s own `parallel:` line is
        # (`protocol.named_with_overflow_count`): a pull request with many
        # still-running checks must never print a refusal past 200
        # characters -- each name already
        # truncated by `pending_check_names` before this grammar sees
        # it, `report.bounded_refusal` a final backstop on the whole line.
        return report.bounded_refusal(
            f"pull request #{number} has checks still running: "
            f"{protocol.named_with_overflow_count(pending)}; wait for every check to succeed"
        )
    failed = failed_check(checks)
    if failed is not None:
        return report.bounded_refusal(
            f"pull request #{number} has non-successful checks: "
            f"{refusal_text.truncated_display_name(failed.name)} ({failed.conclusion}); "
            "land only after every check succeeds"
        )
    return None
