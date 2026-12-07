"""`aco next --digest` through the CLI on real git under `storage = "state-ref"`: no pull request
line and no trunk line, an item named by its id, a lane claim without worktree or runs
(`docs/specs/next.spec.md`, NEXT-89..NEXT-106, E-NEXT-30)."""

import json
from pathlib import Path

import pytest
from claim_worktrees import Standing, make_stand_in
from cli_fixtures import real_git, set_agent_identity_env
from lane_record_fixtures import lane_record_object, write_lane_record_file
from lane_record_runs_world import (
    FIRST_RUN,
    TRUNK_FILES,
    World,
    add_arguments,
    begin_arguments,
    standing_claims_of,
    state_ref_runs_world,
)

from aco import agent_identity

pytestmark = pytest.mark.integration


LANE_ONLY_BRANCH = "hotfix/x"


@pytest.fixture
def world(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> World:
    """Item claimed by Ada from the linked worktree, with a lane claim Bob holds on a branch no
    worktree has checked out."""
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Ada"})
    stand_in = make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return state_ref_runs_world(
        monkeypatch,
        stand_in,
        bare_remote,
        scratch,
        capsys,
        standing=(Standing(("src/hotfix.py",), branch=LANE_ONLY_BRANCH, agent="Bob"),),
    )


def store_a_run(world: World, capsys: pytest.CaptureFixture[str], head: str) -> None:
    began = world.run(capsys, *begin_arguments(world, FIRST_RUN))
    assert began.status == 0, began.stderr
    file = write_lane_record_file(
        world.scratch,
        lane_record_object(verdicts=[{"stage": "review", "verdict": "approve", "sha": head}]),
    )
    added = world.run(capsys, *add_arguments(world, FIRST_RUN, file=file, end_tip=head))
    assert added.status == 0, added.stderr


def test_item_and_lane_claims_print_without_a_pull_request_line_or_a_trunk_line(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-89, NEXT-90, NEXT-92, NEXT-93, NEXT-94, NEXT-95, NEXT-98, NEXT-108 --
    E-NEXT-30."""
    head = real_git(world.directory, "rev-parse", "HEAD").stdout.strip()
    lane_branch = real_git(world.directory, "branch", "--show-current").stdout.strip()
    store_a_run(world, capsys, head)
    tip = world.state_tip()
    plain = world.run(capsys, "next")
    by_id = {claim.branch: claim.claim_id for claim in standing_claims_of(world)}
    blocks = {
        LANE_ONLY_BRANCH: (
            "claim lane hotfix/x: Bob (builder)\n  worktree: none\n  runs: none stored\n"
        ),
        lane_branch: (
            f"claim issue {world.item}: Ada (builder), this session, branch {lane_branch}\n"
            f"  worktree {world.directory} at {head[:7]}\n"
            f"  runs: 1 stored, complete, newest ended at {head[:7]} after build review, "
            f"risk normal\n"
            f"  verdicts: review approve at {head[:7]}\n"
        ),
    }
    in_claim_id_order = "".join(blocks[branch] for branch in sorted(by_id, key=by_id.__getitem__))

    printed = world.run(capsys, "next", "--digest")

    assert printed.status == plain.status
    untyped = f"untyped: 1 open work item(s) name no caller kind: {world.item}\n"
    assert printed.stdout == f"{in_claim_id_order}{untyped}\n{plain.stdout}"
    assert world.state_tip() == tip


def test_json_has_null_pull_requests_and_a_null_trunk(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-103, NEXT-104, NEXT-106."""
    printed = json.loads(world.run(capsys, "next", "--digest", "--json").stdout)

    assert printed["trunk"] is None
    assert [claim["pull_request"] for claim in printed["claims"]] == [None, None]
    lane_branch = real_git(world.directory, "branch", "--show-current").stdout.strip()
    assert {claim["branch"]: claim["worktree"] for claim in printed["claims"]} == {
        LANE_ONLY_BRANCH: None,
        lane_branch: str(world.directory),
    }
