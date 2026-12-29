"""`aco land` of a claim that stores no run has no lane record, whatever the claim's kind
(`docs/specs/lane-record.spec.md`, "What a landing needs")."""

from dataclasses import replace
from pathlib import Path

import pytest
from adoption_world import AdoptionWorld, adopt, adopted_claim, the_forge_reads_the_branch_ready
from cli_fixtures import ADOPTED_PULL_REQUEST, run_cli
from forge_over import forge_over
from github_fixtures import (
    LaneLandingWorld,
    landed_world,
    serve_forge,
)
from landing_refusals import refusal_observations
from lane_record_fixtures import ROUTING, no_stored_run
from lane_record_runs_world import LANDING_CLAIM_ID, routing_trailers_of
from lane_run_entries import commit_runs_file
from queue_forge import LANDS, QueueForge

from aco import cmd_land_queue, forge, protocol
from aco.board_config import MergeMethod

pytestmark = pytest.mark.integration


NUMBER = 12
LANE_BRANCH = "fix/lane"
FOREIGN_BODY = "No-Item: fix"


def test_a_landing_of_a_claim_with_no_stored_run_refuses_before_any_write(
    landing_without_runs: LaneLandingWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-100, LANDCMD-78. Example: E-LANREC-22."""
    capsys.readouterr()

    result = run_cli(["land", str(NUMBER), "--head", landing_without_runs.head], capsys)

    observed, expected = refusal_observations(
        landing_without_runs, result, no_stored_run("#72", landing_without_runs.head)
    )
    assert observed == expected


@pytest.mark.parametrize(
    "runs_file",
    [
        pytest.param(None, id="no-runs-file"),
        pytest.param(b'{"version": 1, "runs": []}', id="a-runs-file-without-an-entry"),
    ],
)
def test_a_rerun_of_a_merged_pull_request_needs_no_stored_run(
    landing_without_runs: LaneLandingWorld,
    runs_file: bytes | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANREC-101, LANDCMD-78, LANREC-119 -- the rerun judges the claim nowhere and
    reads no figure from the pull request body."""
    pull_request = landing_without_runs.forge.landings[NUMBER]
    landing_without_runs.forge.landings[NUMBER] = replace(
        pull_request, body=f"Work-Item: #72\n\nCloses #72\n\n{ROUTING}"
    )
    if runs_file is not None:
        commit_runs_file(
            landing_without_runs.clone, landing_without_runs.remote, LANDING_CLAIM_ID, runs_file
        )
    landing_without_runs.forge.merge_landing(
        NUMBER,
        head_sha=landing_without_runs.head,
        method=MergeMethod.SQUASH,
        title="landing",
        body=f"Closes #72\n\n{ROUTING}\nWork-Item: #72\n",
    )

    rerun = run_cli(["land", str(NUMBER), "--head", landing_without_runs.head], capsys)

    assert (rerun.status, rerun.stderr) == (0, "")
    assert routing_trailers_of(landing_without_runs.remote) == ()


def test_a_rerun_of_a_queued_pull_request_needs_no_stored_run(
    landing_without_runs: LaneLandingWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANREC-101, LANDCMD-78 -- the queue merges the pull request, the rerun waits."""
    monkeypatch.setattr(cmd_land_queue, "pause_between_queue_reads", list[float]().append)
    queue = forge_over(QueueForge, landing_without_runs.forge)
    queue.closes_on_merge = True
    queue.queue_branches = {"main"}
    queue.queue_states[NUMBER] = forge.QueuedPullRequest()
    queue.queue_reads = {NUMBER: [forge.QueuedPullRequest(), LANDS]}
    queue.landings[NUMBER] = replace(queue.landings[NUMBER], body="Closes #72\n\nWork-Item: #72\n")
    serve_forge(monkeypatch, queue)

    result = run_cli(["land", str(NUMBER), "--head", landing_without_runs.head], capsys)

    assert (result.status, queue.landings[NUMBER].merged) == (0, True)


def test_a_claim_held_by_another_agent_refuses_for_its_holder_not_for_the_missing_record(
    landing_without_runs: LaneLandingWorld,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-78, LANDCMD-10, LANREC-100 -- the holder is judged first."""
    monkeypatch.setenv("ACO_AGENT", "Bea")

    result = run_cli(["land", str(NUMBER), "--head", landing_without_runs.head], capsys)

    assert (result.status, result.stderr.startswith("ERROR: only the original claimant")) == (
        2,
        True,
    )


@pytest.fixture
def issue_less_lane(
    github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> LaneLandingWorld:
    return landed_world(
        github_clone,
        bare_remote,
        monkeypatch,
        identity=protocol.LaneIdentity(),
        branch=LANE_BRANCH,
        body=FOREIGN_BODY,
        stored_run=False,
    ).landing


def test_an_issue_less_lane_without_a_stored_run_refuses_and_names_its_claim_id(
    issue_less_lane: LaneLandingWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-102, LANREC-100."""
    result = run_cli(["land", str(NUMBER), "--head", issue_less_lane.head], capsys)

    assert result.stderr == f"ERROR: {no_stored_run('landing', issue_less_lane.head)}\n"


def test_an_adopted_lane_without_a_stored_run_refuses_before_any_write(
    world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-102, LANREC-100 -- `aco start --pr --no-item` stores no run."""
    world.forge.merge_remote = world.remote
    adopt(capsys).expect_success()
    the_forge_reads_the_branch_ready(world)
    claim = adopted_claim(world)
    before = world.effects()

    result = run_cli(["land", str(ADOPTED_PULL_REQUEST), "--head", world.head], capsys)

    sentence = no_stored_run(str(claim.claim_id), world.head)
    assert (result.status, result.stderr, world.effects()) == (2, f"ERROR: {sentence}\n", before)
