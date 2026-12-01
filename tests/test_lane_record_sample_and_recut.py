"""The sample and the re-cut of a lane record, written after the misses and read back from release
commits."""

import pytest

from aco.lane_record import FindingStage, LaneOutcome, LaneRecord, Sample, StageCounts, parse_record

OUTCOME_LINE = "lane_outcome: landed"


def message_of(*lines: str) -> str:
    return "\n".join(["release lane", "", OUTCOME_LINE, *lines])


@pytest.mark.parametrize(
    ("sample", "recut", "expected"),
    [
        pytest.param(
            Sample.TAKEN, True, ("lane_sample: taken", "lane_recut: yes"), id="taken-and-a-recut"
        ),
        pytest.param(
            Sample.SKIPPED, False, ("lane_sample: skipped", "lane_recut: no"), id="skipped-no-recut"
        ),
        pytest.param(None, True, ("lane_recut: yes",), id="an-unknown-sample-has-no-line"),
        pytest.param(Sample.NONE, None, ("lane_sample: none",), id="an-unknown-recut-has-no-line"),
        pytest.param(None, None, (), id="both-unknown-have-no-line"),
    ],
)
def test_the_sample_and_the_recut_are_written_after_the_misses_lines(
    sample: Sample | None, recut: bool | None, expected: tuple[str, ...]
) -> None:
    """Spec: LANREC-108."""
    record = LaneRecord(
        LaneOutcome.LANDED,
        risk="normal",
        counts={FindingStage.CI: StageCounts(fix_rounds=0, blocking=1, misses=1)},
        sample=sample,
        recut=recut,
    )

    assert record.trailers() == (
        OUTCOME_LINE,
        "lane_risk: normal",
        "lane_fix_rounds_ci: 0",
        "lane_blocking_ci: 1",
        "lane_misses_ci: 1",
        *expected,
    )


@pytest.mark.parametrize(
    ("lines", "sample", "recut"),
    [
        pytest.param(
            ("lane_recut: yes", "lane_sample: taken"), Sample.TAKEN, True, id="every-value-reads"
        ),
        pytest.param(
            ("lane_sample: skipped", "lane_recut: no"), Sample.SKIPPED, False, id="skipped-no-recut"
        ),
        pytest.param(("lane_sample: none",), Sample.NONE, None, id="a-missing-recut-is-unknown"),
        pytest.param(
            ("lane_sample: taken", "lane_sample: none", "lane_recut: no"),
            None,
            False,
            id="a-repeated-sample-is-unknown-and-the-recut-still-reads",
        ),
        pytest.param(
            ("lane_recut: yes", "lane_recut: yes", "lane_sample: none"),
            Sample.NONE,
            None,
            id="a-repeated-recut-is-unknown-and-the-sample-still-reads",
        ),
        pytest.param(
            ("lane_sample: maybe", "lane_recut: perhaps"),
            None,
            None,
            id="values-the-writer-never-writes",
        ),
        pytest.param(("lane_recut: true",), None, None, id="a-recut-written-as-a-json-boolean"),
        pytest.param(("lane_sample: Taken",), None, None, id="a-sample-in-another-case"),
        pytest.param(("lane_sample:", "lane_recut:"), None, None, id="lines-without-a-value"),
        pytest.param(("lane_sample:taken",), None, None, id="a-line-without-its-separator-space"),
    ],
)
def test_the_sample_and_the_recut_read_back_each_alone(
    lines: tuple[str, ...], sample: Sample | None, recut: bool | None
) -> None:
    """Spec: LANREC-111."""
    record = parse_record(message_of(*lines))

    assert record is not None
    assert (record.sample, record.recut) == (sample, recut)
