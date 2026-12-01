"""What `aco land` makes of a pull request's own checks and of the default branch's: the names still
running, the first that failed, and the refusal their state earns (`specs/land.spec.md`)."""

from . import forge, protocol, report, workboard


def pending_check_names(checks: tuple[forge.CheckRun, ...]) -> tuple[str, ...]:
    return tuple(
        workboard.truncated_display_name(check.name) for check in checks if check.conclusion is None
    )


def failed_check(
    checks: tuple[forge.CheckRun, ...],
    tolerated: frozenset[str] = forge.CHECK_CONCLUSIONS_PASSING,
) -> forge.CheckRun | None:
    return next(
        (
            check
            for check in checks
            if check.conclusion is not None and check.conclusion not in tolerated
        ),
        None,
    )


def failed_trunk_check(checks: tuple[forge.CheckRun, ...]) -> forge.CheckRun | None:
    """The first failed check of the trunk: a skipped or neutral one is not a failure."""
    return failed_check(checks, forge.CHECK_CONCLUSIONS_NOT_FAILED)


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
        conclusion = failed.conclusion
        assert conclusion is not None  # noqa: S101 - `failed_check` only returns a completed check.
        return report.bounded_refusal(
            f"pull request #{number} has non-successful checks: "
            f"{workboard.truncated_display_name(failed.name)} ({conclusion}); "
            "land only after every check succeeds"
        )
    return None
