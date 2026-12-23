"""The figures a release states and the runs file it expects (`docs/specs/lane-record.spec.md`,
"Stored runs"): the stored runs when the claim has any, else the record file, else none,
against a real repository that holds the runs blobs."""

import dataclasses
import json
from pathlib import Path

import pytest
from board_fixtures import standing_active_claim
from cli_fixtures import FROZEN_CLI_NOW, real_repository_with_bare_remote
from lane_record_fixtures import (
    ROUTING,
    four,
    lane_record_object,
    release_written_of,
)
from lane_run_entries import added, begun

from aco import board_config, lane_record_file, lane_runs, protocol, release_record, store

pytestmark = pytest.mark.integration


OUTCOME = "lane_outcome: abandoned"
ABANDONED = protocol.AbandonedRelease(ROUTING)
REVIEWED = "a" * 40
BOTH_REFUSED = "{label} has stored runs, so aco computes its record from them; drop --record"


def two_chained_runs() -> tuple[lane_runs.RunEntry, ...]:
    return (
        added("run-1", "build", "review", marker="x"),
        added("run-2", "build", "review", marker="y"),
    )


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    return real_repository_with_bare_remote(tmp_path)[0]


def blob_of(repository: Path, content: bytes) -> protocol.ObjectId:
    return store.hash_blob(repository, content)


def runs_blob(repository: Path, entries: tuple[lane_runs.RunEntry, ...]) -> protocol.ObjectId:
    return blob_of(repository, lane_runs.serialize_runs(lane_runs.RunsFile(entries)))


def record_file(**changes: object) -> lane_record_file.LaneRecordFile:
    return lane_record_file.parse_record_file(json.dumps(lane_record_object(**changes)).encode())


def release(
    repository: Path,
    stored: protocol.ObjectId | None,
    *,
    record: lane_record_file.LaneRecordFile | None = None,
    lane: bool = False,
    outcome: protocol.ReleaseOutcome = ABANDONED,
) -> tuple[tuple[str, ...], protocol.ObjectId | None]:
    """The trailers and the expected runs blob of a release, abandoned with a `Routing:` line in
    its reason unless `outcome` says otherwise, of a claim whose runs file in the observation is
    `stored`."""
    claim = standing_active_claim(lane=lane)
    written = release_written_of(
        toplevel=repository,
        config=board_config.BoardConfig(),
        tip=None,
        now=FROZEN_CLI_NOW,
        claim=claim,
        outcome=outcome,
        record_file=record,
        stored_runs={} if stored is None else {claim.claim_id: stored},
    )
    assert isinstance(written.intent, protocol.ReleaseIntent)
    return written.subject.trailers, written.intent.expected_runs


def test_a_run_begun_after_an_added_one_leaves_the_build_stage_of_the_added_one(
    repository: Path,
) -> None:
    """Spec: LANREC-94."""
    entries = (added("run-1", "build", "review", marker="x"), begun("run-2"))
    stored = runs_blob(repository, entries)

    trailers, expected_runs = release(repository, stored)

    assert trailers == (OUTCOME, "lane_build: build-x/low", "lane_risk: normal")
    assert expected_runs == stored


@pytest.mark.parametrize(
    ("entries", "expected_build_trailers"),
    [
        pytest.param(
            (added("run-1", "review"), added("run-2", "review")),
            ("lane_build: none",),
            id="no-run-ran-build-writes-none",
        ),
        pytest.param(
            (added("run-1", "review"), begun("run-2")),
            (),
            id="a-lost-run-writes-no-build-trailer",
        ),
    ],
)
def test_a_release_writes_build_none_where_no_run_ran_build_and_nothing_where_a_run_is_lost(
    repository: Path,
    entries: tuple[lane_runs.RunEntry, ...],
    expected_build_trailers: tuple[str, ...],
) -> None:
    """Spec: LANREC-77, LANREC-79."""
    trailers, _expected_runs = release(repository, runs_blob(repository, entries))

    build_trailers = tuple(line for line in trailers if line.startswith("lane_build:"))
    assert build_trailers == expected_build_trailers


@pytest.mark.parametrize(
    ("outcome", "expected_land_trailers"),
    [
        pytest.param(ABANDONED, (), id="an-abandon-writes-no-landing-model"),
        pytest.param(
            protocol.MergedRelease(12),
            ("lane_land: land-y/low",),
            id="a-landing-writes-the-model",
        ),
    ],
)
def test_the_landing_model_of_complete_runs_is_written_only_where_the_lane_landed(
    repository: Path,
    outcome: protocol.ReleaseOutcome,
    expected_land_trailers: tuple[str, ...],
) -> None:
    """Spec: LANREC-80, LANREC-120."""
    stored = runs_blob(repository, two_chained_runs())

    trailers, _expected_runs = release(repository, stored, outcome=outcome)

    land_trailers = tuple(line for line in trailers if line.startswith("lane_land:"))
    assert land_trailers == expected_land_trailers


def test_the_per_stage_sums_clamp_at_999_before_the_total_which_does_not(
    repository: Path,
) -> None:
    """Spec: LANREC-90, LANREC-95."""
    entries = (
        added(
            "run-1",
            "build",
            "review",
            fix_rounds=four(600, 600, 600, 600),
            blocking=four(600, 600, 600, 600),
        ),
        added(
            "run-2",
            "build",
            "review",
            fix_rounds=four(600, 600, 600, 600),
            blocking=four(600, 600, 600, 600),
        ),
    )

    trailers, _expected_runs = release(repository, runs_blob(repository, entries))

    assert "lane_fix_rounds_review: 999" in trailers
    assert "lane_fix_rounds: 3996" in trailers
    assert "lane_blocking_review: 999" in trailers
    assert "lane_blocking: 3996" in trailers


def test_the_refusal_of_both_names_an_issue_less_lane_by_its_claim_id(repository: Path) -> None:
    """Spec: LANREC-91."""
    blob = runs_blob(repository, two_chained_runs())
    record = record_file()

    with pytest.raises(protocol.ClaimUnavailableError) as refusal:
        release(repository, blob, record=record, lane=True)

    assert str(refusal.value) == BOTH_REFUSED.format(label="cli-claim")


@pytest.mark.parametrize(
    "unreadable",
    [
        pytest.param(b'{"version": 1, "runs": "none"}', id="not-the-stored-shape"),
        pytest.param(None, id="a-blob-git-cannot-read"),
    ],
)
def test_a_runs_file_that_cannot_be_read_leaves_every_routing_figure_unknown_and_refuses_nothing(
    repository: Path, unreadable: bytes | None
) -> None:
    """Spec: LANREC-93."""
    stored = protocol.ObjectId("f" * 40) if unreadable is None else blob_of(repository, unreadable)

    trailers, expected_runs = release(repository, stored)

    assert trailers == (OUTCOME,)
    assert expected_runs == stored


NO_LANE_RECORD = (
    "{label} has no lane record (no stored runs, no --record), "
    f"so no review is known to have judged {REVIEWED}"
)


def test_a_runs_file_without_an_entry_is_no_lane_record(repository: Path) -> None:
    """Spec: LANREC-100."""
    claim = standing_active_claim()
    stored = runs_blob(repository, ())
    observed = dataclasses.replace(protocol.EMPTY_STATE, runs={claim.claim_id: stored})

    with pytest.raises(protocol.ClaimUnavailableError) as refusal:
        release_record.require_lane_record(repository, observed, claim, None, REVIEWED)

    assert str(refusal.value) == NO_LANE_RECORD.format(label="#72")
