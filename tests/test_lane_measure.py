"""The figures of a group of recorded lanes, computed without git from lanes already read."""

from datetime import UTC, date, datetime

import pytest

from aco import protocol
from aco.body import Size
from aco.lane_measure import (
    Basis,
    DateRange,
    FigureName,
    ItemActuals,
    NoRange,
    RemainingWork,
    StageTotal,
    item_actuals,
    lane_prices,
    measure,
    parse_group,
    remaining_work,
)
from aco.lane_record import (
    FindingStage,
    LaneOutcome,
    LaneRecord,
    RecordedLane,
    Sample,
    StageCounts,
)
from aco.routing_line import RoutingLine, RoutingStage

NOVEMBER = DateRange(date(2026, 11, 1), date(2026, 11, 30))


def lane_with_wall_seconds(wall_seconds: int | None) -> RecordedLane:
    released_at = int(datetime(2026, 11, 2, 12, tzinfo=UTC).timestamp())
    return RecordedLane(released_at, LaneRecord(LaneOutcome.LANDED, wall_seconds=wall_seconds))


@pytest.mark.parametrize(
    ("wall_seconds", "median", "known", "unknown"),
    [
        pytest.param([], None, 0, 0, id="no-lane"),
        pytest.param([None, None], None, 0, 2, id="no-known-value"),
        pytest.param([7], 7, 1, 0, id="one-value"),
        pytest.param([5, 1, 3], 3, 3, 0, id="an-odd-count"),
        pytest.param([2, 4, 6, 8], 5, 4, 0, id="an-even-count-with-a-whole-mean"),
        pytest.param([1, 2, None], 1.5, 2, 1, id="an-even-count-with-a-half-and-an-unknown"),
    ],
)
def test_a_figure_is_the_median_of_the_known_values_with_its_own_counts(
    wall_seconds: list[int | None], median: float | None, known: int, unknown: int
) -> None:
    """Spec: STATS-07, STATS-08, STATS-09."""
    lanes = [lane_with_wall_seconds(seconds) for seconds in wall_seconds]

    figure = measure(NOVEMBER, lanes).figures[FigureName.WALL_SECONDS]

    assert (figure.median, figure.n, figure.unknown) == (median, known, unknown)


@pytest.mark.parametrize("group", ["2026-11-01..2026-11-07", "2026-11-09..2026-11-09", "tag:a-b"])
def test_a_group_prints_as_it_was_written(group: str) -> None:
    """Spec: STATS-06."""
    assert str(parse_group(group)) == group


@pytest.mark.parametrize(
    "group",
    ["", "2026-11-01", "..", "2026-11-01..", "tag", "tag:" + "a" * 41, "2026-13-01..2026-13-02"],
)
def test_a_text_that_is_no_range_and_no_tag_is_refused(group: str) -> None:
    """Spec: STATS-05, STATS-16, STATS-17."""
    with pytest.raises(protocol.ClaimError):
        parse_group(group)


RELEASED_AT = int(datetime(2026, 11, 2, 12, tzinfo=UTC).timestamp())


def finished(
    issue: int,
    wall_seconds: int | None,
    size: Size | None = None,
    *,
    released_at: int = RELEASED_AT,
    outcome: LaneOutcome = LaneOutcome.LANDED,
) -> RecordedLane:
    record = LaneRecord(outcome, wall_seconds=wall_seconds, item_size=size)
    return RecordedLane(released_at, record, issue)


def items_of(size: Size | None, seconds: list[int], first_issue: int = 1) -> list[RecordedLane]:
    return [
        finished(first_issue + index, wall_seconds, size)
        for index, wall_seconds in enumerate(seconds)
    ]


def priced(lanes: list[RecordedLane], sizes: list[Size | None]) -> RemainingWork | NoRange:
    return remaining_work(lane_prices(lanes), sizes)


def shown(work: RemainingWork) -> tuple[int, int, int, list[tuple[Size | None, int, Basis, int]]]:
    return (
        work.low_seconds,
        work.high_seconds,
        work.items,
        [(entry.size, entry.lanes, entry.basis, entry.items) for entry in work.classes],
    )


def test_no_recorded_lane_leaves_no_range() -> None:
    """Spec: ABRD-144."""
    assert priced([], [Size.SMALL]) is NoRange.NO_RECORDS


def test_under_five_pooled_items_leave_no_range() -> None:
    """Spec: ABRD-144."""
    lanes = items_of(Size.SMALL, [60, 120, 180, 240])

    assert priced(lanes, [Size.SMALL]) is NoRange.TOO_FEW


def test_a_range_is_the_sum_of_class_medians_to_the_sum_of_class_80th_percentiles() -> None:
    """Spec: ABRD-141."""
    lanes = items_of(Size.SMALL, [100, 200, 300, 400, 500]) + items_of(
        Size.MEDIUM, [1000, 2000, 3000, 4000, 5000, 6000], first_issue=10
    )

    work = priced(lanes, [Size.SMALL, Size.MEDIUM, Size.MEDIUM])

    assert isinstance(work, RemainingWork)
    assert shown(work) == (
        300 + 2 * 3500,
        400 + 2 * 5000,
        11,
        [
            (Size.SMALL, 1, Basis.MEASURED, 5),
            (Size.MEDIUM, 2, Basis.MEASURED, 6),
        ],
    )


def test_a_class_under_five_items_and_an_unsized_lane_use_the_pooled_distribution() -> None:
    """Spec: ABRD-142, ABRD-143."""
    lanes = items_of(Size.SMALL, [10, 20, 30, 40, 50]) + items_of(
        Size.LARGE, [1000, 2000], first_issue=10
    )

    work = priced(lanes, [Size.LARGE, None])

    assert isinstance(work, RemainingWork)
    assert shown(work) == (
        2 * 40,
        2 * 1000,
        7,
        [(Size.LARGE, 1, Basis.POOLED, 7), (None, 1, Basis.POOLED, 7)],
    )


def test_an_item_is_one_sample_over_all_its_records_sized_by_its_latest_landed_one() -> None:
    """Spec: ABRD-142."""
    lanes = [
        finished(1, 100, outcome=LaneOutcome.ABANDONED),
        finished(1, 200, Size.SMALL, released_at=RELEASED_AT + 1),
        finished(1, 400, Size.LARGE, released_at=RELEASED_AT + 2),
        *items_of(Size.LARGE, [100, 200, 800, 900], first_issue=10),
    ]

    work = priced(lanes, [Size.LARGE])

    assert isinstance(work, RemainingWork)
    assert shown(work) == (700, 800, 5, [(Size.LARGE, 1, Basis.MEASURED, 5)])


@pytest.mark.parametrize(
    "unsampled",
    [
        pytest.param([finished(9, None)], id="a-record-without-wall-time"),
        pytest.param(
            [finished(9, 50), finished(9, None, released_at=RELEASED_AT + 1)],
            id="any-record-of-the-item-without-wall-time",
        ),
        pytest.param([finished(9, 50, outcome=LaneOutcome.ABANDONED)], id="an-item-never-landed"),
        pytest.param(
            [RecordedLane(RELEASED_AT, LaneRecord(LaneOutcome.LANDED, wall_seconds=50))],
            id="a-lane-without-an-issue",
        ),
    ],
)
def test_an_item_whose_time_is_not_fully_known_or_that_never_landed_is_no_sample(
    unsampled: list[RecordedLane],
) -> None:
    """Spec: ABRD-142, ABRD-144."""
    lanes = items_of(None, [10, 20, 30, 40], first_issue=100) + unsampled

    assert priced(lanes, [None]) is NoRange.TOO_FEW


def routed(issue: int, wall_seconds: int | None, fix_rounds: int | None) -> RecordedLane:
    routing = RoutingLine(stages={}, fix_rounds=fix_rounds, blocking=None, experiment=None)
    record = LaneRecord(LaneOutcome.LANDED, wall_seconds=wall_seconds, routing=routing)
    return RecordedLane(RELEASED_AT, record, issue)


def test_an_items_actuals_sum_the_wall_time_and_fix_rounds_of_all_its_records() -> None:
    """Spec: ABRD-148."""
    lanes = [routed(1, 100, 1), routed(1, 50, 2), routed(2, 7, 0)]

    assert item_actuals(lanes) == {1: ItemActuals(150, 3), 2: ItemActuals(7, 0)}


@pytest.mark.parametrize(
    ("lanes", "expected"),
    [
        pytest.param(
            [routed(1, None, 1), routed(1, 50, 1)], ItemActuals(None, 2), id="a-record-lacks-time"
        ),
        pytest.param(
            [routed(1, 10, None), routed(1, 50, 1)],
            ItemActuals(60, None),
            id="a-record-lacks-rounds",
        ),
        pytest.param([finished(1, 10)], ItemActuals(10, None), id="a-record-without-routing"),
    ],
)
def test_an_item_with_a_record_lacking_a_figure_has_that_figure_unknown(
    lanes: list[RecordedLane], expected: ItemActuals
) -> None:
    """Spec: ABRD-148."""
    assert item_actuals(lanes) == {1: expected}


def test_a_lane_released_without_an_issue_belongs_to_no_item() -> None:
    """Spec: ABRD-148."""
    lane = RecordedLane(RELEASED_AT, LaneRecord(LaneOutcome.LANDED, wall_seconds=5))

    assert item_actuals([lane]) == {}


def lane_of_risk(
    risk: str | None,
    counts: dict[FindingStage, StageCounts] | None = None,
    outcome: LaneOutcome = LaneOutcome.LANDED,
    *,
    sample: Sample | None = None,
    recut: bool | None = None,
    routing: RoutingLine | None = None,
) -> RecordedLane:
    record = LaneRecord(
        outcome,
        risk=risk,
        counts={} if counts is None else counts,
        sample=sample,
        recut=recut,
        routing=routing,
    )
    return RecordedLane(RELEASED_AT, record)


def gate_blocking(findings: int) -> dict[FindingStage, StageCounts]:
    return {FindingStage.GATE: StageCounts(0, findings)}


def block_summaries(lanes: list[RecordedLane]) -> list[tuple[str | None, int]]:
    return [(block.risk, block.lanes) for block in measure(NOVEMBER, lanes).risks]


@pytest.mark.parametrize(
    ("lanes", "expected"),
    [
        pytest.param([], [], id="no-lane-has-no-block"),
        pytest.param(
            [lane_of_risk("normal"), lane_of_risk("material"), lane_of_risk("normal")],
            [("material", 1), ("normal", 2)],
            id="one-block-per-risk-ordered-by-name",
        ),
        pytest.param(
            [lane_of_risk(None), lane_of_risk("zeta"), lane_of_risk("alpha")],
            [("alpha", 1), ("zeta", 1), (None, 1)],
            id="lanes-without-a-risk-come-last",
        ),
        pytest.param([lane_of_risk("normal")], [("normal", 1)], id="no-none-block-without-lanes"),
    ],
)
def test_a_group_has_one_block_per_risk_class_its_lanes_state(
    lanes: list[RecordedLane], expected: list[tuple[str | None, int]]
) -> None:
    """Spec: STATS-23, STATS-25."""
    assert block_summaries(lanes) == expected


def test_a_block_counts_the_outcomes_of_its_own_lanes() -> None:
    """Spec: STATS-23."""
    lanes = [
        lane_of_risk("normal"),
        lane_of_risk("normal", outcome=LaneOutcome.ABANDONED),
        lane_of_risk("material"),
    ]

    blocks = {block.risk: block.outcomes for block in measure(NOVEMBER, lanes).risks}

    assert blocks == {
        "normal": {LaneOutcome.LANDED: 1, LaneOutcome.ABANDONED: 1},
        "material": {LaneOutcome.LANDED: 1, LaneOutcome.ABANDONED: 0},
    }


def test_a_stage_total_sums_the_known_values_and_counts_the_lanes_that_state_none() -> None:
    """Spec: STATS-24."""
    lanes = [
        lane_of_risk("material", {FindingStage.CI: StageCounts(2, 3, 1)}),
        lane_of_risk("material", {FindingStage.CI: StageCounts(1, None, None)}),
        lane_of_risk("material"),
    ]

    stages = measure(NOVEMBER, lanes).risks[0].stages

    ci, review = stages[FindingStage.CI], stages[FindingStage.REVIEW]
    assert [(figure.total, figure.n, figure.unknown) for figure in (ci.fix_rounds, ci.misses)] == [
        (3, 2, 1),
        (1, 1, 2),
    ]
    assert [
        (figure.total, figure.n, figure.unknown) for figure in (review.fix_rounds, review.misses)
    ] == [
        (None, 0, 3),
        (None, 0, 3),
    ]


def test_a_block_counts_each_stated_sample_and_the_lanes_that_state_none() -> None:
    """Spec: STATS-28."""
    lanes = [
        lane_of_risk("normal", sample=Sample.TAKEN),
        lane_of_risk("normal", sample=Sample.TAKEN),
        lane_of_risk("normal", sample=Sample.NONE),
        lane_of_risk("normal", sample=Sample.SKIPPED),
        lane_of_risk("normal"),
    ]

    sample = measure(NOVEMBER, lanes).risks[0].sample

    assert (dict(sample.counts), sample.unknown) == (
        {Sample.TAKEN: 2, Sample.NONE: 1, Sample.SKIPPED: 1},
        1,
    )


@pytest.mark.parametrize(
    ("lanes", "expected"),
    [
        pytest.param(
            [
                lane_of_risk("normal", gate_blocking(3), sample=Sample.TAKEN),
                lane_of_risk("normal", gate_blocking(1), sample=Sample.TAKEN),
                lane_of_risk("normal", sample=Sample.TAKEN),
                lane_of_risk("normal", gate_blocking(5)),
                lane_of_risk("normal", gate_blocking(9), sample=Sample.SKIPPED),
                lane_of_risk("normal", gate_blocking(9), sample=Sample.NONE),
            ],
            (4, 2, 2),
            id="taken-lanes-sum-and-unknown-ones-count",
        ),
        pytest.param(
            [lane_of_risk("normal", gate_blocking(2), sample=Sample.NONE)],
            (None, 0, 0),
            id="no-taken-or-unknown-lane-has-no-total",
        ),
    ],
)
def test_the_leak_sums_the_gate_findings_of_the_taken_lanes_and_counts_the_unknown_ones(
    lanes: list[RecordedLane], expected: tuple[int | None, int, int]
) -> None:
    """Spec: STATS-29."""
    leak = measure(NOVEMBER, lanes).risks[0].leak

    assert leak is not None
    counted = (leak.total, leak.n, leak.unknown)

    assert counted == expected


def test_a_material_block_has_no_leak_whatever_its_lanes_state() -> None:
    """Spec: STATS-32."""
    lanes = [lane_of_risk("material", gate_blocking(2), sample=Sample.TAKEN)]

    assert measure(NOVEMBER, lanes).risks[0].leak is None


@pytest.mark.parametrize(
    ("lanes", "expected"),
    [
        pytest.param(
            [
                lane_of_risk("normal", recut=True),
                lane_of_risk("normal", recut=False),
                lane_of_risk("normal", recut=True),
                lane_of_risk("normal"),
            ],
            (2, 3, 1),
            id="a-recut-counts-one-a-none-zero-and-an-unstated-lane-unknown",
        ),
        pytest.param([lane_of_risk("normal")], (None, 0, 1), id="no-stating-lane-has-no-total"),
    ],
)
def test_the_recuts_count_a_stated_recut_as_one_and_a_stated_none_as_zero(
    lanes: list[RecordedLane], expected: tuple[int | None, int, int]
) -> None:
    """Spec: STATS-30."""
    recuts = measure(NOVEMBER, lanes).risks[0].recuts

    counted = (recuts.total, recuts.n, recuts.unknown)

    assert counted == expected


def stating(stages: dict[RoutingStage, str]) -> RoutingLine:
    return RoutingLine(stages=stages, fix_rounds=0, blocking=0, experiment=None)


def misses_at(misses: dict[FindingStage, int | None]) -> dict[FindingStage, StageCounts]:
    return {stage: StageCounts(0, 0, count) for stage, count in misses.items()}


def totals_of(*figures: StageTotal | None) -> list[tuple[int | None, int, int] | None]:
    return [None if f is None else (f.total, f.n, f.unknown) for f in figures]


@pytest.mark.parametrize(
    ("misses", "with_miss", "without_ci"),
    [
        pytest.param(
            {FindingStage.GATE: 1, FindingStage.CI: 0, FindingStage.TEST: None},
            (None, 0, 1),
            (None, 0, 1),
            id="an-unknown-stage-leaves-the-lane-unknown-though-another-stage-has-a-miss",
        ),
        pytest.param(
            {
                FindingStage.REVIEW: 2,
                FindingStage.GATE: 0,
                FindingStage.CI: 0,
                FindingStage.TEST: 0,
            },
            (0, 1, 0),
            (0, 1, 0),
            id="a-review-miss-is-no-later-miss",
        ),
        pytest.param(
            {FindingStage.GATE: 0, FindingStage.CI: 1, FindingStage.TEST: 0},
            (1, 1, 0),
            (0, 1, 0),
            id="a-ci-miss-counts-only-with-ci",
        ),
    ],
)
def test_a_lane_counts_once_in_the_block_when_a_later_stage_missed_and_is_known_only_when_all_are(
    misses: dict[FindingStage, int | None],
    with_miss: tuple[int | None, int, int],
    without_ci: tuple[int | None, int, int],
) -> None:
    """Spec: STATS-38, STATS-39, STATS-41."""
    block = measure(NOVEMBER, [lane_of_risk("normal", misses_at(misses))]).risks[0]

    assert totals_of(block.lanes_with_miss, block.lanes_with_miss_not_ci) == [with_miss, without_ci]


def test_a_review_choice_counts_the_lanes_whose_only_miss_is_at_test() -> None:
    """Spec: STATS-35, STATS-36."""
    lane = lane_of_risk(
        "normal",
        misses_at({FindingStage.GATE: 0, FindingStage.CI: 0, FindingStage.TEST: 1}),
        routing=stating({RoutingStage.REVIEW: "x/high"}),
    )

    review = measure(NOVEMBER, [lane]).risks[0].by_choice[RoutingStage.REVIEW]["x/high"]

    assert totals_of(review.lanes_with_miss, review.lanes_with_miss_not_ci) == [
        (1, 1, 0),
        (1, 1, 0),
    ]


def test_a_gate_choice_does_not_count_the_gates_own_miss_against_itself() -> None:
    """Spec: STATS-35, STATS-36."""
    lane = lane_of_risk(
        "normal",
        misses_at({FindingStage.GATE: 1, FindingStage.CI: 0, FindingStage.TEST: 0}),
        routing=stating({RoutingStage.REVIEW: "x/high", RoutingStage.GATE: "y/high"}),
    )

    by_choice = measure(NOVEMBER, [lane]).risks[0].by_choice

    gate = by_choice[RoutingStage.GATE]["y/high"]
    review = by_choice[RoutingStage.REVIEW]["x/high"]
    assert totals_of(gate.misses, gate.lanes_with_miss, gate.lanes_with_miss_not_ci) == [
        (1, 1, 0),
        (0, 1, 0),
        (0, 1, 0),
    ]
    assert totals_of(review.lanes_with_miss, review.lanes_with_miss_not_ci) == [
        (1, 1, 0),
        (1, 1, 0),
    ]


def test_a_test_choice_has_no_lane_count_whether_or_not_its_lane_states_misses() -> None:
    """Spec: STATS-37."""
    lanes = [
        lane_of_risk(
            "normal",
            misses_at({FindingStage.TEST: 1}),
            routing=stating({RoutingStage.TEST: "x/high"}),
        ),
        lane_of_risk("normal", routing=stating({RoutingStage.TEST: "x/high"})),
    ]

    test = measure(NOVEMBER, lanes).risks[0].by_choice[RoutingStage.TEST]["x/high"]

    assert (test.lanes, test.lanes_with_miss, test.lanes_with_miss_not_ci) == (2, None, None)


def test_a_lane_that_states_no_review_choice_counts_in_the_stage_totals_and_in_no_choice() -> None:
    """Spec: STATS-35."""
    lane = RecordedLane(
        RELEASED_AT,
        LaneRecord(
            LaneOutcome.LANDED, risk="normal", counts={FindingStage.REVIEW: StageCounts(3, 0, 0)}
        ),
    )

    block = measure(NOVEMBER, [lane]).risks[0]

    assert totals_of(block.stages[FindingStage.REVIEW].fix_rounds) == [(3, 1, 0)]
    assert block.by_choice[RoutingStage.REVIEW] == {}
    assert RoutingStage.LAND not in block.by_choice


def lane_built_by(
    choice: str, fix_rounds: int, blocking: int, misses: tuple[int, int, int, int] | None
) -> RecordedLane:
    """A `normal` lane whose build and fix state `choice`, with its routing totals and misses at
    `review`, `gate`, `ci`, `test` (none stated for `None`)."""
    stages = (FindingStage.REVIEW, FindingStage.GATE, FindingStage.CI, FindingStage.TEST)
    return lane_of_risk(
        "normal",
        {} if misses is None else misses_at(dict(zip(stages, misses, strict=True))),
        routing=RoutingLine(
            stages={RoutingStage.BUILD: choice, RoutingStage.FIX: choice},
            fix_rounds=fix_rounds,
            blocking=blocking,
            experiment=None,
        ),
    )


@pytest.mark.parametrize("stage", [RoutingStage.BUILD, RoutingStage.FIX])
def test_a_build_or_fix_choice_sums_the_lanes_rounds_and_findings_and_their_misses_after_review(
    stage: RoutingStage,
) -> None:
    """Spec: STATS-43."""
    lanes = [
        lane_built_by("x/high", 2, 3, (5, 1, 0, 0)),
        lane_built_by("x/high", 1, 0, (0, 0, 0, 0)),
        lane_built_by("y/low", 4, 4, None),
    ]

    choices = measure(NOVEMBER, lanes).risks[0].by_choice[stage]

    assert totals_of(choices["x/high"].fix_rounds, choices["x/high"].blocking) == [
        (3, 2, 0),
        (3, 2, 0),
    ]
    assert totals_of(choices["x/high"].misses) == [(1, 2, 0)]
    assert totals_of(choices["y/low"].fix_rounds, choices["y/low"].misses) == [
        (4, 1, 0),
        (None, 0, 1),
    ]


@pytest.mark.parametrize(
    ("misses", "expected"),
    [
        pytest.param(
            (0, 0, 0, 1), [(1, 1, 0), (1, 1, 0)], id="a-test-miss-counts-with-and-without-ci"
        ),
        pytest.param((0, 0, 1, 0), [(1, 1, 0), (0, 1, 0)], id="a-ci-miss-counts-only-with-ci"),
        pytest.param(
            (2, 0, 0, 0), [(0, 1, 0), (0, 1, 0)], id="a-review-miss-counts-for-no-fix-choice"
        ),
    ],
)
def test_a_fix_choice_counts_a_lane_with_a_miss_at_any_stage_after_the_review(
    misses: tuple[int, int, int, int], expected: list[tuple[int | None, int, int]]
) -> None:
    """Spec: STATS-43."""
    lane = lane_built_by("x/high", 0, 0, misses)

    fix = measure(NOVEMBER, [lane]).risks[0].by_choice[RoutingStage.FIX]["x/high"]

    assert totals_of(fix.lanes_with_miss, fix.lanes_with_miss_not_ci) == expected


@pytest.mark.parametrize(
    ("risk", "stage", "expected"),
    [
        pytest.param("normal", RoutingStage.GATE, (1, 1, 0), id="a-normal-choice-has-a-leak"),
        pytest.param("material", RoutingStage.BUILD, None, id="a-material-build-choice-has-none"),
        pytest.param("material", RoutingStage.TEST, None, id="a-material-test-choice-has-none"),
    ],
)
def test_a_choice_has_the_leak_of_its_lanes_and_none_in_a_material_block(
    risk: str, stage: RoutingStage, expected: tuple[int | None, int, int] | None
) -> None:
    """Spec: STATS-45."""
    lane = lane_of_risk(
        risk,
        gate_blocking(1),
        sample=Sample.TAKEN,
        routing=stating({stage: "x/high"}),
    )

    leak = measure(NOVEMBER, [lane]).risks[0].by_choice[stage]["x/high"].leak

    assert totals_of(leak) == [expected]
