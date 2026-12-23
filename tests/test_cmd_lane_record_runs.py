"""`aco lane-record begin` and `aco lane-record add` through the CLI on real git, under both
storages: a begin marks a run under the claim and an add stores its record, both as the claim's
holder, in the state ref's `runs/<claim-id>.json` (`docs/specs/lane-record.spec.md`, "Stored
runs")."""

import json

import pytest
from claim_worktrees import assert_json_refusal_object
from cli_fixtures import run_cli, set_agent_identity_env
from lane_record_fixtures import four, marked, stated_verdict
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
    commit_on,
    race_before_the_push,
    record_stating,
    stale_runs_sentence,
)

from aco import agent_identity, lane_runs, protocol, store
from aco.lane_record import VerdictStage
from aco.routing_stage import RoutingStage

pytestmark = pytest.mark.integration


def test_a_begin_then_an_add_store_the_run_under_the_claims_id_and_say_so(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-52, LANREC-55, LANREC-60. Example: E-LANREC-12."""
    began = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    added = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert (began.status, began.stdout, began.stderr) == (
        0,
        f"BEGAN run {FIRST_RUN} of {lane_record_runs_world.label}\n",
        "",
    )
    assert (added.status, added.stdout, added.stderr) == (
        0,
        f"ADDED run {FIRST_RUN} to {lane_record_runs_world.label}: 1 stored\n",
        "",
    )
    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    [entry] = stored.runs
    assert (entry.run, entry.start_tip, entry.follows) == (FIRST_RUN, None, True)
    assert entry.added is not None
    assert (entry.added.end_tip, entry.added.ran) == (END_TIP, STAGES_RAN)
    assert lane_record_runs_world.runs_files() == [
        f"runs/{lane_record_runs_world.claim().claim_id}.json"
    ]


def test_two_runs_are_stored_in_begin_order_and_the_add_count_counts_added_runs(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-52, LANREC-55. Example: E-LANREC-12."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", END_TIP)
    )

    second = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, SECOND_RUN, end_tip=OTHER_TIP)
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.run for entry in stored.runs] == [FIRST_RUN, SECOND_RUN]
    assert second.stdout == f"ADDED run {SECOND_RUN} to {lane_record_runs_world.label}: 2 stored\n"


def test_the_commits_name_the_run_and_carry_no_lane_trailer_so_stats_counts_no_lane(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-60."""
    begun = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    begin_message = lane_record_runs_world.commit_message()
    added = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    add_message = lane_record_runs_world.commit_message()
    stats = run_cli(["stats", "2000-01-01..2100-01-01", "tag:unused", "--json"], capsys)

    assert (begun.status, added.status) == (0, 0)
    for message in (begin_message, add_message):
        assert message.startswith("lane-record issue ")
        assert f"intent: lane_record\nrun: {FIRST_RUN}\n" in message
        assert "\nlane_" not in message
    assert json.loads(stats.stdout)["a"]["lanes"] == 0


def test_a_repeated_begin_changes_nothing_and_says_so(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-53."""
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, "--start-tip", END_TIP)
    )
    tip = lane_record_runs_world.state_tip()

    again = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, "--start-tip", END_TIP)
    )

    assert (again.status, again.stdout) == (
        0,
        f"ALREADY BEGUN run {FIRST_RUN} of {lane_record_runs_world.label}\n",
    )
    assert lane_record_runs_world.state_tip() == tip


def test_a_repeated_begin_keeps_the_follows_judged_at_its_first_begin(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-53, LANREC-54."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN))
    tip = lane_record_runs_world.state_tip()

    again = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, "--json")
    )

    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert stored.runs[0].follows is True
    assert json.loads(again.stdout)["follows"] is True
    assert json.loads(again.stdout)["reason"] == "already_begun"
    assert lane_record_runs_world.state_tip() == tip


@pytest.mark.parametrize(
    "later",
    [
        pytest.param(("--start-tip", OTHER_TIP), id="another-start-tip"),
        pytest.param((), id="no-start-tip"),
    ],
)
def test_a_begin_of_a_begun_run_with_another_start_tip_refuses_and_writes_nothing(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], later: tuple[str, ...]
) -> None:
    """Spec: LANREC-53."""
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, "--start-tip", END_TIP)
    )
    tip = lane_record_runs_world.state_tip()

    refused = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, *later)
    )

    assert refused.status == 2
    assert refused.stderr.startswith(
        f"ERROR: run {FIRST_RUN} of {lane_record_runs_world.label} was begun"
    )
    assert lane_record_runs_world.state_tip() == tip


def test_a_begin_after_the_runs_add_refuses(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-64."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    tip = lane_record_runs_world.state_tip()

    refused = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))

    assert refused.status == 2
    assert f"run {FIRST_RUN} of {lane_record_runs_world.label}" in refused.stderr
    assert lane_record_runs_world.state_tip() == tip


def test_a_repeated_add_changes_nothing_and_says_so(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-56."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    tip = lane_record_runs_world.state_tip()

    again = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert (again.status, again.stdout) == (
        0,
        f"ALREADY ADDED run {FIRST_RUN} to {lane_record_runs_world.label}: 1 stored\n",
    )
    assert lane_record_runs_world.state_tip() == tip


def test_a_repeated_add_of_a_stored_run_judging_a_stage_ran_leaves_out_says_already_added(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-56, LANREC-121."""
    ran = (RoutingStage.BUILD,)
    stored = lane_runs.RunAdded(END_TIP, ran, record_stating())
    lane_record_runs_world.store_runs_file(
        lane_runs.serialize_runs(
            lane_runs.RunsFile((lane_runs.RunEntry(FIRST_RUN, None, True, stored),))
        )
    )
    tip = lane_record_runs_world.state_tip()

    again = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world, stages=ran))

    assert (again.status, again.stdout, again.stderr) == (
        0,
        f"ALREADY ADDED run {FIRST_RUN} to {lane_record_runs_world.label}: 1 stored\n",
        "",
    )
    assert lane_record_runs_world.state_tip() == tip


@pytest.mark.parametrize(
    ("end_tip", "stages", "file_changes"),
    [
        pytest.param(OTHER_TIP, STAGES_RAN, {}, id="end-tip"),
        pytest.param(END_TIP, (RoutingStage.BUILD,), {}, id="stages"),
        pytest.param(END_TIP, STAGES_RAN, {"risk": "material"}, id="record"),
    ],
)
def test_another_entry_under_an_added_run_id_refuses_and_writes_nothing(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    end_tip: str,
    stages: tuple[RoutingStage, ...],
    file_changes: dict[str, object],
) -> None:
    """Spec: LANREC-56, LANREC-121."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    tip = lane_record_runs_world.state_tip()
    file = lane_record_runs_world.record_file(**file_changes)

    refused = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, file=file, end_tip=end_tip, stages=stages)
    )

    assert refused.status == 2
    assert f"run {FIRST_RUN} of {lane_record_runs_world.label}" in refused.stderr
    assert lane_record_runs_world.state_tip() == tip


def test_another_entry_under_an_added_run_id_reports_its_own_json_reason(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-56, LANREC-115."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    refused = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, end_tip=OTHER_TIP, flags=("--json",))
    )

    assert refused.status == 2
    assert_json_refusal_object(refused.stderr, refused.stdout, reason="entry_conflict")


def test_an_add_of_a_run_that_was_not_begun_refuses_naming_the_begin_command(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-57. Example: E-LANREC-14."""
    refused = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert (refused.status, refused.stdout) == (2, "")
    assert refused.stderr == (
        f"ERROR: run {FIRST_RUN} of {lane_record_runs_world.label} was not begun; "
        "run aco lane-record begin first\n"
    )
    assert lane_record_runs_world.runs_files() == []


@pytest.mark.parametrize("stage", [RoutingStage.BUILD, RoutingStage.GATE])
def test_an_add_whose_ran_stage_is_none_in_the_file_refuses_contradicting_it(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], stage: RoutingStage
) -> None:
    """Spec: LANREC-66, LANREC-121."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    file = lane_record_runs_world.record_file(stages={**marked("x"), stage: "none"})

    refused = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, file=file, stages=(stage,))
    )

    assert refused.status == 2
    assert refused.stderr == f"ERROR: the record's stage {stage} is none, which --ran contradicts\n"


def test_an_add_of_a_file_that_check_refuses_refuses_with_the_same_sentence(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-66, LANREC-31."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    file = lane_record_runs_world.record_file(version=2)
    checked = run_cli(["lane-record", "check", str(file)], capsys)

    refused = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world, file=file))

    assert refused.status == checked.status == 2
    assert refused.stderr == checked.stderr


def become_the_other_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: OTHER_AGENT})


def assert_a_non_holder_is_refused_naming(
    lane_record_runs_world: World,
    takeover: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    become_the_other_agent(monkeypatch)
    tip = lane_record_runs_world.state_tip()

    begin = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN))
    add = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert begin.stderr == (
        f"ERROR: only the holder may begin a run of {lane_record_runs_world.label}; "
        f"take the claim over with `{takeover}` "
        f"(holder='Ada', this session='{OTHER_AGENT}')\n"
    )
    assert add.stderr == (
        f"ERROR: only the holder may add a run to {lane_record_runs_world.label}; "
        f"take the claim over with `{takeover}` "
        f"(holder='Ada', this session='{OTHER_AGENT}')\n"
    )
    assert (begin.status, add.status) == (2, 2)
    assert lane_record_runs_world.state_tip() == tip


def test_a_non_holder_is_refused_a_begin_and_an_add_naming_the_takeover_and_the_holder(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-63. Example: E-LANREC-13."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))

    assert_a_non_holder_is_refused_naming(
        lane_record_runs_world,
        f"aco handover {lane_record_runs_world.label.removeprefix('#')} --from Ada --reason <text>",
        capsys,
        monkeypatch,
    )


def test_a_non_holder_of_a_lane_is_refused_a_begin_and_an_add_naming_the_takeover_by_branch(
    lane_record_lane_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-63. Example: E-LANREC-13."""
    assert_a_non_holder_is_refused_naming(
        lane_record_lane_world,
        "aco handover --branch 'fix/lane-record' --from Ada --reason <text>",
        capsys,
        monkeypatch,
    )


def test_an_unclaimed_item_refuses_with_the_release_commands_sentence(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-68."""
    claim = lane_record_runs_world.claim()
    lane_record_runs_world.commit_state(
        protocol.ReleaseIntent(
            claim_id=claim.claim_id,
            agent="Ada",
            role=claim.role,
            outcome=protocol.AbandonedRelease("done"),
            operation_id="op-release",
        )
    )

    begin = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    add = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert (begin.status, add.status) == (2, 2)
    assert (
        begin.stderr == f"ERROR: issue {lane_record_runs_world.label} has no active build claim\n"
    )
    assert add.stderr == begin.stderr


def test_stored_runs_survive_a_handover_and_only_the_new_holder_may_add(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-61, HANDOVER-15."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    claim = lane_record_runs_world.claim()
    before = lane_record_runs_world.stored_runs()
    lane_record_runs_world.commit_state(
        protocol.HandoverIntent(
            claim_id=claim.claim_id,
            previous_agent="Ada",
            agent=OTHER_AGENT,
            operation_id="op-handover",
        )
    )

    late = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    become_the_other_agent(monkeypatch)
    added = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    begun = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN))

    assert lane_record_runs_world.stored_runs() != before
    assert late.status == 2
    assert f"holder='{OTHER_AGENT}', this session='Ada'" in late.stderr
    assert (added.status, begun.status) == (0, 0)
    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.run for entry in stored.runs] == [FIRST_RUN, SECOND_RUN]
    assert stored.runs[0].added is not None


def test_stored_runs_survive_a_rescope(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-61."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    claim = lane_record_runs_world.claim()
    before = lane_record_runs_world.stored_runs()
    lane_record_runs_world.commit_state(
        protocol.RescopeIntent(
            claim_id=claim.claim_id,
            agent="Ada",
            role=claim.role,
            scope=(*claim.scope, "src/extra.py"),
            operation_id="op-rescope",
        )
    )

    after = lane_record_runs_world.stored_runs()
    added = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))

    assert after == before
    assert added.status == 0


def test_a_release_removes_the_runs_file_in_its_own_commit_and_a_reclaim_starts_empty(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-67, REL-68."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world))
    claim = lane_record_runs_world.claim()
    assert lane_record_runs_world.runs_files() == [f"runs/{claim.claim_id}.json"]

    released = lane_record_runs_world.run(
        capsys, "release", lane_record_runs_world.item, "--abandoned", "stopped for the day"
    )
    assert released.status == 0, released.stderr
    assert lane_record_runs_world.runs_files() == []
    assert lane_record_runs_world.commit_message().startswith("release issue ")

    reclaimed = reclaim(lane_record_runs_world, claim, "claim-2")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN))

    stored = lane_record_runs_world.stored_runs(reclaimed.claim_id)
    assert stored is not None
    assert [entry.run for entry in stored.runs] == [SECOND_RUN]
    assert lane_record_runs_world.runs_files() == [f"runs/{reclaimed.claim_id}.json"]


def reclaim(
    lane_record_runs_world: World, released: protocol.ActiveClaim, claim_id: str
) -> protocol.ActiveClaim:
    """The claim of the same item taken again under `claim_id`, by the same agent."""
    lane_record_runs_world.commit_state(
        protocol.ClaimIntent(
            identity=released.identity,
            agent=released.agent,
            role=released.role,
            base=released.base,
            branch=released.branch,
            scope=released.scope,
            claim_id=protocol.ClaimId(claim_id),
            operation_id=f"op-{claim_id}",
        )
    )
    return lane_record_runs_world.claim()


def test_json_begin_reports_a_fresh_run_as_begun_and_a_repeat_as_already_begun(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-52, LANREC-53, LANREC-69."""
    fresh = lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world), "--json")
    repeated = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world), "--json"
    )

    assert [json.loads(fresh.stdout)["reason"], json.loads(repeated.stdout)["reason"]] == [
        "begun",
        "already_begun",
    ]
    assert json.loads(fresh.stdout)["ok"] is True
    assert json.loads(fresh.stdout)["run"] == FIRST_RUN


def test_json_add_reports_a_fresh_entry_as_added_and_a_repeat_as_already_added(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-55, LANREC-56, LANREC-69."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))

    fresh = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world), "--json")
    repeated = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world), "--json")

    assert [json.loads(fresh.stdout)["reason"], json.loads(repeated.stdout)["reason"]] == [
        "added",
        "already_added",
    ]
    assert json.loads(fresh.stdout)["stored"] == 1


def test_json_refusals_name_their_reason(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-57, LANREC-63, LANREC-66, LANREC-89."""
    unbegun = lane_record_runs_world.run(capsys, *add_arguments(lane_record_runs_world), "--json")
    refused_file = lane_record_runs_world.record_file(version=2)
    unreadable = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, file=refused_file), "--json"
    )
    become_the_other_agent(monkeypatch)
    stranger = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN, "--json")
    )

    assert_json_refusal_object(unbegun.stderr, unbegun.stdout, reason="precondition_failed")
    assert_json_refusal_object(stranger.stderr, stranger.stdout, reason="precondition_failed")
    assert_json_refusal_object(unreadable.stderr, unreadable.stdout, reason="precondition_failed")


def test_stored_runs_that_changed_since_the_command_read_them_refuse_with_the_runs_changed_reason(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: LANREC-59, LANREC-115."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    competing = lane_runs.RunsFile((lane_runs.RunEntry("run-x", None, True),))
    race_before_the_push(
        monkeypatch,
        lambda: lane_record_runs_world.store_runs_file(lane_runs.serialize_runs(competing)),
    )

    refused = lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--json")
    )

    assert refused.status == 2
    assert_json_refusal_object(refused.stderr, refused.stdout, reason="runs_changed")
    assert refused.stderr == f"ERROR: {stale_runs_sentence(lane_record_runs_world.label)}\n"
    stored = lane_record_runs_world.stored_runs()
    assert stored is not None
    assert [entry.run for entry in stored.runs] == ["run-x"]


@pytest.mark.parametrize("command", ["begin", "add"])
def test_stored_runs_that_are_not_the_stored_shape_refuse_and_write_nothing(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """Spec: LANREC-62."""
    claim = lane_record_runs_world.claim()
    lane_record_runs_world.commit_state(
        protocol.RunsWriteIntent(
            claim_id=claim.claim_id,
            agent="Ada",
            expected=None,
            new_oid=store.hash_blob(lane_record_runs_world.directory, b"not json"),
            operation_id="op-malformed",
            holder_refusal="{}".format,
            stale_refusal="never reached",
        )
    )
    tip = lane_record_runs_world.state_tip()
    arguments = (
        begin_arguments(lane_record_runs_world)
        if command == "begin"
        else add_arguments(lane_record_runs_world)
    )

    refused = lane_record_runs_world.run(capsys, *arguments)

    assert refused.status == 2
    assert refused.stderr == (
        f"ERROR: the stored runs of {lane_record_runs_world.label} cannot be used: not valid JSON\n"
    )
    assert lane_record_runs_world.state_tip() == tip


@pytest.mark.parametrize("command", ["begin", "add"])
def test_a_non_holder_is_refused_as_one_before_the_stored_runs_are_read(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    """Spec: LANREC-63, LANREC-89."""
    lane_record_runs_world.commit_state(
        protocol.RunsWriteIntent(
            claim_id=lane_record_runs_world.claim().claim_id,
            agent="Ada",
            expected=None,
            new_oid=store.hash_blob(lane_record_runs_world.directory, b"not json"),
            operation_id="op-malformed",
            holder_refusal="{}".format,
            stale_refusal="never reached",
        )
    )
    arguments = (
        begin_arguments(lane_record_runs_world, FIRST_RUN, "--json")
        if command == "begin"
        else add_arguments(lane_record_runs_world, flags=("--json",))
    )

    become_the_other_agent(monkeypatch)
    refused = lane_record_runs_world.run(capsys, *arguments)

    assert refused.status == 2
    assert f"holder='Ada', this session='{OTHER_AGENT}'" in refused.stderr
    assert_json_refusal_object(refused.stderr, refused.stdout, reason="precondition_failed")


def stated_counts(blocking_ci: int, misses_ci: int) -> dict[str, object]:
    """The file changes of a record stating `blocking_ci` and `misses_ci` for the ci stage only."""
    return {
        "blocking": {"review": 0, "gate": 0, "ci": blocking_ci, "test": 0},
        "misses": {"review": 0, "gate": 0, "ci": misses_ci, "test": 0},
    }


@pytest.mark.parametrize(
    ("first", "second", "second_ran", "refused"),
    [
        pytest.param(
            stated_counts(1, 0),
            stated_counts(0, 2),
            STAGES_RAN,
            True,
            id="the-sum-of-misses-exceeds-blocking",
        ),
        pytest.param(
            stated_counts(1, 0),
            stated_counts(0, 1),
            STAGES_RAN,
            False,
            id="a-miss-whose-blocking-an-earlier-run-stored",
        ),
        pytest.param(
            {"blocking": four(1, 0, 0, 0), "misses": four(0, 0, 0, 0)},
            {"blocking": four(0, 0, 0, 0), "misses": four(1, 0, 0, 0), "verdicts": []},
            (RoutingStage.BUILD,),
            False,
            id="a-miss-of-a-stage-this-run-did-not-run",
        ),
    ],
)
def test_an_add_judges_misses_against_blocking_over_the_stored_runs_and_the_new_record(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    first: dict[str, object],
    second: dict[str, object],
    second_ran: tuple[RoutingStage, ...],
    refused: bool,
) -> None:
    """Spec: LANREC-49, LANREC-81. Example: E-LANREC-11."""
    first_end = commit_on(lane_record_runs_world.directory, "lane.txt")
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    first_added = add_arguments(
        lane_record_runs_world,
        FIRST_RUN,
        file=lane_record_runs_world.record_file(**first),
        end_tip=first_end,
    )
    lane_record_runs_world.run(capsys, *first_added)
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", first_end)
    )
    tip = lane_record_runs_world.state_tip()
    arguments = add_arguments(
        lane_record_runs_world,
        SECOND_RUN,
        file=lane_record_runs_world.record_file(**second),
        end_tip=OTHER_TIP,
        stages=second_ran,
    )

    result = lane_record_runs_world.run(capsys, *arguments)

    if refused:
        assert (result.status, result.stderr) == (2, "ERROR: misses.ci exceeds blocking.ci\n")
        assert lane_record_runs_world.state_tip() == tip
    else:
        assert (result.status, result.stderr) == (0, "")
        assert lane_record_runs_world.state_tip() != tip


def test_an_add_judges_no_misses_once_a_run_is_lost(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANREC-49, LANREC-82."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world, FIRST_RUN))
    lane_record_runs_world.run(
        capsys, *begin_arguments(lane_record_runs_world, SECOND_RUN, "--start-tip", END_TIP)
    )
    arguments = add_arguments(
        lane_record_runs_world,
        SECOND_RUN,
        file=lane_record_runs_world.record_file(**stated_counts(0, 2)),
        end_tip=OTHER_TIP,
    )

    result = lane_record_runs_world.run(capsys, *arguments)

    assert (result.status, result.stderr) == (0, "")


@pytest.mark.parametrize(
    ("judged", "changes", "flags"),
    [
        pytest.param(VerdictStage.REVIEW, {}, (), id="a-review-verdict"),
        pytest.param(VerdictStage.GATE, {}, ("--json",), id="a-gate-verdict"),
        pytest.param(VerdictStage.TEST, {}, (), id="a-test-verdict"),
        pytest.param(
            VerdictStage.REVIEW,
            stated_counts(0, 2),
            (),
            id="a-review-verdict-beside-misses-above-blocking",
        ),
    ],
)
def test_an_add_whose_file_judges_a_stage_ran_leaves_out_refuses_and_stores_nothing(
    lane_record_runs_world: World,
    capsys: pytest.CaptureFixture[str],
    judged: VerdictStage,
    changes: dict[str, object],
    flags: tuple[str, ...],
) -> None:
    """Spec: LANREC-89, LANREC-121."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    verdict = {"stage": judged, "verdict": "approve", "sha": "1" * 40}
    file = lane_record_runs_world.record_file(verdicts=[verdict], **changes)
    tip = lane_record_runs_world.state_tip()

    refused = lane_record_runs_world.run(
        capsys,
        *add_arguments(
            lane_record_runs_world, file=file, stages=(RoutingStage.BUILD,), flags=flags
        ),
    )

    assert refused.status == 2
    assert refused.stderr.splitlines()[0] == (
        f"ERROR: the record holds a {judged} verdict, but --ran leaves {judged} out"
    )
    assert lane_record_runs_world.state_tip() == tip
    if flags:
        assert_json_refusal_object(refused.stderr, refused.stdout, reason="precondition_failed")


@pytest.mark.parametrize("outcome", ["approve", "revise"])
def test_a_test_verdict_of_a_run_that_ran_test_is_stored_and_shown(
    lane_record_runs_world: World, capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    """Spec: LANREC-36, LANREC-83."""
    lane_record_runs_world.run(capsys, *begin_arguments(lane_record_runs_world))
    judged = stated_verdict(outcome, "1" * 40, stage="test")
    file = lane_record_runs_world.record_file(verdicts=[judged])
    stages = (RoutingStage.BUILD, RoutingStage.TEST)

    added = lane_record_runs_world.run(
        capsys, *add_arguments(lane_record_runs_world, file=file, stages=stages)
    )
    shown = lane_record_runs_world.run(
        capsys, "lane-record", "show", *lane_record_runs_world.claim_target, "--json"
    )

    assert (added.status, added.stderr, shown.status) == (0, "", 0)
    assert json.loads(shown.stdout)["lane"]["verdicts"] == [judged]
