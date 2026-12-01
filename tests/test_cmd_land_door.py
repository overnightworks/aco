"""`aco land` where only the quality gate's own checks are red: the merge goes through
`quality merge`, whose rows reach the terminal whole and whose ending the pull request, read
once, decides (`specs/land.spec.md`, LANDCMD-79 to LANDCMD-100), against a fake `quality`."""

import shutil
import signal
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from cli_fixtures import CliRun, real_git, run_cli, track_board_config
from door_forge import DoorForge
from fake_quality import (
    Door,
    FakeQuality,
    OnInterrupt,
    install,
    run_attached_on_a_cap_clock,
)
from github_fixtures import FakeForge, LandedWorld, landed_world, landing_readiness, serve_forge
from queue_forge import QueueForge

from aco import cmd_land_door, forge, store
from aco.workboard import MergeMethod

NUMBER = 12
GATE = '[gate]\nmandatory_jobs = ["checks"]\n'
VERDICT_RED = forge.CheckRun("quality / verdict", "failure")
SONAR_RED = forge.CheckRun("quality / sonar", "failure")
VERDICT_GREEN = forge.CheckRun("quality / verdict", "success")
BUILD_RED = forge.CheckRun("build", "failure")
BUILD_RUNNING = forge.CheckRun("build", None)
RELEASED = "RELEASED issue #72: landing\n"
ROWS = Door(
    stdout="= head  at the reviewed head\n! verdict  red\n",
    stderr="next: nothing else\n",
    message="Closes #72\n\nWork-Item: #72\n",
)
SQUASH_ONLY = frozenset({MergeMethod.SQUASH})
NOT_ALLOWED_PIN = 'merge_method = "merge"\n'
HEAD = "<head>"
MERGE = "<merge>"
KILL_LINE = (
    f"quality merge was killed after 1 s; quality_gate may still be off on {REPOSITORY}; "
    "switch it on as quality's docs/runbooks/merge.md, Rollback, says\n"
)
REAL_GIT = shutil.which("git") or "git"
CAP = (0.8, 0.2)
KILLED_ENDING = f"was ended by signal {signal.SIGKILL.value}"
CAP_KILLED_DOOR = Door(
    stdout=ROWS.stdout,
    stderr=ROWS.stderr,
    message=ROWS.message,
    hang=True,
    on_interrupt=OnInterrupt.IGNORE,
)


def not_merged(ending: str) -> str:
    return (
        f"ERROR: pull request #{NUMBER} was not merged: quality merge {ending}; "
        "do what its next: lines say, quality_gate first, "
        f"then re-run aco land {NUMBER} --head <sha>, not quality merge\n"
    )


def merged_through_the_door(ending: str) -> str:
    return (
        f"ERROR: pull request #{NUMBER} merged through quality merge, which {ending}; "
        "do what its next: lines say, quality_gate first\n"
    )


def may_still_be_merging(detail: str) -> str:
    return (
        f"ERROR: pull request #{NUMBER} may still be merging ({detail}); "
        f"re-run aco land {NUMBER} --head <sha>\n"
    )


def unreadable_after_failure(ending: str, detail: str) -> str:
    return (
        f"ERROR: pull request #{NUMBER} may still be merging ({detail}); quality merge "
        f"{ending}; do what its next: lines say, quality_gate first, "
        f"then re-run aco land {NUMBER} --head <sha>, not quality merge\n"
    )


def follow_up_after_failure(step: str, detail: str, ending: str = "") -> str:
    recovery = (
        f"MERGED pull request #{NUMBER} as {MERGE}; follow-up incomplete: {step} ({detail}); "
        f"re-run aco land {NUMBER} --head <sha>"
    )
    if not ending:
        return f"ERROR: {recovery}\n"
    gate = f"quality merge {ending}; do what its next: lines say, quality_gate first"
    return f"ERROR: {recovery}; {gate}\n"


def could_not_start(reason: str) -> str:
    return (
        f"ERROR: pull request #{NUMBER} was not merged: quality merge could not start ({reason}); "
        f"install quality, then re-run aco land {NUMBER} --head <sha>\n"
    )


class Binary(Enum):
    INSTALLED = "installed"
    MISSING = "missing"
    NOT_EXECUTABLE = "not executable"


@dataclass(frozen=True)
class DoorCase:
    """What the pull request, the forge and the fake `quality` are, and what `land` makes of it.
    The defaults are a landing through the door that merges and exits 0."""

    door: Door = ROWS
    checks: tuple[forge.CheckRun, ...] = (VERDICT_RED,)
    state: str = "blocked"
    gate: bool = True
    binary: Binary = Binary.INSTALLED
    queue_rule: bool = False
    stored_run: bool = True
    pin: str = ""
    read_back_error: forge.ForgeError | None = None
    delete_error: forge.ForgeError | None = None
    status: int = 0
    refusal: str = ""
    released: bool = True
    door_runs: int = 1
    interrupts: int = 0
    cap: tuple[float, float] | None = None


@dataclass
class DoorWorld:
    case: DoorCase
    landed: LandedWorld
    quality: FakeQuality | None


def path_without_quality(directory: Path, binary: Binary) -> Path:
    """A `PATH` of git alone, where `quality` is missing or is a file that cannot run."""
    directory.mkdir()
    (directory / "git").symlink_to(REAL_GIT)
    if binary is Binary.NOT_EXECUTABLE:
        (directory / "quality").write_text("not a program\n")
    return directory


def wrapped_forge(base: FakeForge, case: DoorCase, quality: FakeQuality | None) -> FakeForge:
    """`base` as a forge with a merge queue where the case has the rule, else one that reads the
    pull request merged once the fake `quality` merged it."""
    if case.queue_rule:
        queue = QueueForge.over(base)
        queue.queue_branches = {"main"}
        return queue
    door = DoorForge.over(base)
    door.quality_door = quality
    door.read_back_error = case.read_back_error
    return door


@pytest.fixture
def world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> DoorWorld:
    case: DoorCase = request.param
    if case.cap is not None:
        monkeypatch.setattr(cmd_land_door, "INTERRUPT_AFTER_SECONDS", case.cap[0])
        monkeypatch.setattr(cmd_land_door, "KILL_GRACE_SECONDS", case.cap[1])
    quality = install(monkeypatch, tmp_path, case.door) if case.binary is Binary.INSTALLED else None
    if case.cap is not None and quality is not None:
        run_attached_on_a_cap_clock(monkeypatch, quality, *case.cap)
    if case.pin:
        track_board_config(github_clone, case.pin)
        real_git(github_clone, "push", "-q", "origin", "main")

    def arrange(client: FakeForge, head: str) -> None:
        client.quality_config = GATE if case.gate else None
        client.closes_on_merge = True
        client.delete_error = case.delete_error
        client.allowed_methods = SQUASH_ONLY
        client.readiness_by_number[NUMBER] = landing_readiness(
            head_sha=head, mergeable_state=case.state, checks=case.checks
        )

    landed = landed_world(
        github_clone, bare_remote, monkeypatch, stored_run=case.stored_run, extra_arrange=arrange
    )
    wrapped = wrapped_forge(landed.landing.forge, case, quality)
    serve_forge(monkeypatch, wrapped)
    landed.landing.forge = wrapped
    if case.binary is not Binary.INSTALLED:
        directory = path_without_quality(tmp_path / "path-without-quality", case.binary)
        monkeypatch.setenv("PATH", str(directory))
    return DoorWorld(case, landed, quality)


def observations(world: DoorWorld, result: CliRun) -> tuple[dict[str, object], dict[str, object]]:
    case, landing = world.case, world.landed.landing
    claims = store.peek_state(worktree=landing.clone, remote=str(landing.remote)).claims
    door = case.door
    ran = case.door_runs > 0
    calls = world.quality.calls() if world.quality is not None else []
    merge_commit = landing.forge.landings[NUMBER].merge_commit or ""
    prefix = (door.stdout if ran else "") + (RELEASED if case.released else "")
    observed: dict[str, object] = {
        "exit": result.status,
        "stdout start": result.stdout[: len(prefix)],
        "stdout past the release": bool(result.stdout.removeprefix(prefix)),
        "stderr": result.stderr,
        "door calls": calls,
        "direct merges": len(landing.forge.merge_calls),
        "claim kept": bool(claims),
        "branch deleted": bool(landing.forge.deleted_branches),
        "interrupts": world.quality.interrupts() if world.quality is not None else 0,
    }
    expected: dict[str, object] = {
        "exit": case.status,
        "stdout start": prefix,
        "stdout past the release": case.released,
        "stderr": (door.stderr if ran else "")
        + case.refusal.replace(HEAD, landing.head).replace(MERGE, merge_commit),
        "door calls": [["merge", f"{REPOSITORY}#{NUMBER}", "--head", landing.head]]
        * case.door_runs,
        "direct merges": 0,
        "claim kept": not case.released,
        "branch deleted": case.released,
        "interrupts": case.interrupts,
    }
    return observed, expected


class TestLandThroughTheDoor:
    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(DoorCase(), id="a-red-verdict-lands-through-the-door"),
            *(
                pytest.param(
                    DoorCase(
                        checks=checks,
                        state=state,
                        gate=gate,
                        status=2,
                        refusal=f"ERROR: pull request #{NUMBER} {sentence}\n",
                        released=False,
                        door_runs=0,
                    ),
                    id=name,
                )
                for name, checks, state, gate, sentence in (
                    (
                        "a-red-verdict-beside-another-red-check-is-no-door",
                        (BUILD_RED, VERDICT_RED),
                        "clean",
                        True,
                        "has non-successful checks: build (failure); "
                        "land only after every check succeeds",
                    ),
                    (
                        "a-red-verdict-where-the-gate-is-not-adopted-is-no-door",
                        (VERDICT_RED,),
                        "clean",
                        False,
                        "has non-successful checks: quality / verdict (failure); "
                        "land only after every check succeeds",
                    ),
                    (
                        "a-red-sonar-with-a-green-verdict-is-no-door",
                        (VERDICT_GREEN, SONAR_RED),
                        "clean",
                        True,
                        "has non-successful checks: quality / sonar (failure); "
                        "land only after every check succeeds",
                    ),
                    (
                        "a-red-verdict-beside-a-running-check-waits",
                        (VERDICT_RED, BUILD_RUNNING),
                        "clean",
                        True,
                        "has checks still running: build; wait for every check to succeed",
                    ),
                    (
                        "blocked-with-every-check-green-is-no-door",
                        (VERDICT_GREEN,),
                        "blocked",
                        True,
                        "is not mergeable (blocked)",
                    ),
                    (
                        "the-door-takes-no-state-but-clean-or-blocked",
                        (VERDICT_RED,),
                        "dirty",
                        True,
                        "is not mergeable (dirty)",
                    ),
                )
            ),
            pytest.param(
                DoorCase(checks=(VERDICT_RED, SONAR_RED)),
                id="a-red-verdict-and-a-red-sonar-land-through-the-door",
            ),
            pytest.param(
                DoorCase(pin=NOT_ALLOWED_PIN),
                id="the-door-reads-no-merge-method-pin",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout, stderr=ROWS.stderr, exit_status=1, message=ROWS.message
                    ),
                    status=2,
                    refusal=merged_through_the_door("exited 1"),
                ),
                id="a-door-that-exits-1-yet-merged-releases-then-says-so",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout, stderr=ROWS.stderr, exit_status=2, message=ROWS.message
                    ),
                    status=2,
                    refusal=merged_through_the_door("exited 2"),
                ),
                id="a-door-that-exits-2-with-the-pull-request-merged-releases-then-says-so",
            ),
            pytest.param(
                DoorCase(
                    door=Door(stdout=ROWS.stdout, stderr=ROWS.stderr, exit_status=1, merges=False),
                    status=2,
                    refusal=not_merged("exited 1"),
                    released=False,
                ),
                id="a-door-that-refuses-with-the-pull-request-open-merges-nothing",
            ),
            pytest.param(
                DoorCase(
                    door=Door(stdout=ROWS.stdout, stderr=ROWS.stderr, merges=False),
                    status=2,
                    refusal=may_still_be_merging(
                        "quality merge exited 0 and the pull request is still open"
                    ),
                    released=False,
                ),
                id="a-door-that-exits-0-with-the-pull-request-open-may-still-be-merging",
            ),
            pytest.param(
                DoorCase(
                    read_back_error=forge.ForgeTransientError("HTTP 502"),
                    status=2,
                    refusal=may_still_be_merging("HTTP 502"),
                    released=False,
                ),
                id="a-pull-request-that-cannot-be-read-after-the-door-may-still-be-merging",
            ),
            pytest.param(
                DoorCase(
                    door=replace(ROWS, exit_status=1),
                    read_back_error=forge.ForgeTransientError("HTTP 502"),
                    status=2,
                    refusal=unreadable_after_failure("exited 1", "HTTP 502"),
                    released=False,
                ),
                id="a-door-that-exits-1-and-an-unreadable-pull-request-name-the-gate",
            ),
            pytest.param(
                DoorCase(
                    delete_error=forge.ForgeError("branch protected"),
                    status=2,
                    refusal=follow_up_after_failure("delete-branch", "branch protected"),
                    released=False,
                ),
                id="a-door-that-exits-0-names-no-gate-line-when-a-later-step-fails",
            ),
            pytest.param(
                DoorCase(
                    door=replace(ROWS, exit_status=1),
                    delete_error=forge.ForgeError("branch protected"),
                    status=2,
                    refusal=follow_up_after_failure(
                        "delete-branch", "branch protected", "exited 1"
                    ),
                    released=False,
                ),
                id="a-door-that-exits-1-yet-merged-keeps-its-gate-line-when-a-later-step-fails",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout,
                        stderr=ROWS.stderr,
                        exit_status=1,
                        message=ROWS.message,
                        hang=True,
                        signal_parent=(signal.SIGTERM,),
                    ),
                    delete_error=forge.ForgeError("branch protected"),
                    status=130,
                    refusal=follow_up_after_failure(
                        "delete-branch", "branch protected", "exited 1"
                    ),
                    released=False,
                    interrupts=1,
                ),
                id="a-signalled-door-that-exits-1-yet-merged-exits-130-when-a-later-step-fails",
            ),
            pytest.param(
                DoorCase(
                    stored_run=False,
                    status=2,
                    refusal=(
                        "ERROR: #72 has no lane record (no stored runs, no --record), "
                        f"so no review is known to have judged {HEAD}\n"
                    ),
                    released=False,
                    door_runs=0,
                ),
                id="a-claim-with-no-lane-record-refuses-before-the-door",
            ),
            pytest.param(
                DoorCase(
                    queue_rule=True,
                    status=2,
                    refusal=(
                        f"ERROR: pull request #{NUMBER} cannot merge through quality merge: "
                        "main requires the merge queue\n"
                    ),
                    released=False,
                    door_runs=0,
                ),
                id="a-branch-requiring-the-merge-queue-refuses-the-door",
            ),
            pytest.param(
                DoorCase(
                    binary=Binary.MISSING,
                    status=2,
                    refusal=could_not_start("quality is not on PATH"),
                    released=False,
                    door_runs=0,
                ),
                id="a-missing-quality-refuses-before-anything-is-merged",
            ),
            pytest.param(
                DoorCase(
                    binary=Binary.NOT_EXECUTABLE,
                    status=2,
                    refusal=could_not_start("[Errno 13] Permission denied: 'quality'"),
                    released=False,
                    door_runs=0,
                ),
                id="a-quality-that-cannot-start-refuses-before-anything-is-merged",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout,
                        stderr=ROWS.stderr,
                        exit_status=1,
                        merges=False,
                        hang=True,
                        signal_parent=(signal.SIGINT, signal.SIGTERM),
                    ),
                    status=130,
                    refusal=not_merged("exited 1"),
                    released=False,
                    interrupts=1,
                ),
                id="a-signal-reaches-the-door-once-and-the-refusal-exits-130",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout,
                        stderr=ROWS.stderr,
                        message=ROWS.message,
                        hang=True,
                        signal_parent=(signal.SIGTERM,),
                    ),
                    status=130,
                    interrupts=1,
                ),
                id="a-signalled-door-that-merged-releases-and-exits-130",
            ),
            pytest.param(
                DoorCase(
                    door=Door(
                        stdout=ROWS.stdout,
                        stderr=ROWS.stderr,
                        merges=False,
                        hang=True,
                        on_interrupt=OnInterrupt.IGNORE,
                    ),
                    cap=CAP,
                    status=2,
                    refusal=KILL_LINE + not_merged(KILLED_ENDING),
                    released=False,
                    interrupts=1,
                ),
                id="a-door-the-cap-kills-names-the-runbook-and-nothing-is-merged",
            ),
            pytest.param(
                DoorCase(
                    door=CAP_KILLED_DOOR,
                    cap=CAP,
                    status=2,
                    refusal=KILL_LINE + merged_through_the_door(KILLED_ENDING),
                    interrupts=1,
                ),
                id="a-door-the-cap-kills-after-it-merged-says-so-by-signal",
            ),
            pytest.param(
                DoorCase(
                    door=replace(CAP_KILLED_DOOR, merges=False),
                    read_back_error=forge.ForgeTransientError("HTTP 502"),
                    cap=CAP,
                    status=2,
                    refusal=KILL_LINE + unreadable_after_failure(KILLED_ENDING, "HTTP 502"),
                    released=False,
                    interrupts=1,
                ),
                id="a-door-the-cap-kills-and-an-unreadable-pull-request-names-the-signal",
            ),
            pytest.param(
                DoorCase(
                    door=CAP_KILLED_DOOR,
                    delete_error=forge.ForgeError("branch protected"),
                    cap=CAP,
                    status=2,
                    refusal=KILL_LINE
                    + follow_up_after_failure("delete-branch", "branch protected", KILLED_ENDING),
                    released=False,
                    interrupts=1,
                ),
                id="a-door-the-cap-kills-after-it-merged-names-the-signal-when-a-later-step-fails",
            ),
        ],
        indirect=True,
    )
    def test_land_merges_through_the_door_or_refuses(
        self, world: DoorWorld, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: LANDCMD-79, LANDCMD-80, LANDCMD-81, LANDCMD-82, LANDCMD-83, LANDCMD-84,
        LANDCMD-85, LANDCMD-86, LANDCMD-87, LANDCMD-88, LANDCMD-90, LANDCMD-91,
        LANDCMD-92, LANDCMD-93, LANDCMD-94, LANDCMD-95, LANDCMD-96, LANDCMD-97,
        LANDCMD-98, LANDCMD-99, LANDCMD-100, LAND-69, and LANDCMD-03, LANDCMD-05,
        LANDCMD-06 as the door path leaves them."""
        capfd.readouterr()

        result = run_cli(["land", str(NUMBER), "--head", world.landed.landing.head], capfd)

        observed, expected = observations(world, result)
        assert observed == expected

    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(
                DoorCase(door=replace(ROWS, exit_status=1)), id="after-a-door-that-exited-1"
            )
        ],
        indirect=True,
    )
    def test_a_rerun_of_a_merged_pull_request_runs_no_door(
        self, world: DoorWorld, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: LANDCMD-89."""
        arguments = ["land", str(NUMBER), "--head", world.landed.landing.head]
        run_cli(arguments, capfd)

        rerun = run_cli(arguments, capfd)

        assert world.quality is not None
        assert (rerun.status, len(world.quality.calls())) == (0, 1)
