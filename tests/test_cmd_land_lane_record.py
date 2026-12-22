"""`aco land` of a claim that stores no run needs a lane record file, whatever the claim's kind
(`docs/specs/lane-record.spec.md`, "What a landing needs")."""

from dataclasses import replace
from pathlib import Path

import pytest
from adoption_world import AdoptionWorld, adopt, adopted_claim, the_forge_reads_the_branch_ready
from cli_fixtures import ADOPTED_PULL_REQUEST, run_cli
from forge_over import forge_over
from github_fixtures import (
    LaneLandingWorld,
    arrange_follow_up_failures,
    landed_world,
    serve_forge,
)
from landing_refusals import refusal_observations
from lane_record_fixtures import (
    ROUTING,
    land_arguments_with_record,
    lane_record_object,
    write_lane_record_file,
)
from lane_record_runs_world import routing_trailers_of
from queue_forge import LANDS, QueueForge

from aco import cmd_land_queue, forge, protocol

pytestmark = pytest.mark.integration


NUMBER = 12
LANE_BRANCH = "fix/lane"
FOREIGN_BODY = "No-Item: fix"


def no_lane_record(label: str, reviewed: str) -> str:
    return (
        f"{label} has no lane record (no stored runs, no --record), "
        f"so no review is known to have judged {reviewed}"
    )


@pytest.fixture
def lane(
    github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> LaneLandingWorld:
    return landed_world(github_clone, bare_remote, monkeypatch, stored_run=False).landing


def test_a_landing_of_a_claim_with_no_stored_run_and_no_record_file_refuses_before_any_write(
    lane: LaneLandingWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-100, LANDCMD-78. Example: E-LANREC-22."""
    capsys.readouterr()

    result = run_cli(["land", str(NUMBER), "--head", lane.head], capsys)

    observed, expected = refusal_observations(lane, result, no_lane_record("#72", lane.head))
    assert observed == expected


@pytest.mark.parametrize(
    "landing_world", ["lane", "issue_less_lane"], ids=["issue-claim", "issue-less-claim"]
)
def test_a_landing_with_a_record_file_merges(
    landing_world: str,
    request: pytest.FixtureRequest,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANREC-100, LANREC-102. Example: E-LANREC-22."""
    landing: LaneLandingWorld = request.getfixturevalue(landing_world)

    result = run_cli(["land", *land_arguments_with_record(tmp_path, landing.head, NUMBER)], capsys)

    assert (result.status, result.stderr, landing.forge.landings[NUMBER].merged) == (0, "", True)


def test_a_rerun_of_a_merged_pull_request_needs_no_record_file(
    lane: LaneLandingWorld, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-101, LANDCMD-78, LANREC-119 -- the rerun judges the claim nowhere and
    reads no figure from the pull request body."""
    pull_request = lane.forge.landings[NUMBER]
    lane.forge.landings[NUMBER] = replace(
        pull_request, body=f"Work-Item: #72\n\nCloses #72\n\n{ROUTING}"
    )
    arrange_follow_up_failures(lane.forge, None, "branch deletion failed")
    merged = run_cli(["land", *land_arguments_with_record(tmp_path, lane.head, NUMBER)], capsys)
    lane.forge.delete_error = None

    rerun = run_cli(["land", str(NUMBER), "--head", lane.head], capsys)

    assert (merged.status, rerun.status, rerun.stderr) == (2, 0, "")
    assert routing_trailers_of(lane.remote) == ()


def test_a_rerun_of_a_queued_pull_request_needs_no_record_file(
    lane: LaneLandingWorld, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-101, LANDCMD-78 -- the queue merges the pull request, the rerun waits."""
    monkeypatch.setattr(cmd_land_queue, "pause_between_queue_reads", [].append)
    queue = forge_over(QueueForge, lane.forge)
    queue.closes_on_merge = True
    queue.queue_branches = {"main"}
    queue.queue_states[NUMBER] = forge.QueuedPullRequest()
    queue.queue_reads = {NUMBER: [forge.QueuedPullRequest(), LANDS]}
    queue.landings[NUMBER] = replace(queue.landings[NUMBER], body="Closes #72\n\nWork-Item: #72\n")
    serve_forge(monkeypatch, queue)

    result = run_cli(["land", str(NUMBER), "--head", lane.head], capsys)

    assert (result.status, queue.landings[NUMBER].merged) == (0, True)


def test_a_claim_held_by_another_agent_refuses_for_its_holder_not_for_the_missing_record(
    lane: LaneLandingWorld, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANDCMD-78, LANDCMD-10, LANREC-100 -- the holder is judged first."""
    monkeypatch.setenv("ACO_AGENT", "Bea")

    result = run_cli(["land", str(NUMBER), "--head", lane.head], capsys)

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


def test_an_issue_less_lane_without_a_record_file_refuses_and_names_its_claim_id(
    issue_less_lane: LaneLandingWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-102, LANREC-100."""
    result = run_cli(["land", str(NUMBER), "--head", issue_less_lane.head], capsys)

    assert result.stderr == f"ERROR: {no_lane_record('landing', issue_less_lane.head)}\n"


def test_an_adopted_lane_without_a_record_file_refuses_before_any_write(
    world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-102, LANREC-100 -- `aco start --pr --no-item` stores no run."""
    world.forge.merge_remote = world.remote
    adopt(capsys).expect_success()
    the_forge_reads_the_branch_ready(world)
    claim = adopted_claim(world)
    before = world.effects()

    result = run_cli(["land", str(ADOPTED_PULL_REQUEST), "--head", world.head], capsys)

    sentence = no_lane_record(str(claim.claim_id), world.head)
    assert (result.status, result.stderr, world.effects()) == (2, f"ERROR: {sentence}\n", before)


def test_a_landing_with_a_record_file_whose_misses_exceed_its_blocking_refuses_and_merges_nothing(
    lane: LaneLandingWorld, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-49, LANREC-31. Example: E-LANREC-11."""
    approval = [{"stage": "review", "verdict": "approve", "sha": lane.head}]
    record = write_lane_record_file(
        tmp_path,
        lane_record_object(
            verdicts=approval,
            blocking={"review": 0, "gate": 0, "ci": 1, "test": 0},
            misses={"review": 0, "gate": 0, "ci": 2, "test": 0},
        ),
    )

    result = run_cli(["land", str(NUMBER), "--head", lane.head, "--record", str(record)], capsys)

    assert (result.status, result.stderr, lane.forge.landings[NUMBER].merged) == (
        2,
        f"ERROR: lane record {record} is invalid: misses.ci exceeds blocking.ci\n",
        False,
    )
