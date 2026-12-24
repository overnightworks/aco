"""`aco land --record FILE` lands with the record file's figures, or refuses before it merges."""

from dataclasses import replace
from pathlib import Path

import pytest
from cli_fixtures import run_cli
from github_fixtures import MERGE_COMMIT_SHA, LaneLandingWorld, landed_world
from landing_refusals import refusal_observations
from lane_record_fixtures import (
    LANE_RECORD_TRAILERS,
    NO_VERDICT,
    VERDICTS_THAT_LAND,
    VERDICTS_THAT_REFUSE,
    lane_record_object,
    stated_verdict,
    verdicts_on,
    write_lane_record_file,
)
from store_fixtures import lane_trailers

pytestmark = pytest.mark.integration


@pytest.fixture
def lane(
    github_clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch
) -> LaneLandingWorld:
    return landed_world(github_clone, bare_remote, monkeypatch, stored_run=False).landing


@pytest.mark.parametrize("stated", VERDICTS_THAT_LAND.values(), ids=VERDICTS_THAT_LAND)
def test_a_landing_with_a_record_writes_the_record_s_trailers(
    lane: LaneLandingWorld,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    stated: list[dict[str, str]],
) -> None:
    """Spec: LANREC-42, LANREC-43, LANREC-122."""
    verdicts = verdicts_on(lane.head, stated)
    record = write_lane_record_file(tmp_path, lane_record_object(verdicts=verdicts))

    result = run_cli(["land", "12", "--head", lane.head, "--record", str(record)], capsys)

    trailers = lane_trailers(lane.remote)
    assert (result.status, result.stderr) == (0, "")
    assert trailers[:1] == ("lane_outcome: landed",)
    assert trailers[-len(LANE_RECORD_TRAILERS) :] == LANE_RECORD_TRAILERS


@pytest.mark.parametrize("merged", [False, True], ids=["first-run", "rerun"])
@pytest.mark.parametrize(
    ("stated", "sentence"), VERDICTS_THAT_REFUSE.values(), ids=VERDICTS_THAT_REFUSE
)
def test_a_landing_whose_record_approves_no_reviewed_head_refuses_before_any_write(
    lane: LaneLandingWorld,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    stated: list[dict[str, str]],
    sentence: str,
    merged: bool,
) -> None:
    """Spec: LANREC-38, LANREC-39, LANREC-40, LANREC-44, LANREC-122 -- nothing is written."""
    verdicts = verdicts_on(lane.head, stated)
    record = write_lane_record_file(tmp_path, lane_record_object(verdicts=verdicts))
    if merged:
        landing = lane.forge.landings[12]
        lane.forge.landings[12] = replace(landing, merge_commit=MERGE_COMMIT_SHA)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", lane.head, "--record", str(record)], capsys)

    observed, expected = refusal_observations(lane, result, sentence.format(head=lane.head))
    assert observed == expected


def test_a_landing_whose_record_holds_no_verdict_refuses_before_any_write(
    lane: LaneLandingWorld, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-39, LANREC-40."""
    record = write_lane_record_file(tmp_path, lane_record_object(verdicts=[]))

    result = run_cli(["land", "12", "--head", lane.head, "--record", str(record)], capsys)

    observed, expected = refusal_observations(lane, result, NO_VERDICT)
    assert observed == expected


def test_a_landing_whose_record_is_malformed_refuses_before_any_write(
    lane: LaneLandingWorld, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-31, LANREC-40."""
    record = write_lane_record_file(tmp_path, lane_record_object(version=2))

    result = run_cli(["land", "12", "--head", lane.head, "--record", str(record)], capsys)

    sentence = f"lane record {record} is invalid: version 2 is unknown; this aco reads version 1"
    observed, expected = refusal_observations(lane, result, sentence)
    assert observed == expected


@pytest.mark.parametrize("merged", [False, True], ids=["first-run", "rerun"])
def test_a_landing_whose_record_states_no_risk_class_refuses_before_any_write(
    lane: LaneLandingWorld,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    merged: bool,
) -> None:
    """Spec: LANREC-99, LANREC-40, LANDCMD-77. Example: E-LANREC-21. Nothing is merged, deleted
    or written, a rerun of a merged pull request included."""
    content = lane_record_object(verdicts=[stated_verdict("approve", lane.head, "gate")])
    del content["risk"]
    record = write_lane_record_file(tmp_path, content)
    if merged:
        landing = lane.forge.landings[12]
        lane.forge.landings[12] = replace(landing, merge_commit=MERGE_COMMIT_SHA)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", lane.head, "--record", str(record)], capsys)

    sentence = "the lane record states no risk class; record risk as material or normal"
    observed, expected = refusal_observations(lane, result, sentence)
    assert observed == expected
