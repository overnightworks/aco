"""`aco stats` (`docs/specs/stats.spec.md`) through the real CLI over a real state ref that holds
recorded releases; no forge is built."""

import json
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import ANY

import pytest
from cli_fixtures import (
    forbid_forge_resolution,
    real_git,
    run_cli,
    track_board_config,
)
from lane_record_fixtures import stage_counts
from store_fixtures import (
    at,
    lineage_observation,
    publish_claims_from_a_second_clone,
    push_release_commit,
    push_release_commits,
    release_message,
    state_ref_tip,
    stats,
    total,
)

from aco import board_config, lane_measure
from aco.lane_record import (
    LaneOutcome,
    LaneRecord,
    ProductionSize,
    Sample,
)
from aco.routing_stage import RoutingFigures, RoutingStage

pytestmark = pytest.mark.integration


UNUSED_TAG = "tag:unused"
FINDING_STAGES = ("review", "gate", "ci", "test")
UNKNOWN_TOTAL = {"total": None, "n": 0, "unknown": 1}
UNKNOWN_TOTAL_OF_TWO = {"total": None, "n": 0, "unknown": 2}
UNKNOWN_STAGE_FIGURES = {"fix_rounds": UNKNOWN_TOTAL, "misses": UNKNOWN_TOTAL}


def unknown_risk_block(
    lanes: int, choice_lines: Mapping[str, list[str]] | None = None
) -> list[str]:
    """The `(none)` block of `lanes` landed lanes that state no per-stage figure, sample or
    re-cut. A routed stage prints its `choice_lines` when given, else the one line that counts
    every lane as stating no choice."""
    given: Mapping[str, list[str]] = {} if choice_lines is None else choice_lines
    unknown = f"total unknown, n 0, unknown {lanes}"
    lines = [f"  risk (none): lanes {lanes} (landed {lanes}, abandoned 0)"]
    for stage in ("build", "fix"):
        lines.extend(given.get(stage, [f"    lanes_{stage}: unknown {lanes}"]))
    for stage in FINDING_STAGES:
        lines.append(f"    fix_rounds_{stage}: {unknown}")
        lines.append(f"    misses_{stage}: {unknown}")
        if stage != "ci":
            lines.extend(given.get(stage, [f"    lanes_{stage}: unknown {lanes}"]))
    lines.append(f"    lanes_with_miss: {unknown}")
    lines.append(f"    lanes_with_miss_not_ci: {unknown}")
    lines.append(f"    sample: unknown {lanes}")
    lines.append(f"    leak: total unknown, n 0, unknown {lanes}")
    lines.append(f"    recuts: total unknown, n 0, unknown {lanes}")
    return lines


def routing(
    stages: dict[RoutingStage, str], fix_rounds: int, blocking: int | None, experiment: str
) -> RoutingFigures:
    return RoutingFigures(stages, fix_rounds, blocking, experiment)


def released_commits() -> tuple[tuple[int, tuple[str, ...]], ...]:
    """The commits pushed to the state ref: four recorded lanes and two commits that are none."""
    return (
        (
            at("2026-11-02T12:00:00"),
            LaneRecord(
                LaneOutcome.LANDED,
                merge_commit="a" * 40,
                wall_seconds=1800,
                size=ProductionSize(files=2, added=40, deleted=5),
                routing=routing(
                    {
                        RoutingStage.BUILD: "sonnet-5.5/high",
                        RoutingStage.FIX: "none",
                        RoutingStage.REVIEW: "opus-5.5/medium",
                        RoutingStage.LAND: "haiku-5.5/low",
                    },
                    fix_rounds=1,
                    blocking=2,
                    experiment="builder-sonnet",
                ),
            ).trailers(),
        ),
        (
            at("2026-11-03T23:59:59"),
            LaneRecord(
                LaneOutcome.LANDED,
                wall_seconds=3000,
                size=ProductionSize(files=4, added=100, deleted=20),
                routing=routing(
                    {RoutingStage.BUILD: "sonnet-5.5/high", RoutingStage.REVIEW: "opus-5.5/medium"},
                    fix_rounds=2,
                    blocking=None,
                    experiment="builder-sonnet",
                ),
            ).trailers(),
        ),
        (
            at("2026-11-09T00:00:00"),
            LaneRecord(
                LaneOutcome.LANDED,
                wall_seconds=1200,
                routing=routing(
                    {RoutingStage.BUILD: "opus-5.5/high"},
                    fix_rounds=0,
                    blocking=0,
                    experiment="builder-opus",
                ),
            ).trailers(),
        ),
        (
            at("2026-11-10T12:00:00"),
            LaneRecord(LaneOutcome.ABANDONED, wall_seconds=60).trailers(),
        ),
        (at("2026-11-04T12:00:00"), ()),
        (at("2026-11-05T12:00:00"), ("lane_outcome: paused", "lane_wall_seconds: 5")),
    )


@pytest.fixture(autouse=True)
def _no_forge(monkeypatch: pytest.MonkeyPatch) -> None:
    forbid_forge_resolution(monkeypatch)


@pytest.fixture
def recorded(clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A bootstrapped state ref that holds four recorded lanes and two commits that are none."""
    publish_claims_from_a_second_clone(clone, bare_remote, ())
    for released_at, trailers in released_commits():
        push_release_commit(monkeypatch, clone, bare_remote, release_message(trailers), released_at)
    return clone


def group_a_choice_lines() -> dict[str, list[str]]:
    """The routed stages' lines in the `(none)` block of E-STATS-01's group A."""
    return {
        "build": [
            "    lanes_build: sonnet-5.5/high 2, unknown 0",
            "    fix_rounds_build sonnet-5.5/high: total 3, n 2, unknown 0",
            "    misses_build sonnet-5.5/high: total unknown, n 0, unknown 2",
            "    lanes_with_miss_build sonnet-5.5/high: total unknown, n 0, unknown 2",
            "    lanes_with_miss_not_ci_build sonnet-5.5/high: total unknown, n 0, unknown 2",
            "    blocking_build sonnet-5.5/high: total 2, n 1, unknown 1",
            "    leak_build sonnet-5.5/high: total unknown, n 0, unknown 2",
        ],
        "fix": [
            "    lanes_fix: none 1, unknown 1",
            "    fix_rounds_fix none: total 1, n 1, unknown 0",
            "    misses_fix none: total unknown, n 0, unknown 1",
            "    lanes_with_miss_fix none: total unknown, n 0, unknown 1",
            "    lanes_with_miss_not_ci_fix none: total unknown, n 0, unknown 1",
            "    blocking_fix none: total 2, n 1, unknown 0",
            "    leak_fix none: total unknown, n 0, unknown 1",
        ],
        "review": [
            "    lanes_review: opus-5.5/medium 2, unknown 0",
            "    fix_rounds_review opus-5.5/medium: total unknown, n 0, unknown 2",
            "    misses_review opus-5.5/medium: total unknown, n 0, unknown 2",
            "    lanes_with_miss_review opus-5.5/medium: total unknown, n 0, unknown 2",
            "    lanes_with_miss_not_ci_review opus-5.5/medium: total unknown, n 0, unknown 2",
            "    blocking_review opus-5.5/medium: total unknown, n 0, unknown 2",
            "    leak_review opus-5.5/medium: total unknown, n 0, unknown 2",
        ],
    }


def group_b_choice_lines() -> dict[str, list[str]]:
    """The routed stages' lines in the `(none)` block of E-STATS-01's group B."""
    return {
        "build": [
            "    lanes_build: opus-5.5/high 1, unknown 0",
            "    fix_rounds_build opus-5.5/high: total 0, n 1, unknown 0",
            "    misses_build opus-5.5/high: total unknown, n 0, unknown 1",
            "    lanes_with_miss_build opus-5.5/high: total unknown, n 0, unknown 1",
            "    lanes_with_miss_not_ci_build opus-5.5/high: total unknown, n 0, unknown 1",
            "    blocking_build opus-5.5/high: total 0, n 1, unknown 0",
            "    leak_build opus-5.5/high: total unknown, n 0, unknown 1",
        ]
    }


def test_the_text_compares_two_groups_figure_by_figure(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-01, STATS-02, STATS-03, STATS-06, STATS-07, STATS-08, STATS-09, STATS-10,
    STATS-42, STATS-43, STATS-44. Example: E-STATS-01."""
    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", "tag:builder-opus")

    assert (status, stderr) == (0, "")
    assert stdout.splitlines() == [
        "A 2026-11-01..2026-11-07: lanes 2 (landed 2, abandoned 0)",
        "  wall_seconds: median 2400, n 2, unknown 0",
        "  fix_rounds: median 1.5, n 2, unknown 0",
        "  blocking: median 2, n 1, unknown 1",
        "  files: median 3, n 2, unknown 0",
        "  added: median 70, n 2, unknown 0",
        "  deleted: median 12.5, n 2, unknown 0",
        "  build: sonnet-5.5/high 2, unknown 0",
        "  fix: none 1, unknown 1",
        "  review: opus-5.5/medium 2, unknown 0",
        "  test: unknown 2",
        "  gate: unknown 2",
        "  land: haiku-5.5/low 1, unknown 1",
        *unknown_risk_block(2, group_a_choice_lines()),
        "B tag:builder-opus: lanes 1 (landed 1, abandoned 0)",
        "  wall_seconds: median 1200, n 1, unknown 0",
        "  fix_rounds: median 0, n 1, unknown 0",
        "  blocking: median 0, n 1, unknown 0",
        "  files: median unknown, n 0, unknown 1",
        "  added: median unknown, n 0, unknown 1",
        "  deleted: median unknown, n 0, unknown 1",
        "  build: opus-5.5/high 1, unknown 0",
        "  fix: unknown 1",
        "  review: unknown 1",
        "  test: unknown 1",
        "  gate: unknown 1",
        "  land: unknown 1",
        *unknown_risk_block(1, group_b_choice_lines()),
    ]


def test_a_build_stage_no_agent_ran_counts_under_none_and_names_no_model(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-10, STATS-27."""
    publish_claims_from_a_second_clone(clone, bare_remote, ())
    lane = LaneRecord(
        LaneOutcome.LANDED,
        routing=routing({RoutingStage.BUILD: "none"}, fix_rounds=0, blocking=0, experiment="x"),
    )
    message = release_message(lane.trailers())
    push_release_commit(monkeypatch, clone, bare_remote, message, at("2026-11-02T12:00:00"))

    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG)

    assert (status, stderr) == (0, "")
    assert "  build: none 1, unknown 0" in stdout.splitlines()


def test_json_carries_the_same_figures_under_the_shared_envelope(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-11, STATS-12, STATS-40, STATS-46."""
    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", "tag:builder-opus", "--json")

    payload = json.loads(stdout)
    assert (status, stderr) == (0, "")
    assert list(payload) == ["ok", "reason", "a", "b"]
    assert (payload["ok"], payload["reason"]) == (True, "compared")
    assert payload["a"]["figures"]["fix_rounds"] == {"median": 1.5, "n": 2, "unknown": 0}
    assert payload["a"]["stages"]["land"] == {"choices": {"haiku-5.5/low": 1}, "unknown": 1}
    assert payload["a"]["risks"][0]["lanes_with_miss"] == UNKNOWN_TOTAL_OF_TWO
    assert payload["b"] == {
        "group": "tag:builder-opus",
        "lanes": 1,
        "outcomes": {"landed": 1, "abandoned": 0},
        "figures": {
            "wall_seconds": {"median": 1200, "n": 1, "unknown": 0},
            "fix_rounds": {"median": 0, "n": 1, "unknown": 0},
            "blocking": {"median": 0, "n": 1, "unknown": 0},
            "files": {"median": None, "n": 0, "unknown": 1},
            "added": {"median": None, "n": 0, "unknown": 1},
            "deleted": {"median": None, "n": 0, "unknown": 1},
        },
        "stages": {
            "build": {"choices": {"opus-5.5/high": 1}, "unknown": 0},
            "fix": {"choices": {}, "unknown": 1},
            "review": {"choices": {}, "unknown": 1},
            "test": {"choices": {}, "unknown": 1},
            "gate": {"choices": {}, "unknown": 1},
            "land": {"choices": {}, "unknown": 1},
        },
        "risks": [
            {
                "risk": None,
                "lanes": 1,
                "outcomes": {"landed": 1, "abandoned": 0},
                "by_choice": ANY,
                "stages": {
                    stage: {**UNKNOWN_STAGE_FIGURES, "by_choice": None if stage == "ci" else {}}
                    for stage in FINDING_STAGES
                },
                "lanes_with_miss": UNKNOWN_TOTAL,
                "lanes_with_miss_not_ci": UNKNOWN_TOTAL,
                "sample": {"choices": {}, "unknown": 1},
                "leak": UNKNOWN_TOTAL,
                "recuts": UNKNOWN_TOTAL,
            }
        ],
    }


def test_json_adds_findings_and_leak_to_every_choice_and_the_build_and_fix_choices_to_a_block(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-40, STATS-43, STATS-44, STATS-46. Example: E-STATS-01."""
    _status, stdout, _stderr = stats(capsys, "2026-11-01..2026-11-07", "tag:builder-opus", "--json")

    payload = json.loads(stdout)
    assert payload["a"]["risks"][0]["stages"]["review"]["by_choice"] == {
        "opus-5.5/medium": {
            "lanes": 2,
            "fix_rounds": UNKNOWN_TOTAL_OF_TWO,
            "misses": UNKNOWN_TOTAL_OF_TWO,
            "lanes_with_miss": UNKNOWN_TOTAL_OF_TWO,
            "lanes_with_miss_not_ci": UNKNOWN_TOTAL_OF_TWO,
            "blocking": UNKNOWN_TOTAL_OF_TWO,
            "leak": UNKNOWN_TOTAL_OF_TWO,
        }
    }
    assert payload["a"]["risks"][0]["by_choice"]["fix"] == {
        "none": {
            "lanes": 1,
            "fix_rounds": total(1, 1, 0),
            "misses": UNKNOWN_TOTAL,
            "lanes_with_miss": UNKNOWN_TOTAL,
            "lanes_with_miss_not_ci": UNKNOWN_TOTAL,
            "blocking": total(2, 1, 0),
            "leak": UNKNOWN_TOTAL,
        }
    }
    assert payload["b"]["risks"][0]["by_choice"] == {
        "build": {
            "opus-5.5/high": {
                "lanes": 1,
                "fix_rounds": total(0, 1, 0),
                "misses": UNKNOWN_TOTAL,
                "lanes_with_miss": UNKNOWN_TOTAL,
                "lanes_with_miss_not_ci": UNKNOWN_TOTAL,
                "blocking": total(0, 1, 0),
                "leak": UNKNOWN_TOTAL,
            }
        },
        "fix": {},
    }


def test_json_names_a_stages_several_choices_as_a_mapping_read_without_order(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _status, stdout, _stderr = stats(capsys, "2026-11-01..2026-11-09", UNUSED_TAG, "--json")

    build_choices = json.loads(stdout)["a"]["stages"]["build"]["choices"]
    assert build_choices == {"opus-5.5/high": 1, "sonnet-5.5/high": 2}


@pytest.fixture
def recorded_with_risks(recorded: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`recorded` plus a material lane that took no sample and a re-cut, a normal lane that states
    no misses, a lane whose record states no risk and a normal lane whose sample was taken and
    that follows no re-cut, all released in December."""
    december = (
        (
            at("2026-12-01T12:00:00"),
            LaneRecord(
                LaneOutcome.LANDED,
                wall_seconds=100,
                risk="material",
                counts=stage_counts((2, 0, 1, 0), (3, 0, 1, 0), (0, 0, 1, 0)),
                sample=Sample.NONE,
                recut=True,
            ),
        ),
        (
            at("2026-12-02T12:00:00"),
            LaneRecord(
                LaneOutcome.ABANDONED,
                wall_seconds=50,
                risk="normal",
                counts=stage_counts((1, 0, 0, 0), (1, 0, 0, 0), None),
            ),
        ),
        (at("2026-12-03T12:00:00"), LaneRecord(LaneOutcome.LANDED, wall_seconds=70)),
        (
            at("2026-12-04T12:00:00"),
            LaneRecord(
                LaneOutcome.LANDED,
                wall_seconds=80,
                risk="normal",
                counts=stage_counts((0, 1, 0, 0), (0, 1, 0, 0), None),
                sample=Sample.TAKEN,
                recut=False,
            ),
        ),
    )
    push_release_commits(monkeypatch, recorded, bare_remote, december)
    return recorded


def test_a_group_prints_one_block_per_risk_class_with_totals_per_stage(
    recorded_with_risks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-23, STATS-24, STATS-25."""
    status, stdout, stderr = stats(capsys, "2026-12-01..2026-12-31", UNUSED_TAG)

    blocks = stdout.partition("\nB ")[0].splitlines()
    assert (status, stderr) == (0, "")
    assert [line for line in blocks if line.startswith("  risk ")] == [
        "  risk material: lanes 1 (landed 1, abandoned 0)",
        "  risk normal: lanes 2 (landed 1, abandoned 1)",
        "  risk (none): lanes 1 (landed 1, abandoned 0)",
    ]
    assert [line for line in blocks if line.startswith("    ") and "_ci:" in line] == [
        "    fix_rounds_ci: total 1, n 1, unknown 0",
        "    misses_ci: total 1, n 1, unknown 0",
        "    lanes_with_miss_not_ci: total 0, n 1, unknown 0",
        "    fix_rounds_ci: total 0, n 2, unknown 0",
        "    misses_ci: total unknown, n 0, unknown 2",
        "    lanes_with_miss_not_ci: total unknown, n 0, unknown 2",
        "    fix_rounds_ci: total unknown, n 0, unknown 1",
        "    misses_ci: total unknown, n 0, unknown 1",
        "    lanes_with_miss_not_ci: total unknown, n 0, unknown 1",
    ]


def test_json_lists_the_risk_blocks_with_their_stage_totals(
    recorded_with_risks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-26."""
    _status, stdout, _stderr = stats(capsys, "2026-12-01..2026-12-31", UNUSED_TAG, "--json")

    risks = json.loads(stdout)["a"]["risks"]
    assert [(block["risk"], block["lanes"], block["outcomes"]) for block in risks] == [
        ("material", 1, {"landed": 1, "abandoned": 0}),
        ("normal", 2, {"landed": 1, "abandoned": 1}),
        (None, 1, {"landed": 1, "abandoned": 0}),
    ]
    assert list(risks[0]["stages"]) == list(FINDING_STAGES)
    assert risks[0]["stages"]["ci"] == {
        "fix_rounds": {"total": 1, "n": 1, "unknown": 0},
        "misses": {"total": 1, "n": 1, "unknown": 0},
        "by_choice": None,
    }
    assert risks[1]["stages"]["ci"]["misses"] == {"total": None, "n": 0, "unknown": 2}


def test_a_risk_blocks_sample_leak_and_recuts_print_after_its_stage_lines(
    recorded_with_risks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-28, STATS-29, STATS-30, STATS-32. Example: E-STATS-06."""
    status, stdout, stderr = stats(capsys, "2026-12-01..2026-12-31", UNUSED_TAG)

    first_group = stdout.partition("\nB ")[0].splitlines()
    assert (status, stderr) == (0, "")
    assert [
        line for line in first_group if line.startswith(("    sample:", "    leak:", "    recuts:"))
    ] == [
        "    sample: none 1, unknown 0",
        "    leak: —",
        "    recuts: total 1, n 1, unknown 0",
        "    sample: taken 1, unknown 1",
        "    leak: total 1, n 1, unknown 1",
        "    recuts: total 0, n 1, unknown 1",
        "    sample: unknown 1",
        "    leak: total unknown, n 0, unknown 1",
        "    recuts: total unknown, n 0, unknown 1",
    ]


def test_json_states_each_blocks_sample_leak_and_recuts_with_a_null_leak_for_material(
    recorded_with_risks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-31, STATS-32."""
    _status, stdout, _stderr = stats(capsys, "2026-12-01..2026-12-31", UNUSED_TAG, "--json")

    risks = json.loads(stdout)["a"]["risks"]
    assert [
        (block["risk"], block["sample"], block["leak"], block["recuts"]) for block in risks
    ] == [
        (
            "material",
            {"choices": {"none": 1}, "unknown": 0},
            None,
            {"total": 1, "n": 1, "unknown": 0},
        ),
        (
            "normal",
            {"choices": {"taken": 1}, "unknown": 1},
            {"total": 1, "n": 1, "unknown": 1},
            {"total": 0, "n": 1, "unknown": 1},
        ),
        (None, {"choices": {}, "unknown": 1}, UNKNOWN_TOTAL, UNKNOWN_TOTAL),
    ]
    assert [list(block)[-3:] for block in risks] == [["sample", "leak", "recuts"]] * 3


def test_a_group_no_lane_selects_prints_no_risk_block(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-25, STATS-26."""
    _status, text, _stderr = stats(capsys, "2026-11-04..2026-11-08", UNUSED_TAG)
    _status, stdout, _stderr = stats(capsys, "2026-11-04..2026-11-08", UNUSED_TAG, "--json")

    payload = json.loads(stdout)
    assert (payload["a"]["risks"], payload["b"]["risks"]) == ([], [])
    assert "risk " not in text


@pytest.mark.parametrize(
    ("group", "lanes"),
    [
        pytest.param("2026-11-02..2026-11-03", 2, id="a-last-day-is-inclusive-to-its-last-second"),
        pytest.param("2026-11-03..2026-11-03", 1, id="one-day"),
        pytest.param("2026-11-09..2026-11-09", 1, id="a-first-second-of-the-day"),
        pytest.param("2026-11-10..2026-11-10", 1, id="an-abandoned-lane-counts"),
        pytest.param("2026-11-04..2026-11-08", 0, id="no-lane-in-the-range"),
        pytest.param("2026-11-01..2026-11-30", 4, id="a-commit-with-no-record-is-no-lane"),
        pytest.param("tag:builder-sonnet", 2, id="a-tag"),
        pytest.param(UNUSED_TAG, 0, id="a-tag-no-lane-states"),
    ],
)
def test_a_group_selects_the_lanes_its_range_or_tag_names(
    recorded: Path, capsys: pytest.CaptureFixture[str], group: str, lanes: int
) -> None:
    """Spec: STATS-02, STATS-03, STATS-04, STATS-12."""
    _status, stdout, _stderr = stats(capsys, group, UNUSED_TAG, "--json")

    assert json.loads(stdout)["a"]["lanes"] == lanes


def test_a_lane_in_both_groups_counts_in_both(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-04."""
    _status, stdout, _stderr = stats(
        capsys, "tag:builder-sonnet", "2026-11-02..2026-11-02", "--json"
    )

    payload = json.loads(stdout)
    assert (payload["a"]["lanes"], payload["b"]["lanes"]) == (2, 1)


def test_a_state_ref_nothing_has_released_into_has_no_lane(
    clone: Path, bare_remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-15."""
    publish_claims_from_a_second_clone(clone, bare_remote, ())

    _status, stdout, _stderr = stats(capsys, "2026-11-01..2026-11-30", UNUSED_TAG, "--json")

    payload = json.loads(stdout)
    assert (payload["a"]["lanes"], payload["b"]["lanes"]) == (0, 0)


def test_a_repository_never_bootstrapped_has_no_lane(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-15."""
    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-30", UNUSED_TAG)

    assert (status, stderr) == (0, "")
    assert stdout.splitlines()[0] == "A 2026-11-01..2026-11-30: lanes 0 (landed 0, abandoned 0)"


@pytest.mark.parametrize(
    ("group", "sentence"),
    [
        pytest.param(
            "yesterday",
            "group 'yesterday' must be FROM..TO as YYYY-MM-DD days or tag:NAME",
            id="neither-form",
        ),
        pytest.param(
            "2026-11-1..2026-11-07",
            "group '2026-11-1..2026-11-07' must be FROM..TO as YYYY-MM-DD days or tag:NAME",
            id="a-day-not-in-iso-form",
        ),
        pytest.param(
            "2026-02-30..2026-03-01",
            "group '2026-02-30..2026-03-01' holds an impossible day",
            id="an-impossible-day",
        ),
        pytest.param(
            "2026-11-05..2026-11-01",
            "group '2026-11-05..2026-11-01' ends before it starts",
            id="a-range-that-ends-first",
        ),
        pytest.param(
            "tag:Builder",
            "group 'tag:Builder' names no tag: a tag is 1 to 40 lowercase letters, digits or '-'",
            id="a-tag-with-capitals",
        ),
        pytest.param(
            "tag:",
            "group 'tag:' names no tag: a tag is 1 to 40 lowercase letters, digits or '-'",
            id="an-empty-tag",
        ),
    ],
)
def test_a_group_that_is_no_range_and_no_tag_is_refused_by_name(
    recorded: Path, capsys: pytest.CaptureFixture[str], group: str, sentence: str
) -> None:
    """Spec: STATS-05, STATS-16, STATS-17."""
    status, stdout, stderr = stats(capsys, group, UNUSED_TAG, "--json")

    assert (status, stderr) == (2, f"ERROR: {sentence}\n")
    assert json.loads(stdout) == {"ok": False, "reason": "invalid_usage", "message": sentence}


@pytest.mark.parametrize("as_json", [False, True])
def test_the_global_repo_option_is_refused(
    recorded: Path, capsys: pytest.CaptureFixture[str], as_json: bool
) -> None:
    """Spec: STATS-13."""
    sentence = "aco stats reads this checkout's own state ref; --repo does not apply to it"
    command = ["--repo", "acme/here", "stats", "2026-11-01..2026-11-07", UNUSED_TAG]

    result = run_cli([*command, "--json"] if as_json else command, capsys)

    assert (result.status, result.stderr) == (2, f"ERROR: {sentence}\n")
    expected_stdout = (
        {"ok": False, "reason": "invalid_usage", "message": sentence} if as_json else None
    )
    assert (json.loads(result.stdout) if as_json else None) == expected_stdout


def test_a_checkout_that_cannot_read_its_state_ref_is_refused(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-14."""
    real_git(recorded, "remote", "remove", "origin")

    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG, "--json")

    payload = json.loads(stdout)
    assert (status, payload["ok"], payload["reason"]) == (2, False, "unavailable")
    assert stderr == f"ERROR: {payload['message']}\n"


def test_reading_the_lanes_changes_nothing_on_the_state_ref_or_the_checkout(
    recorded: Path, bare_remote: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-01."""
    tip_before = state_ref_tip(bare_remote)
    bookkeeping_before = lineage_observation(recorded)

    status, _stdout, _stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG)

    assert (status, state_ref_tip(bare_remote), lineage_observation(recorded)) == (
        0,
        tip_before,
        bookkeeping_before,
    )


def test_a_group_with_a_newline_is_refused_on_one_line(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-22."""
    status, _stdout, stderr = stats(capsys, "2026-11-01\n..2026-11-07", UNUSED_TAG)

    assert (status, stderr.count("\n")) == (2, 1)
    assert stderr.startswith("ERROR: group ")


def test_a_checkout_without_a_tracked_configuration_is_refused(
    recorded: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-18, PIN-32."""
    real_git(recorded, "rm", "-q", str(board_config.CONFIG_PATH))
    real_git(recorded, "commit", "-q", "-m", "drop the board configuration")

    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG, "--json")

    payload = json.loads(stdout)
    assert (status, payload["reason"]) == (2, "unavailable")
    assert stderr == f"ERROR: {payload['message']}\n"
    assert payload["message"].startswith(f"{board_config.CONFIG_PATH} was removed on this branch")


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param("production_paths = 'src/'", id="no-list"),
        pytest.param("production_paths = ['/src/']", id="an-absolute-entry"),
    ],
)
def test_a_malformed_production_paths_is_refused_although_stats_reads_no_size(
    recorded: Path, capsys: pytest.CaptureFixture[str], entry: str
) -> None:
    """Spec: STATS-18, PIN-55, PIN-56."""
    track_board_config(recorded, f"{entry}\n")

    status, stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG, "--json")

    payload = json.loads(stdout)
    assert (status, payload["reason"]) == (2, "unavailable")
    assert stderr == f"ERROR: {payload['message']}\n"
    assert payload["message"].startswith("board configuration ")
    assert " production_paths " in payload["message"]


def test_stats_outside_a_checkout_says_it_reads_the_configuration(
    outside_a_checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-19."""
    status, _stdout, stderr = stats(capsys, "2026-11-01..2026-11-07", UNUSED_TAG)

    assert status == 2
    assert stderr.startswith(
        f"ERROR: this command reads the repository's configuration from {board_config.CONFIG_PATH} "
        "and needs a checkout (a shallow one is enough): "
    )
    assert "body contract" not in stderr


def test_the_help_says_a_day_is_a_utc_day_and_gives_the_tag_grammar(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: STATS-20."""
    status, stdout, _stderr = stats(capsys, "--help")

    flat = " ".join(stdout.split())
    assert status == 0
    assert "UTC calendar day" in flat
    assert f"tag:NAME where NAME is {lane_measure.TAG_GRAMMAR}" in flat


def test_a_block_whose_lanes_state_no_build_or_fix_prints_only_their_unknown_counts(
    recorded_with_risks: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STATS-42. Example: E-STATS-06."""
    _status, stdout, _stderr = stats(capsys, "2026-12-01..2026-12-31", UNUSED_TAG)

    first_group = stdout.partition("\nB ")[0].splitlines()
    assert [
        line for line in first_group if line.startswith(("    lanes_build", "    lanes_fix"))
    ] == [
        "    lanes_build: unknown 1",
        "    lanes_fix: unknown 1",
        "    lanes_build: unknown 2",
        "    lanes_fix: unknown 2",
        "    lanes_build: unknown 1",
        "    lanes_fix: unknown 1",
    ]
