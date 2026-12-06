"""`aco lane-record begin` and `aco lane-record add` judge whether a run follows the run before
it, at its begin and again when that run is added late (`docs/specs/lane-record.spec.md`, "Stored
runs")."""

import json
from pathlib import Path

import pytest
from cli_fixtures import real_git
from lane_record_runs_world import (
    END_TIP,
    FIRST_RUN,
    SECOND_RUN,
    World,
    add_arguments,
    begin_arguments,
    commit_on,
)

pytestmark = pytest.mark.integration


def test_a_start_tip_that_merges_trunk_onto_the_earlier_end_tip_follows(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-54. Example: E-LANREC-12."""
    earlier_end = commit_on(lane_record_runs_world.directory, "lane.txt")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=earlier_end)
    )
    commit_on(github_clone, "trunk.txt")
    real_git(lane_record_runs_world.directory, "merge", "-q", "--no-edit", "main")
    merged = real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()

    begun = lane_record_runs_world.run(
        capsys,
        *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", merged, "--json"),
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is True
    assert json.loads(begun.stdout)["follows"] is True


def test_a_start_tip_that_does_not_descend_from_the_earlier_end_tip_does_not_follow(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-54."""
    commit_on(lane_record_runs_world.directory, "lane.txt")
    earlier_end = real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=earlier_end)
    )
    elsewhere = commit_on(github_clone, "trunk.txt")

    begun = lane_record_runs_world.run(
        capsys,
        *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", elsewhere, "--json"),
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is False
    assert json.loads(begun.stdout)["follows"] is False


@pytest.mark.parametrize(
    "first_flags, first_follows",
    [
        pytest.param((), True, id="first-run-without-a-start-tip"),
        pytest.param(("--start-tip", END_TIP), False, id="first-run-with-a-start-tip"),
        pytest.param(("--start-tip", "f" * 40), False, id="first-run-with-an-unreadable-tip"),
    ],
)
def test_the_first_run_follows_only_without_a_start_tip(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    first_flags: tuple[str, ...],
    first_follows: bool,
) -> None:
    """Spec: LANREC-54, LANREC-65."""
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, *first_flags)
    )

    stored = lane_record_runs_world.stored_runs()

    assert stored is not None
    assert stored.runs[0].follows is first_follows


def test_a_run_after_one_that_has_no_end_tip_yet_does_not_follow(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-65."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    head = real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()

    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", head)
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is False


def test_a_run_after_an_unreadable_end_tip_does_not_follow(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-65."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip="e" * 40)
    )
    head = real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()

    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", head)
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is False


def add_a_lost_run_late(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    *,
    late_end_tip: str,
    second_start_tip: str,
) -> None:
    """Run 1 begins, run 2 begins at `second_start_tip` and is added, then run 1 is added late
    with `late_end_tip`."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys,
        *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", second_start_tip),
    )
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, SECOND_RUN, end_tip=second_start_tip)
    )
    added = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=late_end_tip)
    )
    assert added.status == 0, added.stderr


def shown_completeness(lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]) -> object:
    shown = lane_record_runs_world.run(
        capsys, "lane-record", "show", *lane_record_runs_world.claim_target, "--json"
    )
    return json.loads(shown.stdout)["complete"]


def test_a_lost_run_added_late_with_an_end_tip_the_next_run_descends_from_makes_it_follow(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-116, LANREC-76."""
    lost_end = commit_on(lane_record_runs_world.directory, "lost.txt")
    next_start = commit_on(lane_record_runs_world.directory, "next.txt")

    add_a_lost_run_late(
        lane_record_runs_world, capsys, late_end_tip=lost_end, second_start_tip=next_start
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, True]
    assert shown_completeness(lane_record_runs_world, capsys) is True


def test_a_lost_run_added_late_with_an_end_tip_the_next_run_does_not_descend_from_leaves_it(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-116, LANREC-75."""
    commit_on(lane_record_runs_world.directory, "lane.txt")
    elsewhere = commit_on(github_clone, "trunk.txt")
    next_start = real_git(lane_record_runs_world.directory, "rev-parse", "HEAD").stdout.strip()

    add_a_lost_run_late(
        lane_record_runs_world, capsys, late_end_tip=elsewhere, second_start_tip=next_start
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, False]
    assert shown_completeness(lane_record_runs_world, capsys) is False


def test_a_lost_run_added_late_leaves_an_entry_with_an_unreadable_start_tip_unfollowing(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-117, LANREC-65."""
    lost_end = commit_on(lane_record_runs_world.directory, "lost.txt")

    add_a_lost_run_late(
        lane_record_runs_world, capsys, late_end_tip=lost_end, second_start_tip="f" * 40
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, False]


def test_a_run_begun_and_never_added_still_counts_as_lost(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-75, LANREC-117."""
    next_start = commit_on(lane_record_runs_world.directory, "next.txt")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", next_start)
    )
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, SECOND_RUN, end_tip=next_start)
    )

    assert shown_completeness(lane_record_runs_world, capsys) is False


def test_a_hand_step_stored_as_its_own_run_keeps_the_runs_around_it_in_one_chain(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-118, LANREC-54."""
    first_end = commit_on(lane_record_runs_world.directory, "first.txt")
    hand_end = commit_on(lane_record_runs_world.directory, "hand.txt")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, FIRST_RUN, end_tip=first_end)
    )
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, "hand", "--start-tip", first_end)
    )
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, "hand", end_tip=hand_end)
    )
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", hand_end)
    )
    lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, SECOND_RUN, end_tip=hand_end)
    )

    assert shown_completeness(lane_record_runs_world, capsys) is True
