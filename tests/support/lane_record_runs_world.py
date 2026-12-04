"""The claimed item, checkout and bare remote the `aco lane-record begin` and `add` tests run
against under both storages, registered as the pytest plugin that gives those modules their
`lane_record_runs_world` fixture (`tests/conftest.py`)."""

import dataclasses
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, complete_contract
from claim_worktrees import ISSUE, StandIn, Standing, held_by_ada, lane_held_by_ada, make_stand_in
from cli_fixtures import CliRun, real_git, run_cli, set_agent_identity_env
from lane_record_fixtures import lane_record_object, write_lane_record_file
from lane_run_entries import commit_runs_file
from store_fixtures import lane_trailers

from aco import body, checkout, lane_record_file, lane_runs, protocol, state_runs, store
from aco.routing_line import RoutingStage

TRUNK_FILES = ("src/widget.py",)
HELD_SCOPE = ("src/widget.py",)
LANE_RECORD_BRANCH = "fix/lane-record"
FIRST_RUN = "run-1"
SECOND_RUN = "run-2"
THIRD_RUN = "run-3"
OTHER_AGENT = "Bea"
LANDING_CLAIM_ID = protocol.ClaimId("landing")
END_TIP = "b" * 40
OTHER_TIP = "c" * 40
STAGES_RAN = (RoutingStage.BUILD, RoutingStage.REVIEW)
MEASURED = (
    "lane_outcome:",
    "lane_merge:",
    "lane_wall_seconds:",
    "lane_files:",
    "lane_added:",
    "lane_deleted:",
    "lane_uncovered:",
    "lane_size:",
)
SUMMED_TRAILERS = (
    "lane_build: sonnet-5.5/high",
    "lane_fix: none",
    "lane_review: opus-5.5/medium",
    "lane_test: none",
    "lane_gate: none",
    "lane_land: haiku-5.5/low",
    "lane_fix_rounds: 6",
    "lane_blocking: 8",
    "lane_experiment: builder-sonnet",
    "lane_risk: normal",
    "lane_fix_rounds_review: 2",
    "lane_fix_rounds_gate: 0",
    "lane_fix_rounds_ci: 4",
    "lane_fix_rounds_test: 0",
    "lane_blocking_review: 6",
    "lane_blocking_gate: 0",
    "lane_blocking_ci: 2",
    "lane_blocking_test: 0",
    "lane_misses_review: 0",
    "lane_misses_gate: 0",
    "lane_misses_ci: 2",
    "lane_misses_test: 0",
)
SINGLE_RUN_TRAILERS = (
    "lane_build: sonnet-5.5/high",
    "lane_fix: none",
    "lane_review: opus-5.5/medium",
    "lane_test: none",
    "lane_gate: none",
    "lane_land: haiku-5.5/low",
    "lane_fix_rounds: 3",
    "lane_blocking: 4",
    "lane_experiment: builder-sonnet",
    "lane_risk: normal",
    "lane_fix_rounds_review: 1",
    "lane_fix_rounds_gate: 0",
    "lane_fix_rounds_ci: 2",
    "lane_fix_rounds_test: 0",
    "lane_blocking_review: 3",
    "lane_blocking_gate: 0",
    "lane_blocking_ci: 1",
    "lane_blocking_test: 0",
    "lane_misses_review: 0",
    "lane_misses_gate: 0",
    "lane_misses_ci: 1",
    "lane_misses_test: 0",
)
CHAINED_TIPS = (END_TIP, OTHER_TIP, "d" * 40)
CHAINED_RUNS = (FIRST_RUN, SECOND_RUN, THIRD_RUN)


@dataclass(frozen=True)
class World:
    """A claimed item (`item` is empty for a lane claim) under one storage, the arguments that name
    its claim, the checkout a command runs in and its bare remote."""

    storage: body.Storage
    item: str
    claim_target: tuple[str, ...]
    label: str
    arguments_before_command: tuple[str, ...]
    directory: Path
    remote: Path
    scratch: Path

    def claim(self) -> protocol.ActiveClaim:
        [claim] = standing_claims_of(self)
        return claim

    def run(self, capsys: pytest.CaptureFixture[str], *command: str) -> CliRun:
        return run_cli([*self.arguments_before_command, *command], capsys)

    def commit_state(self, intent: protocol.ClaimTransitionIntent, subject: str = "test") -> None:
        observed = store.fetch_state(worktree=self.directory, remote="origin")
        store.commit_transition(
            observed=store.Observation(self.directory, "origin", observed),
            subject=store.TransitionSubject(subject),
            intent=intent,
        )

    def state_tip(self) -> str:
        return real_git(self.remote, "rev-parse", store.STATE_REF).stdout.strip()

    def stored_runs(self, claim_id: str | None = None) -> lane_runs.RunsFile | None:
        name = claim_id if claim_id is not None else self.claim().claim_id
        shown = real_git(self.remote, "show", f"{store.STATE_REF}:runs/{name}.json", check=False)
        return None if shown.returncode != 0 else lane_runs.parse_runs(shown.stdout.encode())

    def runs_files(self) -> list[str]:
        listing = real_git(self.remote, "ls-tree", "-r", "--name-only", store.STATE_REF).stdout
        return [path for path in listing.splitlines() if path.startswith("runs/")]

    def store_runs_file(self, content: bytes) -> None:
        """The claim's runs file replaced by `content`, whatever it holds."""
        claim = self.claim()
        commit_runs_file(self.directory, "origin", claim.claim_id, content, agent=claim.agent)

    def commit_message(self) -> str:
        return real_git(self.remote, "log", "-1", "--format=%B", store.STATE_REF).stdout

    def record_file(self, **changes: object) -> Path:
        return write_lane_record_file(self.scratch, lane_record_object(**changes))


def standing_claims_of(world: World) -> list[protocol.ActiveClaim]:
    state = store.fetch_state(worktree=world.directory, remote="origin")
    return list(state.claims.values())


def github_runs_world(
    stand_in: StandIn,
    bare_remote: Path,
    scratch: Path,
    standing: tuple[Standing, ...] | None = None,
) -> World:
    """Item `ISSUE` under `github`: claimed by Ada from the linked worktree the command runs in,
    unless `standing` names the live claims."""
    standpoint = stand_in(standing=held_by_ada(HELD_SCOPE) if standing is None else standing)
    return World(
        body.Storage.GITHUB,
        str(ISSUE),
        (str(ISSUE),),
        f"#{ISSUE}",
        ("--repo", REPOSITORY),
        standpoint.directory,
        bare_remote,
        scratch,
    )


def state_ref_runs_world(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    bare_remote: Path,
    scratch: Path,
    capsys: pytest.CaptureFixture[str],
    standing: tuple[Standing, ...] = (),
) -> World:
    """A minted item Ada opened a lane on under `state-ref`, beside the claims `standing` names;
    the world's directory is that lane's worktree."""
    stand_in(
        board_config=f'storage = "{body.Storage.STATE_REF.value}"\n',
        standing=standing,
        at_main=True,
    )
    minted = run_cli(
        ["item", "new", "--title", "Runs"],
        capsys,
        stdin=complete_contract("Build it.", scope=["src"], whole="the scenario claims it as one"),
    )
    item = minted.stdout.strip()
    set_agent_identity_env(monkeypatch, {checkout.ACO_AGENT_ENV: "Ada"})
    started = run_cli(["start", item, "--scope", "src"], capsys)
    [worktree_line] = [
        line for line in started.expect_success().splitlines() if line.startswith("worktree: ")
    ]
    lane = Path(worktree_line.removeprefix("worktree: "))
    monkeypatch.chdir(lane)
    return World(body.Storage.STATE_REF, item, (item,), item, (), lane, bare_remote, scratch)


@pytest.fixture(params=[body.Storage.GITHUB, body.Storage.STATE_REF], ids=["github", "state-ref"])
def lane_record_runs_world(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> World:
    stand_in: StandIn = make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    if request.param is body.Storage.GITHUB:
        return github_runs_world(stand_in, bare_remote, scratch)
    return state_ref_runs_world(monkeypatch, stand_in, bare_remote, scratch, capsys)


@pytest.fixture
def lane_record_lane_world(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    github_clone: Path,
    bare_remote: Path,
) -> World:
    """The issue-less lane `LANE_RECORD_BRANCH`, claimed by Ada, whose claim `--branch` names."""
    stand_in: StandIn = make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)
    standpoint = stand_in(
        branch=LANE_RECORD_BRANCH, standing=lane_held_by_ada(LANE_RECORD_BRANCH, HELD_SCOPE)
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return World(
        body.Storage.GITHUB,
        "",
        ("--branch", LANE_RECORD_BRANCH),
        f"lane {LANE_RECORD_BRANCH}",
        ("--repo", REPOSITORY),
        standpoint.directory,
        bare_remote,
        scratch,
    )


def stale_runs_sentence(label: str) -> str:
    """The refusal of a command whose claim's runs file changed after the command read it."""
    return (
        f"the stored runs of {label} were written since this command read them; "
        "run the same command again"
    )


def routing_trailers_of(remote: Path) -> tuple[str, ...]:
    """The figures the release commit at the tip of `remote`'s state ref states beyond the
    measured lines."""
    return tuple(line for line in lane_trailers(remote) if not line.startswith(MEASURED))


def record_stating(**changes: object) -> lane_record_file.LaneRecordFile:
    """The lane record file of `lane_record_object` with `changes`, parsed; a change to `None`
    leaves the field out."""
    content = lane_record_object(**changes)
    stated = {name: value for name, value in content.items() if value is not None}
    return lane_record_file.parse_record_file(json.dumps(stated).encode())


def chained_runs(*records: lane_record_file.LaneRecordFile | None) -> lane_runs.RunsFile:
    """Runs that each follow the one before and ran `STAGES_RAN` with their record; a run whose
    record is `None` is begun and not added."""
    entries: list[lane_runs.RunEntry] = []
    start_tip: str | None = None
    for position, record in enumerate(records):
        end_tip = CHAINED_TIPS[position]
        added = None if record is None else lane_runs.RunAdded(end_tip, STAGES_RAN, record)
        entries.append(lane_runs.RunEntry(CHAINED_RUNS[position], start_tip, True, added))
        start_tip = end_tip
    return lane_runs.RunsFile(tuple(entries))


def two_chained_runs(
    verdicts: Sequence[dict[str, str]] | None = None,
) -> lane_runs.RunsFile:
    """Two runs that ran `STAGES_RAN` with the record of `lane_record_object` (its verdicts
    replaced by `verdicts` where given), the second following the first."""
    record = record_stating() if verdicts is None else record_stating(verdicts=list(verdicts))
    return chained_runs(record, record)


def a_run_stored_late(
    directory: Path, remote: Path | str, claim_id: protocol.ClaimId, run: str
) -> Callable[[], None]:
    """A write that adds a copy of the stored first run as the run `run`."""

    def write() -> None:
        observed = store.fetch_state(worktree=directory, remote=str(remote))
        stored = lane_runs.parse_runs(state_runs.read_runs_file(directory, observed.runs[claim_id]))
        late = dataclasses.replace(stored.runs[0], run=run)
        content = lane_runs.serialize_runs(lane_runs.RunsFile((*stored.runs, late)))
        commit_runs_file(directory, remote, claim_id, content)

    return write


def race_before_the_push(monkeypatch: pytest.MonkeyPatch, competing: Callable[[], None]) -> None:
    """`competing` lands between the command's read of the state and its next push."""
    real_commit_transition = store.commit_transition

    def commit_after_a_competing_write(
        *,
        observed: store.Observation,
        subject: store.TransitionSubject,
        intent: protocol.ClaimTransitionIntent,
    ) -> protocol.ClaimState:
        monkeypatch.setattr(store, "commit_transition", real_commit_transition)
        competing()
        return real_commit_transition(observed=observed, subject=subject, intent=intent)

    monkeypatch.setattr(store, "commit_transition", commit_after_a_competing_write)


def commit_on(directory: Path, name: str) -> str:
    """One commit adding `name` to the checkout at `directory`; its sha."""
    (directory / name).write_text(f"{name}\n")
    real_git(directory, "add", name)
    real_git(directory, "commit", "-q", "-m", f"add {name}")
    return real_git(directory, "rev-parse", "HEAD").stdout.strip()


def begin_arguments(world: World, run: str = FIRST_RUN, *flags: str) -> tuple[str, ...]:
    return ("lane-record", "begin", *world.claim_target, "--run", run, *flags)


def add_arguments(
    world: World,
    run: str = FIRST_RUN,
    *,
    file: Path | None = None,
    end_tip: str = END_TIP,
    stages: tuple[RoutingStage, ...] = STAGES_RAN,
    flags: tuple[str, ...] = (),
) -> tuple[str, ...]:
    record = file if file is not None else world.record_file()
    return (
        "lane-record",
        "add",
        *world.claim_target,
        str(record),
        "--run",
        run,
        "--end-tip",
        end_tip,
        "--ran",
        *stages,
        *flags,
    )
