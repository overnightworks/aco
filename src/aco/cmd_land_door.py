"""The merge door path of the `land` command (`docs/specs/land.spec.md`): where a pull request whose
only red checks are the quality gate's own merges through `quality merge`, and what `aco land`
makes of that command's ending. `cmd_land` decides when this path runs and what follows a merge."""
# ruff: noqa: T201 - the kill line is written to stderr as it happens

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import cmd_land_merge, forge, github, process, protocol, report

QUALITY_CONFIG_PATH = Path("quality/config.toml")
VERDICT_CHECK = "quality / verdict"
_SONAR_CHECK = "quality / sonar"
# `blocked` is the state of a pull request whose required verdict is red.
MERGEABLE_STATES = frozenset({forge.MERGEABLE_STATE_CLEAN, "blocked"})
_DOOR_COMMAND = "quality"
# Above the door's own bounds (its pin preparation takes 600 s, its three git steps 120 s each),
# so only a hang the door does not bound reaches it. Looked up at each call, so a test
# replaces them.
INTERRUPT_AFTER_SECONDS = 1200.0
KILL_GRACE_SECONDS = 60.0
INTERRUPTED_EXIT_STATUS = 130

_NOT_STARTED = (
    "pull request #{number} was not merged: quality merge could not start ({foreign}); "
    "install quality, then re-run aco land {number} --head <sha>"
)
_GATE_FIRST = "do what its next: lines say, quality_gate first"
_WHAT_TO_DO = _GATE_FIRST + ", then re-run aco land {number} --head <sha>, not quality merge"
_NOT_MERGED = "pull request #{number} was not merged: quality merge {ending}; " + _WHAT_TO_DO
_MERGED_AFTER_FAILURE = (
    "pull request #{number} merged through quality merge, which {ending}; " + _GATE_FIRST
)
_UNREADABLE_AFTER_FAILURE = (
    "pull request #{number} may still be merging ({foreign}); quality merge {ending}; "
    + _WHAT_TO_DO
)
_STILL_OPEN_AFTER_SUCCESS = "quality merge exited 0 and the pull request is still open"
_KILL_LINE = (
    "quality merge was killed after {seconds:.0f} s; quality_gate may still be off on "
    "{repository}; switch it on as quality's docs/runbooks/merge.md, Rollback, says"
)


def _ending(exit_status: int) -> str:
    """How the door ended: a negative status is the signal that ended it, never an exit code."""
    if exit_status < 0:
        return f"was ended by signal {-exit_status}"
    return f"exited {exit_status}"


class InterruptedLandingError(protocol.ClaimUnavailableError):
    """A refusal of a landing whose door a signal reached: it exits 130, not 2."""


@dataclass(frozen=True)
class DoorMerge:
    """A pull request the door merged: its merge commit, whether a signal reached the run and the
    door's exit status, which ends the run in a refusal once the steps after the merge are done
    when it is nonzero though the pull request is merged."""

    number: int
    merge_commit: str
    signalled: bool
    exit_status: int


def gate_adopted(config_text: str | None) -> bool:
    """Whether the quality configuration's text declares the gate: it parses
    as TOML and holds a top-level `gate` key, whatever that key holds. No
    file, or a file of other settings only, adopts nothing; text that is not
    TOML is a malformed forge answer, never a missing gate."""
    if config_text is None:
        return False
    try:
        return "gate" in tomllib.loads(config_text)
    except tomllib.TOMLDecodeError as error:
        raise forge.ForgeMalformedResponseError(
            f"{QUALITY_CONFIG_PATH} is not valid TOML: {error}"
        ) from error


def gate_adopted_on(client: github.GitHubForge, branch: str) -> bool:
    """Whether `branch` -- never a pull request head -- declares the quality gate: one read."""
    return gate_adopted(client.file_at_commit(QUALITY_CONFIG_PATH, branch))


def lacks_verdict(checks: tuple[forge.CheckRun, ...]) -> bool:
    """Whether every check completed and none is the quality verdict: a
    check still running may yet be the verdict, so it is not missing."""
    return all(check.conclusion is not None for check in checks) and not any(
        check.name == VERDICT_CHECK for check in checks
    )


def missing_verdict_refusal(number: int, branch: str) -> protocol.ClaimUnavailableError:
    return protocol.ClaimUnavailableError(
        report.bounded_refusal(
            f"pull request #{number} has no {VERDICT_CHECK} check; "
            f"{branch} adopts the quality gate ({QUALITY_CONFIG_PATH})"
        )
    )


def only_the_gate_is_red(checks: tuple[forge.CheckRun, ...]) -> bool:
    """Whether every check completed and the verdict, with or without the Sonar check, is all that
    did not succeed."""
    if any(check.conclusion is None for check in checks):
        return False
    unsuccessful = {
        check.name for check in checks if check.conclusion not in forge.CHECK_CONCLUSIONS_PASSING
    }
    return VERDICT_CHECK in unsuccessful and unsuccessful <= {VERDICT_CHECK, _SONAR_CHECK}


def queue_refusal(number: int, branch: str) -> protocol.ClaimUnavailableError:
    return protocol.ClaimUnavailableError(
        report.bounded_refusal(
            f"pull request #{number} cannot merge through quality merge: "
            f"{branch} requires the merge queue"
        )
    )


def _refusal(sentence: str, *, signalled: bool) -> protocol.ClaimUnavailableError:
    """The refusal `sentence` states, the one of a landing a signal reached when one did."""
    error_type = InterruptedLandingError if signalled else protocol.ClaimUnavailableError
    return error_type(sentence)


def _not_started(
    number: int, error: process.ExecutableMissingError | process.ProcessStartFailedError
) -> protocol.ClaimUnavailableError:
    reason = (
        f"{error.executable} is not on PATH"
        if isinstance(error, process.ExecutableMissingError)
        else error.detail
    )
    return protocol.ClaimUnavailableError(
        report.refusal_around_foreign_text(_NOT_STARTED, reason, number=number)
    )


def _read_back(
    client: github.GitHubForge, number: int, head_sha: str, result: process.AttachedResult
) -> DoorMerge:
    """The door's ending as the pull request shows it, read once: quality exits 1 on an
    unhandled error that may follow the merge, so no exit status says whether it merged."""
    code = result.exit_status
    try:
        read = client.landing(number)
    except forge.ForgeError as error:
        if code == 0:
            raise cmd_land_merge.pending_refusal(number, str(error)) from error
        sentence = report.refusal_around_foreign_text(
            _UNREADABLE_AFTER_FAILURE, str(error), number=number, ending=_ending(code)
        )
        raise protocol.ClaimUnavailableError(sentence) from error
    commit = cmd_land_merge.merged_commit(read, head_sha)
    if commit is not None:
        return DoorMerge(number, commit, result.signalled, code)
    if code != 0:
        raise protocol.ClaimUnavailableError(
            _NOT_MERGED.format(number=number, ending=_ending(code))
        )
    raise cmd_land_merge.pending_refusal(number, _STILL_OPEN_AFTER_SUCCESS)


def merge(client: github.GitHubForge, detail: forge.Landing, head_sha: str) -> DoorMerge:
    """Merge the pull request through `quality merge`, once, pinned to `head_sha`: its rows and
    lines reach the terminal as it writes them, and the pull request is read after it ends,
    whatever its exit status."""
    number = detail.number
    repository = client.repository.path
    command = [_DOOR_COMMAND, "merge", f"{repository}#{number}", "--head", head_sha]
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        result = process.run_attached(
            command, interrupt_after=INTERRUPT_AFTER_SECONDS, kill_after=KILL_GRACE_SECONDS
        )
    except (process.ExecutableMissingError, process.ProcessStartFailedError) as error:
        raise _not_started(number, error) from error
    if result.killed:
        seconds = INTERRUPT_AFTER_SECONDS + KILL_GRACE_SECONDS
        print(_KILL_LINE.format(seconds=seconds, repository=repository), file=sys.stderr)
    try:
        return _read_back(client, number, head_sha, result)
    except protocol.ClaimUnavailableError as refusal:
        raise _refusal(str(refusal), signalled=result.signalled) from refusal


def ending_status(door: DoorMerge | None) -> int:
    """The exit status of a landing whose steps after the merge are done: the refusal a door
    that exited nonzero left, 130 where a signal reached the door, else 0."""
    if door is None:
        return 0
    if door.exit_status != 0:
        sentence = _MERGED_AFTER_FAILURE.format(
            number=door.number, ending=_ending(door.exit_status)
        )
        raise _refusal(sentence, signalled=door.signalled)
    return INTERRUPTED_EXIT_STATUS if door.signalled else 0


def follow_up_refusal(
    door: DoorMerge, follow_up: protocol.ClaimUnavailableError
) -> protocol.ClaimUnavailableError:
    """The refusal of a landing whose step after the door's merge failed: that step's own line,
    with the way to switch the gate on when the door exited nonzero, and exit 130 where a signal
    reached the door."""
    sentence = str(follow_up)
    if door.exit_status != 0:
        sentence += f"; quality merge {_ending(door.exit_status)}; {_GATE_FIRST}"
    return _refusal(sentence, signalled=door.signalled)
