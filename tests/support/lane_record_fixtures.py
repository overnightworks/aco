"""The lane record of a release run against an in-memory store."""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from aco import board_config, forge, lane_record_file, protocol, release_record, store
from aco.lane_record import FindingStage, StageCounts
from aco.routing_stage import RoutingStage
from aco.session import RunContext

LANE_BRANCH = "docs/tidy-readme"
ROUTING = (
    "Routing: build sonnet-5.5/high; fix none; review opus-5.5/medium; test sonnet-5.5/medium; "
    "gate none; land haiku-5.5/low. Fix rounds: 1. Experiment: builder-sonnet. "
    "Blocking: a red check → ci"
)


def stub_lane_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """An in-memory store holds no state-ref commit, and a faked git answers no commit read,
    so its releases carry no lane record; `test_lane_record.py` drives the real one."""

    def plain_write(
        _context: object,
        claim: protocol.ActiveClaim,
        _outcome: protocol.ReleaseOutcome,
        _evidence: release_record.ReleaseEvidence,
        intent: protocol.ReleaseIntent | protocol.LandingIntent,
    ) -> release_record.ReleaseWrite:
        subject = store.transition_subject("release", claim.identity, claim.branch)
        return release_record.ReleaseWrite(subject, intent)

    monkeypatch.setattr(release_record, "release_write", plain_write)


def release_written_of(
    *,
    toplevel: Path,
    config: board_config.BoardConfig,
    tip: str | None,
    now: datetime,
    claim: protocol.ActiveClaim,
    outcome: protocol.ReleaseOutcome,
    verified_merge: str | None = None,
    item: forge.ItemReference | None = None,
    record_file: lane_record_file.LaneRecordFile | None = None,
    stored_runs: Mapping[str, protocol.ObjectId] | None = None,
) -> release_record.ReleaseWrite:
    """What `release_write` writes for the release of `claim`, whose observation holds the
    runs blobs of `stored_runs` by claim id (none by default); its context holds no forge, so a
    read of one fails the test."""
    context = SimpleNamespace(
        toplevel=toplevel,
        config=config,
        configured_canonical_remote="origin",
        observation=SimpleNamespace(tip=tip, runs=stored_runs or {}),
        now=lambda: now,
    )
    evidence = release_record.ReleaseEvidence(verified_merge, item, record_file)
    intent = protocol.ReleaseIntent(
        claim_id=claim.claim_id,
        agent=claim.agent,
        role=claim.role,
        outcome=outcome,
        operation_id="op-release",
    )

    return release_record.release_write(cast(RunContext, context), claim, outcome, evidence, intent)


def release_trailers_of(
    *,
    toplevel: Path,
    config: board_config.BoardConfig,
    tip: str | None,
    now: datetime,
    claim: protocol.ActiveClaim,
    outcome: protocol.ReleaseOutcome,
    verified_merge: str | None = None,
    item: forge.ItemReference | None = None,
) -> tuple[str, ...]:
    """The trailers a release of `claim` that stores no runs writes."""
    return release_written_of(
        toplevel=toplevel,
        config=config,
        tip=tip,
        now=now,
        claim=claim,
        outcome=outcome,
        verified_merge=verified_merge,
        item=item,
    ).subject.trailers


JUDGED_SHA = "c" * 40
UNKNOWN = None


def marked(marker: str) -> dict[str, str]:
    """The stage slots of one stated record, every choice carrying `marker`."""
    return {stage: f"{stage}-{marker}/low" for stage in RoutingStage}


def four(review: int, gate: int, ci: int, test: int) -> dict[str, int]:
    """The four finding-stage counts of a record."""
    return {"review": review, "gate": gate, "ci": ci, "test": test}


def lane_record_object(**changes: object) -> dict[str, object]:
    """A valid lane record file's content, one top-level field replaced by each change."""
    record: dict[str, object] = {
        "version": 1,
        "stages": {
            "build": "sonnet-5.5/high",
            "fix": "none",
            "review": "opus-5.5/medium",
            "test": "sonnet-5.5/medium",
            "gate": "none",
            "land": "haiku-5.5/low",
        },
        "fix_rounds": {"review": 1, "gate": 0, "ci": 2, "test": 0},
        "blocking": {"review": 3, "gate": 0, "ci": 1, "test": 0},
        "misses": {"review": 0, "gate": 0, "ci": 1, "test": 0},
        "verdicts": [
            {"stage": "review", "verdict": "revise", "sha": "b" * 40},
            {"stage": "review", "verdict": "approve", "sha": JUDGED_SHA},
        ],
        "risk": "normal",
        "experiment": "builder-sonnet",
    }
    return {**record, **changes}


def write_lane_record_file(directory: Path, content: object) -> Path:
    """`content` as the JSON file `directory/lane-record.json`, which is returned."""
    path = directory / "lane-record.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


LANE_RECORD_TRAILERS = (
    "lane_build: sonnet-5.5/high",
    "lane_fix: none",
    "lane_review: opus-5.5/medium",
    "lane_test: sonnet-5.5/medium",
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


def stated_verdict(outcome: str, sha: str = "{head}", stage: str = "review") -> dict[str, str]:
    """One entry of a record's `verdicts`; `{head}` stands for the reviewed head until
    `verdicts_on` names it."""
    return {"stage": stage, "verdict": outcome, "sha": sha}


def verdicts_on(head: str, stated: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    """The `stated` verdicts of a lane whose reviewed head is `head`."""
    return [{**entry, "sha": entry["sha"].format(head=head)} for entry in stated]


OTHER_SHA = "d" * 40
NO_VERDICT = "the lane record states no review or gate verdict, so it judged no head to land"
_APPROVED = stated_verdict("approve")
_TEST_PASSED = stated_verdict("approve", stage="test")

# The verdict lists a landing takes, a record file's and stored runs' alike.
VERDICTS_THAT_LAND = {
    "an-approval": [_APPROVED],
    "a-passed-test-after-the-approval": [_APPROVED, _TEST_PASSED],
    "a-failed-test-after-the-approval": [_APPROVED, stated_verdict("revise", stage="test")],
    "a-test-of-another-commit-after-the-approval": [
        _APPROVED,
        stated_verdict("approve", OTHER_SHA, "test"),
    ],
    "a-gate-approval-after-the-test": [
        _APPROVED,
        _TEST_PASSED,
        stated_verdict("approve", stage="gate"),
    ],
}

# The verdict lists a landing refuses, each with its sentence.
VERDICTS_THAT_REFUSE = {
    "a-review-revision": (
        [stated_verdict("approve", OTHER_SHA), stated_verdict("revise")],
        "the lane record's last review or gate verdict is revise at review, not approve",
    ),
    "a-gate-revision": (
        [_APPROVED, stated_verdict("revise", stage="gate")],
        "the lane record's last review or gate verdict is revise at gate, not approve",
    ),
    "an-approval-of-another-commit": (
        [stated_verdict("approve", OTHER_SHA)],
        f"the lane record's last review or gate verdict judged {OTHER_SHA}, "
        "not the reviewed {head}",
    ),
    "a-passed-test-alone": ([_TEST_PASSED], NO_VERDICT),
    "a-passed-test-after-an-approval-of-another-commit": (
        [stated_verdict("approve", OTHER_SHA), _TEST_PASSED],
        f"the lane record's last review or gate verdict judged {OTHER_SHA}, "
        "not the reviewed {head}",
    ),
    "a-passed-test-after-a-review-revision": (
        [stated_verdict("revise"), _TEST_PASSED],
        "the lane record's last review or gate verdict is revise at review, not approve",
    ),
    "a-passed-test-after-a-gate-revision": (
        [stated_verdict("revise", stage="gate"), _TEST_PASSED],
        "the lane record's last review or gate verdict is revise at gate, not approve",
    ),
    "a-gate-revision-after-a-passed-test": (
        [_APPROVED, _TEST_PASSED, stated_verdict("revise", stage="gate")],
        "the lane record's last review or gate verdict is revise at gate, not approve",
    ),
}


def approving_record_file(directory: Path, head: str) -> Path:
    """A valid lane record file in `directory` whose last verdict approves `head`."""
    approval = [stated_verdict("approve", head)]
    return write_lane_record_file(directory, lane_record_object(verdicts=approval))


def land_arguments_with_record(directory: Path, head: str, pull_request: int) -> list[str]:
    """The arguments after `aco land` for `pull_request` at `head`, with a lane record file in
    `directory` approving it, for a lane whose claim stores no run."""
    record = approving_record_file(directory, head)
    return [str(pull_request), "--head", head, "--record", str(record)]


def stage_counts(
    fix_rounds: tuple[int, int, int, int],
    blocking: tuple[int, int, int, int],
    misses: tuple[int, int, int, int] | None,
) -> dict[FindingStage, StageCounts]:
    return {
        stage: StageCounts(
            fix_rounds[position], blocking[position], misses[position] if misses else None
        )
        for position, stage in enumerate(FindingStage)
    }
