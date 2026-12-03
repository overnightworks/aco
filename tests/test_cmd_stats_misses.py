"""`aco stats` figures by stage choice and lanes with a miss (`specs/stats.spec.md`, STATS-33 to
STATS-41) through the real CLI over a real state ref that holds recorded releases."""

import json
from pathlib import Path

import pytest
from cli_fixtures import forbid_forge_resolution, run_cli
from lane_record_fixtures import stage_counts
from store_fixtures import (
    at,
    publish_claims_from_a_second_clone,
    push_release_commit,
    release_message,
)

from aco.lane_record import LaneOutcome, LaneRecord
from aco.routing_line import RoutingLine, RoutingStage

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
    "  build: sonnet-5.5/high 4, unknown 0",
    "  fix: sonnet-5.5/medium 4, unknown 0",
    "  review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0",
    "  test: none 2, sonnet-5.5/medium 2, unknown 0",
    "  gate: none 2, opus-5.5/high 2, unknown 0",
    "  land: haiku-5.5/low 4, unknown 0",
    "  risk normal: lanes 4 (landed 3, abandoned 1)",
    "    fix_rounds_review: total 3, n 4, unknown 0",
    "    misses_review: total 0, n 3, unknown 1",
    "    lanes_review: sonnet-5.5/high 3, opus-5.5/medium 1, unknown 0",
    "    fix_rounds_review sonnet-5.5/high: total 3, n 3, unknown 0",
    "    misses_review sonnet-5.5/high: total 0, n 2, unknown 1",
    "    lanes_with_miss_review sonnet-5.5/high: total 2, n 2, unknown 1",
    "    lanes_with_miss_not_ci_review sonnet-5.5/high: total 1, n 2, unknown 1",
    "    fix_rounds_review opus-5.5/medium: total 0, n 1, unknown 0",
    "    misses_review opus-5.5/medium: total 0, n 1, unknown 0",
    "    lanes_with_miss_review opus-5.5/medium: total 1, n 1, unknown 0",
    "    lanes_with_miss_not_ci_review opus-5.5/medium: total 1, n 1, unknown 0",
    "    fix_rounds_gate: total 1, n 4, unknown 0",
    "    misses_gate: total 1, n 3, unknown 1",
    "    lanes_gate: none 2, opus-5.5/high 2, unknown 0",
    "    fix_rounds_gate none: total 0, n 2, unknown 0",
    "    misses_gate none: total 0, n 1, unknown 1",
    "    lanes_with_miss_gate none: total 1, n 1, unknown 1",
    "    lanes_with_miss_not_ci_gate none: total 1, n 1, unknown 1",
    "    fix_rounds_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    misses_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    lanes_with_miss_gate opus-5.5/high: total 1, n 2, unknown 0",
    "    lanes_with_miss_not_ci_gate opus-5.5/high: total 0, n 2, unknown 0",
    "    fix_rounds_ci: total 1, n 4, unknown 0",
    "    misses_ci: total 1, n 3, unknown 1",
    "    fix_rounds_test: total 1, n 4, unknown 0",
    "    misses_test: total 1, n 3, unknown 1",
    "    lanes_test: none 2, sonnet-5.5/medium 2, unknown 0",
    "    fix_rounds_test none: total 0, n 2, unknown 0",
    "    misses_test none: total 0, n 1, unknown 1",
    "    lanes_with_miss_test none: —",
    "    lanes_with_miss_not_ci_test none: —",
    "    fix_rounds_test sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    misses_test sonnet-5.5/medium: total 1, n 2, unknown 0",
    "    lanes_with_miss_test sonnet-5.5/medium: —",
    "    lanes_with_miss_not_ci_test sonnet-5.5/medium: —",
    "    lanes_with_miss: total 3, n 3, unknown 1",
    "    lanes_with_miss_not_ci: total 2, n 3, unknown 1",
    "    sample: unknown 4",
    "    leak: total unknown, n 0, unknown 4",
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


def total(value: int | None, n: int, unknown: int) -> dict[str, object]:
    return {"total": value, "n": n, "unknown": unknown}


def december_lane(
    day: str,
    outcome: LaneOutcome,
    wall_seconds: int,
    choices: tuple[str, str, str],
    counts: tuple[
        tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int] | None
    ],
) -> tuple[int, LaneRecord]:
    """A `normal` lane released on `day` that states `choices` for review, gate and test."""
    review, gate, test = choices
    fix_rounds, blocking, misses = counts
    stages = {
        RoutingStage.BUILD: "sonnet-5.5/high",
        RoutingStage.FIX: "sonnet-5.5/medium",
        RoutingStage.REVIEW: review,
        RoutingStage.TEST: test,
        RoutingStage.GATE: gate,
        RoutingStage.LAND: "haiku-5.5/low",
    }
    return at(f"{day}T12:00:00"), LaneRecord(
        outcome,
        wall_seconds=wall_seconds,
        routing=RoutingLine(stages, sum(fix_rounds), sum(blocking), "x"),
        risk="normal",
        counts=stage_counts(fix_rounds, blocking, misses),
    )


def record_lanes(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    lanes: list[tuple[int, LaneRecord]],
) -> None:
    forbid_forge_resolution(monkeypatch)
    publish_claims_from_a_second_clone(clone, bare_remote, ())
    for released_at, lane in lanes:
        message = release_message(lane.trailers())
        push_release_commit(monkeypatch, clone, bare_remote, message, released_at)


def stats(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int | str | None, str, str]:
    result = run_cli(["stats", *arguments], capsys)
    return result.status, result.stdout, result.stderr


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
            ),
            december_lane(
                "2026-12-11",
                LaneOutcome.LANDED,
                60,
                ("opus-5.5/medium", "none", "sonnet-5.5/medium"),
                ((0, 0, 0, 1), (0, 0, 0, 1), (0, 0, 0, 1)),
            ),
            december_lane(
                "2026-12-12",
                LaneOutcome.LANDED,
                40,
                ("sonnet-5.5/high", "opus-5.5/high", "none"),
                ((0, 0, 1, 0), (0, 0, 1, 0), (0, 0, 1, 0)),
            ),
            december_lane(
                "2026-12-13",
                LaneOutcome.ABANDONED,
                30,
                ("sonnet-5.5/high", "none", "none"),
                ((2, 0, 0, 0), (2, 0, 0, 0), None),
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
    """Spec: STATS-35, STATS-36, STATS-37, STATS-40, STATS-41. Example: E-STATS-07."""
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
    }
    assert block["stages"]["gate"]["by_choice"]["none"] == {
        "lanes": 2,
        "fix_rounds": total(0, 2, 0),
        "misses": total(0, 1, 1),
        "lanes_with_miss": total(1, 1, 1),
        "lanes_with_miss_not_ci": total(1, 1, 1),
    }
    assert block["stages"]["ci"]["by_choice"] is None
    assert block["stages"]["test"]["by_choice"]["none"] == {
        "lanes": 2,
        "fix_rounds": total(0, 2, 0),
        "misses": total(0, 1, 1),
        "lanes_with_miss": None,
        "lanes_with_miss_not_ci": None,
    }


def test_choices_with_equal_lanes_print_by_name_and_their_figures_in_that_order(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-33, STATS-34."""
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
    assert [line.split(":")[0] for line in review[1:5]] == [
        "    fix_rounds_review a-model/high",
        "    misses_review a-model/high",
        "    lanes_with_miss_review a-model/high",
        "    lanes_with_miss_not_ci_review a-model/high",
    ]
