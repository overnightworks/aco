"""`aco stats` figures by stage choice and lanes with a miss (`docs/specs/stats.spec.md`, STATS-33
to STATS-46) through the real CLI over a real state ref that holds recorded releases."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from cli_fixtures import forbid_forge_resolution
from lane_record_fixtures import stage_counts
from store_fixtures import (
    at,
    publish_claims_from_a_second_clone,
    push_release_commits,
    stats,
    total,
)

from aco.lane_record import LaneOutcome, LaneRecord, Sample
from aco.routing_stage import RoutingFigures, RoutingStage

pytestmark = pytest.mark.integration


UNUSED_TAG = "tag:unused"
DECEMBER = "2026-12-10..2026-12-13"

EXPECTED_TEXT = [
    "A 2026-12-10..2026-12-13: lanes 4 (landed 3, abandoned 1)",
    "  wall_seconds: median 50, n 4, unknown 0",
    "  fix_rounds: median 1.5, n 4, unknown 0",
    "  blocking: median 1.5, n 4, unknown 0",
    "  files: median unknown, n 0, unknown 4",
    "  added: median unknown, n 0, unknown 4",
    "  deleted: median unknown, n 0, unknown 4",
    "  build: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0",
    "  fix: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0",
    "  review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0",
    "  test: none 2, sonnet-5.5/medium 2, unknown 0",
    "  gate: none 2, opus-5.5/high 2, unknown 0",
    "  land: haiku-5.5/low 4, unknown 0",
    "  risk normal: lanes 4 (landed 3, abandoned 1)",
    "    lanes_build: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0",
    "    fix_rounds_build sonnet-5.5/medium: total 5, n 3, unknown 0",
    "    misses_build sonnet-5.5/medium: total 2, n 2, unknown 1",
    "    lanes_with_miss_build sonnet-5.5/medium: total 2, n 2, unknown 1",
    "    lanes_with_miss_not_ci_build sonnet-5.5/medium: total 2, n 2, unknown 1",
    "    blocking_build sonnet-5.5/medium: total 6, n 3, unknown 0",
    "    leak_build sonnet-5.5/medium: total 1, n 1, unknown 1",
    "    fix_rounds_build sonnet-5.5/high: total 1, n 1, unknown 0",
    "    misses_build sonnet-5.5/high: total 1, n 1, unknown 0",
    "    lanes_with_miss_build sonnet-5.5/high: total 1, n 1, unknown 0",
    "    lanes_with_miss_not_ci_build sonnet-5.5/high: total 0, n 1, unknown 0",
    "    blocking_build sonnet-5.5/high: total 1, n 1, unknown 0",
    "    leak_build sonnet-5.5/high: total 0, n 1, unknown 0",
    "    lanes_fix: sonnet-5.5/medium 3, sonnet-5.5/high 1, unknown 0",
    "    fix_rounds_fix sonnet-5.5/medium: total 4, n 3, unknown 0",
    "    misses_fix sonnet-5.5/medium: total 3, n 3, unknown 0",
    "    lanes_with_miss_fix sonnet-5.5/medium: total 3, n 3, unknown 0",
    "    lanes_with_miss_not_ci_fix sonnet-5.5/medium: total 2, n 3, unknown 0",
    "    blocking_fix sonnet-5.5/medium: total 5, n 3, unknown 0",
    "    leak_fix sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    fix_rounds_fix sonnet-5.5/high: total 2, n 1, unknown 0",
    "    misses_fix sonnet-5.5/high: total unknown, n 0, unknown 1",
    "    lanes_with_miss_fix sonnet-5.5/high: total unknown, n 0, unknown 1",
    "    lanes_with_miss_not_ci_fix sonnet-5.5/high: total unknown, n 0, unknown 1",
    "    blocking_fix sonnet-5.5/high: total 2, n 1, unknown 0",
    "    leak_fix sonnet-5.5/high: total unknown, n 0, unknown 1",
    "    fix_rounds_review: total 3, n 4, unknown 0",
    "    misses_review: total 0, n 3, unknown 1",
    "    lanes_review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0",
    "    fix_rounds_review sonnet-5.5/high: total 3, n 3, unknown 0",
    "    misses_review sonnet-5.5/high: total 0, n 2, unknown 1",
    "    lanes_with_miss_review sonnet-5.5/high: total 2, n 2, unknown 1",
    "    lanes_with_miss_not_ci_review sonnet-5.5/high: total 1, n 2, unknown 1",
    "    blocking_review sonnet-5.5/high: total 4, n 3, unknown 0",
    "    leak_review sonnet-5.5/high: total 1, n 2, unknown 1",
    "    fix_rounds_review opus-5.5/medium: total 0, n 1, unknown 0",
    "    misses_review opus-5.5/medium: total 0, n 1, unknown 0",
    "    lanes_with_miss_review opus-5.5/medium: total 1, n 1, unknown 0",
    "    lanes_with_miss_not_ci_review opus-5.5/medium: total 1, n 1, unknown 0",
    "    blocking_review opus-5.5/medium: total 0, n 1, unknown 0",
    "    leak_review opus-5.5/medium: total unknown, n 0, unknown 0",
    "    fix_rounds_gate: total 1, n 4, unknown 0",
    "    misses_gate: total 1, n 3, unknown 1",
    "    lanes_gate: none 2, opus-5.5/high 2, unknown 0",
    "    fix_rounds_gate none: total 0, n 2, unknown 0",
    "    misses_gate none: total 0, n 1, unknown 1",
    "    lanes_with_miss_gate none: total 1, n 1, unknown 1",
    "    lanes_with_miss_not_ci_gate none: total 1, n 1, unknown 1",
    "    blocking_gate none: total 0, n 2, unknown 0",
    "    leak_gate none: total unknown, n 0, unknown 1",
    "    fix_rounds_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    misses_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    lanes_with_miss_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    lanes_with_miss_not_ci_gate opus-5.5/high: total 0, n 2, unknown 0",
    "    blocking_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    leak_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    fix_rounds_ci: total 1, n 4, unknown 0",
    "    misses_ci: total 1, n 3, unknown 1",
    "    fix_rounds_test: total 1, n 4, unknown 0",
    "    misses_test: total 1, n 3, unknown 1",
    "    lanes_test: none 2, sonnet-5.5/medium 2, unknown 0",
    "    fix_rounds_test none: total 0, n 2, unknown 0",
    "    misses_test none: total 0, n 1, unknown 1",
    "    lanes_with_miss_test none: —",
    "    lanes_with_miss_not_ci_test none: —",
    "    blocking_test none: total 0, n 2, unknown 0",
    "    leak_test none: total 0, n 1, unknown 1",
    "    fix_rounds_test sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    misses_test sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    lanes_with_miss_test sonnet-5.5/medium: —",
    "    lanes_with_miss_not_ci_test sonnet-5.5/medium: —",
    "    blocking_test sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    leak_test sonnet-5.5/medium: total 1, n 1, unknown 0",
    "    lanes_with_miss: total 3, n 3, unknown 1",
    "    lanes_with_miss_not_ci: total 2, n 3, unknown 1",
    "    sample: taken 2, none 1, unknown 1",
    "    leak: total 1, n 2, unknown 1",
    "    recuts: total unknown, n 0, unknown 4",
    "B tag:unused: lanes 0 (landed 0, abandoned 0)",
    "  wall_seconds: median unknown, n 0, unknown 0",
    "  fix_rounds: median unknown, n 0, unknown 0",
    "  blocking: median unknown, n 0, unknown 0",
    "  files: median unknown, n 0, unknown 0",
    "  added: median unknown, n 0, unknown 0",
    "  deleted: median unknown, n 0, unknown 0",
    "  build: unknown 0",
    "  fix: unknown 0",
    "  review: unknown 0",
    "  test: unknown 0",
    "  gate: unknown 0",
    "  land: unknown 0",
]


def december_lane(
    day: str,
    outcome: LaneOutcome,
    wall_seconds: int,
    choices: tuple[str, str, str],
    counts: tuple[
        tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int] | None
    ],
    *,
    build: str = "sonnet-5.5/medium",
    fix: str = "sonnet-5.5/medium",
    sample: Sample | None = None,
) -> tuple[int, LaneRecord]:
    """A `normal` lane released on `day` that states `choices` for review, gate and test, and
    `build`, `fix` and `sample`."""
    review, gate, test = choices
    fix_rounds, blocking, misses = counts
    stages = {
        RoutingStage.BUILD: build,
        RoutingStage.FIX: fix,
        RoutingStage.REVIEW: review,
        RoutingStage.TEST: test,
        RoutingStage.GATE: gate,
        RoutingStage.LAND: "haiku-5.5/low",
    }
    return at(f"{day}T12:00:00"), LaneRecord(
        outcome,
        wall_seconds=wall_seconds,
        routing=RoutingFigures(stages, sum(fix_rounds), sum(blocking), "x"),
        risk="normal",
        counts=stage_counts(fix_rounds, blocking, misses),
        sample=sample,
    )


def record_lanes(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    lanes: list[tuple[int, LaneRecord]],
) -> None:
    forbid_forge_resolution(monkeypatch)
    publish_claims_from_a_second_clone(clone, bare_remote, ())
    push_release_commits(monkeypatch, clone, bare_remote, lanes)


@pytest.fixture
def choice_lanes(clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The four lanes of E-STATS-07."""
    record_lanes(
        clone,
        bare_remote,
        monkeypatch,
        [
            december_lane(
                "2026-12-10",
                LaneOutcome.LANDED,
                90,
                ("sonnet-5.5/high", "opus-5.5/high", "sonnet-5.5/medium"),
                ((1, 1, 0, 0), (2, 1, 0, 0), (0, 1, 0, 0)),
                sample=Sample.TAKEN,
            ),
            december_lane(
                "2026-12-11",
                LaneOutcome.LANDED,
                60,
                ("opus-5.5/medium", "none", "sonnet-5.5/medium"),
                ((0, 0, 0, 1), (0, 0, 0, 1), (0, 0, 0, 1)),
                sample=Sample.NONE,
            ),
            december_lane(
                "2026-12-12",
                LaneOutcome.LANDED,
                40,
                ("sonnet-5.5/high", "opus-5.5/high", "none"),
                ((0, 0, 1, 0), (0, 0, 1, 0), (0, 0, 1, 0)),
                build="sonnet-5.5/high",
                sample=Sample.TAKEN,
            ),
            december_lane(
                "2026-12-13",
                LaneOutcome.ABANDONED,
                30,
                ("sonnet-5.5/high", "none", "none"),
                ((2, 0, 0, 0), (2, 0, 0, 0), None),
                fix="sonnet-5.5/high",
            ),
        ],
    )


def test_text_prints_each_choice_of_review_gate_and_test_with_the_lanes_with_a_miss(
    choice_lanes: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-33, STATS-34, STATS-35, STATS-36, STATS-37, STATS-38, STATS-39.
    Example: E-STATS-07."""
    status, stdout, stderr = stats(capsys, DECEMBER, UNUSED_TAG)

    assert (status, stderr) == (0, "")
    assert stdout.splitlines() == EXPECTED_TEXT


def test_json_carries_the_choices_and_the_lanes_with_a_miss(
    choice_lanes: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-35, STATS-36, STATS-37, STATS-40, STATS-41, STATS-44, STATS-45.
    Example: E-STATS-07."""
    status, stdout, stderr = stats(capsys, DECEMBER, UNUSED_TAG, "--json")

    block = json.loads(stdout)["a"]["risks"][0]
    assert (status, stderr) == (0, "")
    assert block["lanes_with_miss"] == total(3, 3, 1)
    assert block["lanes_with_miss_not_ci"] == total(2, 3, 1)
    assert block["stages"]["review"]["by_choice"]["opus-5.5/medium"] == {
        "lanes": 1,
        "fix_rounds": total(0, 1, 0),
        "misses": total(0, 1, 0),
        "lanes_with_miss": total(1, 1, 0),
        "lanes_with_miss_not_ci": total(1, 1, 0),
        "blocking": total(0, 1, 0),
        "leak": total(None, 0, 0),
    }
    assert block["stages"]["gate"]["by_choice"]["none"] == {
        "lanes": 2,
        "fix_rounds": total(0, 2, 0),
        "misses": total(0, 1, 1),
        "lanes_with_miss": total(1, 1, 1),
        "lanes_with_miss_not_ci": total(1, 1, 1),
        "blocking": total(0, 2, 0),
        "leak": total(None, 0, 1),
    }
    assert block["stages"]["ci"]["by_choice"] is None
    assert block["stages"]["test"]["by_choice"]["none"] == {
        "lanes": 2,
        "fix_rounds": total(0, 2, 0),
        "misses": total(0, 1, 1),
        "lanes_with_miss": None,
        "lanes_with_miss_not_ci": None,
        "blocking": total(0, 2, 0),
        "leak": total(0, 1, 1),
    }


def test_json_carries_the_build_and_fix_choices_of_each_block_after_its_outcomes(
    choice_lanes: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-43, STATS-46. Example: E-STATS-07."""
    status, stdout, stderr = stats(capsys, DECEMBER, UNUSED_TAG, "--json")

    block = json.loads(stdout)["a"]["risks"][0]
    assert (status, stderr) == (0, "")
    assert list(block)[:4] == ["risk", "lanes", "outcomes", "by_choice"]
    assert list(block["by_choice"]) == ["build", "fix"]
    assert block["by_choice"]["build"]["sonnet-5.5/high"] == {
        "lanes": 1,
        "fix_rounds": total(1, 1, 0),
        "misses": total(1, 1, 0),
        "lanes_with_miss": total(1, 1, 0),
        "lanes_with_miss_not_ci": total(0, 1, 0),
        "blocking": total(1, 1, 0),
        "leak": total(0, 1, 0),
    }
    assert block["by_choice"]["fix"]["sonnet-5.5/high"] == {
        "lanes": 1,
        "fix_rounds": total(2, 1, 0),
        "misses": total(None, 0, 1),
        "lanes_with_miss": total(None, 0, 1),
        "lanes_with_miss_not_ci": total(None, 0, 1),
        "blocking": total(2, 1, 0),
        "leak": total(None, 0, 1),
    }


def test_choices_with_equal_lanes_print_by_name_and_their_figures_in_that_order(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-33, STATS-34, STATS-44."""
    quiet = ((0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0))
    record_lanes(
        clone,
        bare_remote,
        monkeypatch,
        [
            december_lane(
                "2026-12-10", LaneOutcome.LANDED, 1, ("b-model/high", "none", "none"), quiet
            ),
            december_lane(
                "2026-12-11", LaneOutcome.LANDED, 1, ("a-model/high", "none", "none"), quiet
            ),
        ],
    )

    status, stdout, stderr = stats(capsys, DECEMBER, UNUSED_TAG)

    review = [line for line in stdout.splitlines() if "_review" in line and "model" in line]
    assert (status, stderr) == (0, "")
    assert review[0] == "    lanes_review: a-model/high 1, b-model/high 1, unknown 0"
    assert [line.split(":")[0] for line in review[1:7]] == [
        "    fix_rounds_review a-model/high",
        "    misses_review a-model/high",
        "    lanes_with_miss_review a-model/high",
        "    lanes_with_miss_not_ci_review a-model/high",
        "    blocking_review a-model/high",
        "    leak_review a-model/high",
    ]


def test_a_material_blocks_choices_print_no_leak_and_carry_a_null_leak(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-45."""
    day, lane = december_lane(
        "2026-12-10",
        LaneOutcome.LANDED,
        1,
        ("a-model/high", "b-model/high", "c-model/high"),
        ((0, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 0)),
        sample=Sample.TAKEN,
    )
    record_lanes(clone, bare_remote, monkeypatch, [(day, replace(lane, risk="material"))])

    _status, text, _stderr = stats(capsys, DECEMBER, UNUSED_TAG)
    _status, stdout, _stderr = stats(capsys, DECEMBER, UNUSED_TAG, "--json")

    leaks = [line for line in text.splitlines() if line.startswith("    leak_")]
    block = json.loads(stdout)["a"]["risks"][0]
    assert leaks == [
        "    leak_build sonnet-5.5/medium: —",
        "    leak_fix sonnet-5.5/medium: —",
        "    leak_review a-model/high: —",
        "    leak_gate b-model/high: —",
        "    leak_test c-model/high: —",
    ]
    assert block["by_choice"]["build"]["sonnet-5.5/medium"]["leak"] is None
    assert block["stages"]["gate"]["by_choice"]["b-model/high"]["leak"] is None


def test_a_lane_that_states_totals_and_no_per_stage_count_counts_them_under_its_build_choice(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-43."""
    routing = RoutingFigures(
        {RoutingStage.BUILD: "sonnet-5.5/medium", RoutingStage.FIX: "none"}, 3, 5, None
    )
    legacy = LaneRecord(LaneOutcome.LANDED, routing=routing, risk="normal")
    record_lanes(clone, bare_remote, monkeypatch, [(at("2026-12-10T12:00:00"), legacy)])

    _status, stdout, _stderr = stats(capsys, DECEMBER, UNUSED_TAG, "--json")

    build = json.loads(stdout)["a"]["risks"][0]["by_choice"]["build"]["sonnet-5.5/medium"]
    assert build == {
        "lanes": 1,
        "fix_rounds": total(3, 1, 0),
        "misses": total(None, 0, 1),
        "lanes_with_miss": total(None, 0, 1),
        "lanes_with_miss_not_ci": total(None, 0, 1),
        "blocking": total(5, 1, 0),
        "leak": total(None, 0, 1),
    }
