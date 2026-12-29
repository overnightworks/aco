"""`aco lane-record show` through the CLI on real git, under both storages: the runs stored with a
claim, whether the lane is complete and the figures computed from them, as text and as JSON
(`docs/specs/lane-record.spec.md`, LANREC-71..LANREC-88)."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

import pytest
from claim_worktrees import assert_json_refusal_object
from cli_fixtures import real_git
from git_on_path import git_on_path
from lane_record_fixtures import (
    UNKNOWN,
    four,
    lane_record_object,
    marked,
    write_lane_record_file,
)
from lane_record_runs_world import (
    END_TIP,
    FIRST_RUN,
    OTHER_AGENT,
    OTHER_TIP,
    SECOND_RUN,
    STAGES_RAN,
    World,
    add_arguments,
    begin_arguments,
    chained_runs,
    commit_on,
    record_stating,
)

from aco import items, lane_runs, protocol, store
from aco.routing_stage import RoutingStage
from aco.untyped_data import is_records, is_table

pytestmark = pytest.mark.integration


ENVELOPE_KEYS = ["ok", "reason", "item", "branch", "claim_id", "runs", "complete", "lane"]
NO_STAGES = dict.fromkeys(RoutingStage, UNKNOWN)


class Start(StrEnum):
    """Where a run begins, relative to the commit every run ended at."""

    NOWHERE = "nowhere"
    AFTER_THE_EARLIER_RUN = "after-the-earlier-run"
    ELSEWHERE = "elsewhere"


@dataclass(frozen=True)
class Step:
    """One run a scenario begins and, with `ran`, adds with a record that states `changes` over a
    valid one."""

    run: str
    start: Start = Start.NOWHERE
    ran: tuple[RoutingStage, ...] | None = STAGES_RAN
    changes: dict[str, object] = field(default_factory=dict[str, object])


def head_of(lane_record_runs_world: World) -> str:
    return real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()


def play(lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], *steps: Step) -> str:
    """Begin and add every step in order as the claim's holder; the commit all tips name."""
    head = head_of(lane_record_runs_world)
    start_flags = {
        Start.NOWHERE: (),
        Start.AFTER_THE_EARLIER_RUN: ("--start-tip", head),
        Start.ELSEWHERE: ("--start-tip", OTHER_TIP),
    }
    for step in steps:
        began = lane_record_runs_world.run(
            capsys, *begin_arguments(lane_record_runs_world, step.run, *start_flags[step.start])
        )
        assert began.status == 0, began.stderr
        if step.ran is not None:
            file = write_lane_record_file(
                lane_record_runs_world.scratch, lane_record_object(**step.changes)
            )
            added = lane_record_runs_world.run(
                capsys,
                *add_arguments(
                    lane_record_runs_world, step.run, file=file, end_tip=head, stages=step.ran
                ),
            )
            assert added.status == 0, added.stderr
    return head


def show(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], *flags: str
) -> tuple[int | str | None, str, str]:
    """The status, stdout and stderr of `aco lane-record show`."""
    shown = lane_record_runs_world.run(
        capsys, "lane-record", "show", *lane_record_runs_world.claim_target, *flags
    )
    return shown.status, shown.stdout, shown.stderr


def shown_json(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> dict[str, object]:
    status, stdout, stderr = show(lane_record_runs_world, capsys, "--json")
    assert (status, stderr) == (0, "")
    return json.loads(stdout)


def pick(shown: Mapping[str, object], path: str) -> object:
    """The value at the dotted `path` of the shown object."""
    value: object = shown
    for key in path.split("."):
        assert is_table(value)
        value = value[key]
    return value


def shown_runs(shown: Mapping[str, object]) -> list[dict[str, object]]:
    runs = shown["runs"]
    assert is_records(runs)
    return runs


def test_a_claim_without_runs_shows_none_and_a_null_lane(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-71, LANREC-88."""
    as_text = show(lane_record_runs_world, capsys)
    as_json = show(lane_record_runs_world, capsys, "--json")

    assert as_text == (0, f"{lane_record_runs_world.label} has no stored runs\n", "")
    assert as_json[0] == 0
    assert json.loads(as_json[1]) == {
        "ok": True,
        "reason": "shown",
        "item": items.parse_item_reference(lane_record_runs_world.item),
        "branch": lane_record_runs_world.claim().branch,
        "claim_id": lane_record_runs_world.claim().claim_id,
        "runs": [],
        "complete": None,
        "lane": None,
    }


def test_one_run_that_ran_build_and_review_shows_its_record_and_the_lane_computed_from_it(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-71, LANREC-84, LANREC-85, LANREC-86."""
    head = play(lane_record_runs_world, capsys, Step(FIRST_RUN))

    shown = shown_json(lane_record_runs_world, capsys)

    stated = lane_record_object()
    assert shown == {
        "ok": True,
        "reason": "shown",
        "item": items.parse_item_reference(lane_record_runs_world.item),
        "branch": lane_record_runs_world.claim().branch,
        "claim_id": lane_record_runs_world.claim().claim_id,
        "runs": [
            {
                "run": FIRST_RUN,
                "start_tip": None,
                "follows": True,
                "end_tip": head,
                "ran": ["build", "review"],
                "record": stated,
            }
        ],
        "complete": True,
        "lane": {
            "stages": {
                "build": "sonnet-5.5/high",
                "fix": "none",
                "review": "opus-5.5/medium",
                "test": "none",
                "gate": "none",
                "land": "haiku-5.5/low",
            },
            "fix_rounds": four(1, 0, 2, 0),
            "blocking": four(3, 0, 1, 0),
            "misses": four(0, 0, 1, 0),
            "verdicts": stated["verdicts"],
            "risk": "normal",
            "experiment": "builder-sonnet",
            "sample": None,
            "recut": None,
        },
    }
    assert list(shown) == ENVELOPE_KEYS


def test_a_run_that_states_a_sample_shows_it_in_its_record_and_in_the_lane_with_a_null_recut(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-110, LANREC-85."""
    play(lane_record_runs_world, capsys, Step(FIRST_RUN, changes={"sample": "taken"}))

    shown = shown_json(lane_record_runs_world, capsys)
    printed = show(lane_record_runs_world, capsys)[1]

    stated = shown_runs(shown)[0]["record"]
    assert is_table(stated)
    assert (stated["sample"], "recut" in stated) == ("taken", False)
    assert (pick(shown, "lane.sample"), pick(shown, "lane.recut")) == ("taken", None)
    assert printed.splitlines()[-1].endswith('"sample":"taken","recut":null}')


def assert_shown(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    steps: tuple[Step, ...],
    expected: dict[str, object],
) -> None:
    """After `steps` play, the values `show --json` holds at the dotted paths of `expected`."""
    play(lane_record_runs_world, capsys, *steps)

    shown = shown_json(lane_record_runs_world, capsys)

    assert {path: pick(shown, path) for path in expected} == expected


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        pytest.param(
            (Step(FIRST_RUN, ran=None),),
            {
                "complete": False,
                "runs": [
                    {
                        "run": FIRST_RUN,
                        "start_tip": None,
                        "follows": True,
                        "end_tip": None,
                        "ran": None,
                        "record": None,
                    }
                ],
                "lane.stages": NO_STAGES,
                "lane.fix_rounds": None,
                "lane.blocking": None,
                "lane.misses": None,
                "lane.risk": None,
                "lane.experiment": None,
                "lane.verdicts": [],
            },
            id="the-only-run-is-begun-without-a-record",
        ),
        pytest.param(
            (
                Step(FIRST_RUN),
                Step(
                    SECOND_RUN,
                    Start.ELSEWHERE,
                    ran=(RoutingStage.REVIEW,),
                    changes={"stages": marked("two")},
                ),
            ),
            {
                "complete": False,
                "lane.fix_rounds": None,
                "lane.blocking": None,
                "lane.misses": None,
                "lane.stages.review": "review-two/low",
                "lane.stages.build": "sonnet-5.5/high",
            },
            id="a-run-does-not-follow-the-earlier-one",
        ),
        pytest.param(
            (Step(FIRST_RUN, Start.ELSEWHERE),),
            {"complete": False, "lane.stages.build": None, "lane.fix_rounds": None},
            id="the-first-run-has-a-start-tip",
        ),
    ],
)
def test_a_lost_run_makes_the_lane_incomplete_and_the_figures_it_could_state_unknown(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    steps: tuple[Step, ...],
    expected: dict[str, object],
) -> None:
    """Spec: LANREC-75, LANREC-76, LANREC-77, LANREC-78, LANREC-82."""
    assert_shown(lane_record_runs_world, capsys, steps, expected)


def test_a_lane_in_which_no_run_ran_build_shows_build_none_and_a_judged_review(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-77, LANREC-79."""
    steps = (Step(FIRST_RUN, ran=(RoutingStage.REVIEW,), changes={"stages": marked("one")}),)
    expected: dict[str, object] = {
        "complete": True,
        "lane.stages.build": "none",
        "lane.stages.review": "review-one/low",
    }

    assert_shown(lane_record_runs_world, capsys, steps, expected)


def test_two_chained_runs_show_the_first_build_the_last_review_summed_counts_and_both_verdicts(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-76, LANREC-77, LANREC-78, LANREC-80, LANREC-81, LANREC-83."""
    steps = (
        Step(
            FIRST_RUN,
            ran=(RoutingStage.BUILD, RoutingStage.REVIEW),
            changes={
                "stages": marked("one"),
                "fix_rounds": four(1, 0, 0, 0),
                "blocking": four(2, 0, 0, 0),
                "misses": four(1, 0, 0, 0),
                "verdicts": [{"stage": "review", "verdict": "revise", "sha": "1" * 40}],
            },
        ),
        Step(
            SECOND_RUN,
            Start.AFTER_THE_EARLIER_RUN,
            ran=(RoutingStage.BUILD, RoutingStage.REVIEW),
            changes={
                "stages": marked("two"),
                "fix_rounds": four(0, 0, 3, 0),
                "blocking": four(1, 0, 4, 0),
                "misses": four(0, 0, 1, 0),
                "verdicts": [{"stage": "review", "verdict": "approve", "sha": "2" * 40}],
            },
        ),
    )
    expected: dict[str, object] = {
        "complete": True,
        "lane.stages.build": "build-one/low",
        "lane.stages.review": "review-two/low",
        "lane.stages.fix": "none",
        "lane.stages.land": "land-two/low",
        "lane.fix_rounds": four(1, 0, 3, 0),
        "lane.blocking": four(3, 0, 4, 0),
        "lane.misses": four(1, 0, 1, 0),
        "lane.verdicts": [
            {"stage": "review", "verdict": "revise", "sha": "1" * 40},
            {"stage": "review", "verdict": "approve", "sha": "2" * 40},
        ],
    }

    assert_shown(lane_record_runs_world, capsys, steps, expected)


def test_a_run_that_starts_at_a_merge_of_trunk_onto_the_earlier_end_tip_follows(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-75, LANREC-54."""
    earlier_end = commit_on(lane_record_runs_world.directory, "lane.txt")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=earlier_end)
    )
    commit_on(github_clone, "trunk.txt")
    real_git(lane_record_runs_world.directory, "merge", "-q", "--no-edit", "main")
    merged = head_of(lane_record_runs_world)
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", merged)
    )
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, SECOND_RUN, end_tip=merged)
    )

    shown = shown_json(lane_record_runs_world, capsys)

    assert (shown["complete"], [run["follows"] for run in shown_runs(shown)]) == (
        True,
        [True, True],
    )


def test_a_session_that_does_not_hold_the_claim_may_show_it(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-72."""
    play(lane_record_runs_world, capsys, Step(FIRST_RUN))
    monkeypatch.setenv("ACO_AGENT", OTHER_AGENT)

    status, stdout, stderr = show(lane_record_runs_world, capsys, "--json")

    assert (status, stderr, json.loads(stdout)["reason"]) == (0, "", "shown")


def test_the_old_holders_begun_run_is_shown_without_a_record_after_a_handover(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-75, LANREC-61."""
    play(lane_record_runs_world, capsys, Step(FIRST_RUN, ran=None))
    lane_record_runs_world.commit_state(
        protocol.HandoverIntent(
            claim_id=lane_record_runs_world.claim().claim_id,
            previous_agent="Ada",
            agent=OTHER_AGENT,
            operation_id="op-handover",
        )
    )

    shown = shown_json(lane_record_runs_world, capsys)

    assert (shown["complete"], shown_runs(shown)[0]["record"]) == (False, None)


def test_showing_writes_nothing(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-72."""
    play(lane_record_runs_world, capsys, Step(FIRST_RUN))
    tip = lane_record_runs_world.state_tip()

    show(lane_record_runs_world, capsys)
    show(lane_record_runs_world, capsys, "--json")

    assert lane_record_runs_world.state_tip() == tip


@pytest.mark.parametrize(
    ("steps", "lines"),
    [
        pytest.param(
            (Step(FIRST_RUN),),
            [
                "run {first} of {label}: start none, end {head}, ran build review, follows",
                "lane {label}: complete",
            ],
            id="one-run-with-a-record",
        ),
        pytest.param(
            (Step(FIRST_RUN), Step(SECOND_RUN, Start.ELSEWHERE, ran=None)),
            [
                "run {first} of {label}: start none, end {head}, ran build review, follows",
                "run {second} of {label}: start {elsewhere}, no record, does not follow",
                "lane {label}: incomplete",
            ],
            id="a-run-without-a-record-that-does-not-follow",
        ),
        pytest.param(
            (Step(FIRST_RUN), Step(SECOND_RUN, Start.AFTER_THE_EARLIER_RUN, ran=None)),
            [
                "run {first} of {label}: start none, end {head}, ran build review, follows",
                "run {second} of {label}: start {head}, no record, follows",
                "lane {label}: incomplete",
            ],
            id="a-run-without-a-record",
        ),
    ],
)
def test_the_text_prints_a_line_per_run_then_the_lane_and_each_record_as_compact_json(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    steps: tuple[Step, ...],
    lines: list[str],
) -> None:
    """Spec: LANREC-73, LANREC-74. Example: E-LANREC-16."""
    head = play(lane_record_runs_world, capsys, *steps)
    shown = shown_json(lane_record_runs_world, capsys)

    status, stdout, stderr = show(lane_record_runs_world, capsys)

    printed = stdout.splitlines()
    record_lines = [line for line in printed if line.startswith("  record ")]
    records = [json.loads(line.removeprefix("  record ")) for line in record_lines]
    recorded = [run["record"] for run in shown_runs(shown) if run["record"] is not None]
    assert (status, stderr) == (0, "")
    assert [line for line in printed if line not in record_lines] == [
        line.format(
            first=FIRST_RUN,
            second=SECOND_RUN,
            label=lane_record_runs_world.label,
            head=head,
            elsewhere=OTHER_TIP,
        )
        for line in lines
    ]
    assert records == [*recorded, shown["lane"]]
    assert [line.removeprefix("  record ") for line in record_lines] == [
        json.dumps(record, separators=(",", ":")) for record in records
    ]


def test_each_record_line_stands_under_its_run_and_the_lane_record_closes_the_text(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-74."""
    play(lane_record_runs_world, capsys, Step(FIRST_RUN))

    stdout = show(lane_record_runs_world, capsys)[1]

    assert [(line.startswith("  "), line.split()[0]) for line in stdout.splitlines()] == [
        (False, "run"),
        (True, "record"),
        (False, "lane"),
        (True, "record"),
    ]


def test_an_item_without_a_live_claim_refuses_as_a_release_does(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-87, LANREC-89, REL-09."""
    released = lane_record_runs_world.run(
        capsys, "release", lane_record_runs_world.item, "--abandoned", "stopped for the day"
    )
    assert released.status == 0, released.stderr

    as_text = show(lane_record_runs_world, capsys)
    as_json = show(lane_record_runs_world, capsys, "--json")

    sentence = f"ERROR: issue {lane_record_runs_world.label} has no active build claim\n"
    assert as_text == (2, "", sentence)
    assert as_json[0] == 2
    assert as_json[2] == sentence
    assert_json_refusal_object(as_json[2], as_json[1], reason="precondition_failed")


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
@pytest.mark.parametrize(
    ("content", "readable", "defect"),
    [
        pytest.param(b"not json", True, "not valid JSON", id="not-the-stored-shape"),
        pytest.param(b"not json", False, "the object is gone", id="not-readable"),
        pytest.param(
            lane_runs.serialize_runs(chained_runs(record_stating())).replace(b"normal", b"routine"),
            True,
            "risk must be material or normal",
            id="a-risk-class-outside-the-grammar",
        ),
    ],
)
def test_stored_runs_that_cannot_be_used_refuse_as_unavailable(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    flags: tuple[str, ...],
    content: bytes,
    readable: bool,
    defect: str,
) -> None:
    """Spec: LANREC-87, LANREC-89, LANREC-62, LANREC-103."""
    stored_runs = store.hash_blob(lane_record_runs_world.directory, content)
    lane_record_runs_world.commit_state(
        protocol.RunsWriteIntent(
            claim_id=lane_record_runs_world.claim().claim_id,
            agent="Ada",
            expected=None,
            new_oid=stored_runs,
            operation_id="op-unusable",
            holder_refusal="{}".format,
            stale_refusal="never reached",
        )
    )
    if not readable:
        git_on_path(
            monkeypatch,
            lane_record_runs_world.scratch,
            failing=["cat-file", "blob", str(stored_runs)],
            stderr="fatal: the object is gone",
        )

    status, stdout, stderr = show(lane_record_runs_world, capsys, *flags)

    assert status == 2
    assert stderr.startswith(
        f"ERROR: the stored runs of {lane_record_runs_world.label} cannot be used: "
    )
    assert defect in stderr
    if flags:
        assert_json_refusal_object(stderr, stdout, reason="unavailable")
    else:
        assert stdout == ""


def test_the_end_tip_a_run_states_is_shown_as_stated(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-85."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=END_TIP)
    )

    shown = shown_json(lane_record_runs_world, capsys)

    assert shown_runs(shown)[0]["end_tip"] == END_TIP
