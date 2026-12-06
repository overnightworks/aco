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


@pytest.fixture
def world(lane_record_runs_world: World) -> World:
    return lane_record_runs_world


def test_a_start_tip_that_merges_trunk_onto_the_earlier_end_tip_follows(
    world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-54. Example: E-LANREC-12."""
    earlier_end = commit_on(world.directory, "lane.txt")
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *add_arguments(world, FIRST_RUN, end_tip=earlier_end))
    commit_on(github_clone, "trunk.txt")
    real_git(world.directory, "merge", "-q", "--no-edit", "main")
    merged = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()

    begun = world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", merged, "--json"))

    stored = world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is True
    assert json.loads(begun.stdout)["follows"] is True


def test_a_start_tip_that_does_not_descend_from_the_earlier_end_tip_does_not_follow(
    world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-54."""
    commit_on(world.directory, "lane.txt")
    earlier_end = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *add_arguments(world, FIRST_RUN, end_tip=earlier_end))
    elsewhere = commit_on(github_clone, "trunk.txt")

    begun = world.run(
        capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", elsewhere, "--json")
    )

    stored = world.stored_runs()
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
    world: World,
    capsys: pytest.CaptureFixture[str],
    first_flags: tuple[str, ...],
    first_follows: bool,
) -> None:
    """Spec: LANREC-54, LANREC-65."""
    world.run(capsys, *begin_arguments(world, FIRST_RUN, *first_flags))

    stored = world.stored_runs()

    assert stored is not None
    assert stored.runs[0].follows is first_follows


def test_a_run_after_one_that_has_no_end_tip_yet_does_not_follow(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-65."""
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    head = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()

    world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", head))

    stored = world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is False


def test_a_run_after_an_unreadable_end_tip_does_not_follow(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-65."""
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *add_arguments(world, FIRST_RUN, end_tip="e" * 40))
    head = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()

    world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", head))

    stored = world.stored_runs()
    assert stored is not None
    assert stored.runs[1].follows is False


def add_a_lost_run_late(
    world: World, capsys: pytest.CaptureFixture[str], *, late_end_tip: str, second_start_tip: str
) -> None:
    """Run 1 begins, run 2 begins at `second_start_tip` and is added, then run 1 is added late
    with `late_end_tip`."""
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", second_start_tip))
    world.run(capsys, *add_arguments(world, SECOND_RUN, end_tip=second_start_tip))
    added = world.run(capsys, *add_arguments(world, FIRST_RUN, end_tip=late_end_tip))
    assert added.status == 0, added.stderr


def shown_completeness(world: World, capsys: pytest.CaptureFixture[str]) -> object:
    shown = world.run(capsys, "lane-record", "show", *world.claim_target, "--json")
    return json.loads(shown.stdout)["complete"]


def test_a_lost_run_added_late_with_an_end_tip_the_next_run_descends_from_makes_it_follow(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-116, LANREC-76."""
    lost_end = commit_on(world.directory, "lost.txt")
    next_start = commit_on(world.directory, "next.txt")

    add_a_lost_run_late(world, capsys, late_end_tip=lost_end, second_start_tip=next_start)

    stored = world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, True]
    assert shown_completeness(world, capsys) is True


def test_a_lost_run_added_late_with_an_end_tip_the_next_run_does_not_descend_from_leaves_it(
    world: World, capsys: pytest.CaptureFixture[str], github_clone: Path
) -> None:
    """Spec: LANREC-116, LANREC-75."""
    commit_on(world.directory, "lane.txt")
    elsewhere = commit_on(github_clone, "trunk.txt")
    next_start = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()

    add_a_lost_run_late(world, capsys, late_end_tip=elsewhere, second_start_tip=next_start)

    stored = world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, False]
    assert shown_completeness(world, capsys) is False


def test_a_lost_run_added_late_leaves_an_entry_with_an_unreadable_start_tip_unfollowing(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-117, LANREC-65."""
    lost_end = commit_on(world.directory, "lost.txt")

    add_a_lost_run_late(world, capsys, late_end_tip=lost_end, second_start_tip="f" * 40)

    stored = world.stored_runs()
    assert stored is not None
    assert [entry.follows for entry in stored.runs] == [True, False]


def test_a_run_begun_and_never_added_still_counts_as_lost(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-75, LANREC-117."""
    next_start = commit_on(world.directory, "next.txt")
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", next_start))
    world.run(capsys, *add_arguments(world, SECOND_RUN, end_tip=next_start))

    assert shown_completeness(world, capsys) is False


def test_a_hand_step_stored_as_its_own_run_keeps_the_runs_around_it_in_one_chain(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-118, LANREC-54."""
    first_end = commit_on(world.directory, "first.txt")
    hand_end = commit_on(world.directory, "hand.txt")
    world.run(capsys, *begin_arguments(world, FIRST_RUN))
    world.run(capsys, *add_arguments(world, FIRST_RUN, end_tip=first_end))
    world.run(capsys, *begin_arguments(world, "hand", "--start-tip", first_end))
    world.run(capsys, *add_arguments(world, "hand", end_tip=hand_end))
    world.run(capsys, *begin_arguments(world, SECOND_RUN, "--start-tip", hand_end))
    world.run(capsys, *add_arguments(world, SECOND_RUN, end_tip=hand_end))

    assert shown_completeness(world, capsys) is True
