"""`aco start` refusals through the real CLI (`docs/specs/start.spec.md`, `claim.spec.md`): on an
item or lane another session holds, the holder's sentence comes before the worktree is judged and
before a scope is derived; a lane that changes while `start` checks or builds is refused unclaimed.
Real git over a bare remote; the forge is the only fake."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from adoption_world import AdoptionWorld, claim_the_branch_as, serve_work_item, start_work_item
from board_fixtures import board_issue, complete_contract
from cli_fixtures import (
    fresh_observation,
    push_repository_trunk,
    real_git,
    run_cli,
    set_agent_identity_env,
    worktrees_and_branches,
)
from github_fixtures import FakeForge, serve_forge
from store_fixtures import claim_intent, state_ref_tip

from aco import agent_identity, checkout, forge, forge_records, protocol, store

pytestmark = pytest.mark.integration


ITEM = 7
HOLDER = "Claude Ada"
OTHER = "Claude Bob"
LANE = "fix/tidy-readme"
ITEM_DIRECTORY = "issue-7-free-work"
LANE_DIRECTORY = "fix-tidy-readme"
ITEM_BRANCH = f"claude/{ITEM_DIRECTORY}"
START_ITEM = ("start", str(ITEM))
START_LANE = ("start", "--branch", LANE, "--scope", "README.md")
ITEM_HELD = (
    f"ERROR: issue #{ITEM} is claimed by {HOLDER} (builder) on issue #{ITEM} branch {ITEM_BRANCH}\n"
)
LANE_HELD = (
    f"ERROR: lane '{LANE}' is claimed by {HOLDER} (builder) on lane '{LANE}' branch {LANE}\n"
)


@dataclass(frozen=True)
class HeldWorld:
    clone: Path
    remote: Path
    forge: FakeForge

    def worktree(self, name: str) -> Path:
        return self.clone.parent / f"{self.clone.name}-worktrees" / name

    def serve_item(self, body: str) -> None:
        self.forge.board_issues = (board_issue(ITEM, "Free work", body),)
        self.forge.issue_references[ITEM] = forge.ItemReference(
            forge.ItemState.OPEN, "Free work", body
        )

    def effects(self) -> tuple[str | None, tuple[str, str]]:
        return state_ref_tip(self.remote), worktrees_and_branches(self.clone)

    def hold(self, identity: protocol.ClaimIdentity, branch: str) -> None:
        store.commit_transition(
            observed=fresh_observation(self.clone, self.remote),
            subject=store.transition_subject("claim", identity, branch),
            intent=claim_intent(
                identity=identity,
                agent=HOLDER,
                branch=branch,
                base=protocol.ObjectId(real_git(self.clone, "rev-parse", "HEAD").stdout.strip()),
                scope=("README.md",),
                claim_id="held-1",
                operation_id="op-held-1",
            ),
        )


def _as(monkeypatch: pytest.MonkeyPatch, agent: str) -> None:
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: agent})


@pytest.fixture
def held_world(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> HeldWorld:
    """A bootstrapped repository whose forge holds one complete item over `README.md`."""
    (github_clone / "README.md").write_text("readme\n")
    real_git(github_clone, "add", "README.md")
    real_git(github_clone, "commit", "-q", "-m", "add the readme")
    push_repository_trunk(github_clone, "origin")
    run_cli(["bootstrap"], capsys).expect_success()
    world = HeldWorld(github_clone, bare_remote, serve_forge(monkeypatch, FakeForge()))
    world.serve_item(complete_contract("Build it.", scope=["README.md"]))
    _as(monkeypatch, HOLDER)
    return world


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(("claim", "7"), id="claim"),
        pytest.param(("claim", "7", "--json"), id="claim-json"),
        pytest.param(("adopt", "7", "--no-item", "fix"), id="adopt"),
    ],
)
def test_claim_and_adopt_are_unknown_commands_and_write_nothing(
    held_world: HeldWorld, capsys: pytest.CaptureFixture[str], arguments: tuple[str, ...]
) -> None:
    """The parser refuses a command it does not have, before anything is read or written."""
    before = held_world.effects()

    result = run_cli(list(arguments), capsys)

    assert result.status == 2
    assert f"invalid choice: '{arguments[0]}'" in result.stderr
    assert held_world.effects() == before


def test_help_lists_neither_claim_nor_adopt(capsys: pytest.CaptureFixture[str]) -> None:
    """`aco --help` names the commands there are."""
    result = run_cli(["--help"], capsys)

    listed = {
        line.split()[0]
        for line in result.stdout.splitlines()
        if line.startswith("    ") and not line.startswith("     ")
    }
    assert result.status == 0
    assert "start" in listed
    assert not listed & {"claim", "adopt"}


def _dirty(world: HeldWorld, directory: str) -> None:
    (world.worktree(directory) / "unsaved.txt").write_text("mid-edit\n")


def _dirty_the_lane(world: HeldWorld, _monkeypatch: pytest.MonkeyPatch, directory: str) -> None:
    _dirty(world, directory)


def _stand_in_the_holders_dirty_lane(
    world: HeldWorld, monkeypatch: pytest.MonkeyPatch, directory: str
) -> None:
    _dirty(world, directory)
    monkeypatch.chdir(world.worktree(directory))


def _remove_the_holders_worktree(
    world: HeldWorld, _monkeypatch: pytest.MonkeyPatch, directory: str
) -> None:
    real_git(world.clone, "worktree", "remove", str(world.worktree(directory)))


@pytest.mark.parametrize(
    ("arguments", "directory", "refusal"),
    [
        pytest.param(START_ITEM, ITEM_DIRECTORY, ITEM_HELD, id="item"),
        pytest.param(START_LANE, LANE_DIRECTORY, LANE_HELD, id="branch"),
    ],
)
@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(
            _dirty_the_lane,
            id="from-the-main-checkout-beside-a-dirty-lane",
        ),
        pytest.param(_stand_in_the_holders_dirty_lane, id="from-inside-the-dirty-lane"),
        pytest.param(_remove_the_holders_worktree, id="with-only-the-branch-standing"),
    ],
)
def test_a_session_starting_what_another_holds_reads_the_holder_before_the_worktree_is_judged(
    held_world: HeldWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    arguments: tuple[str, ...],
    directory: str,
    refusal: str,
    arrange: Callable[[HeldWorld, pytest.MonkeyPatch, str], object],
) -> None:
    """Spec: START-16, CLAIM-11, CLAIM-12"""
    run_cli(list(arguments), capsys).expect_success()
    arrange(held_world, monkeypatch, directory)
    _as(monkeypatch, OTHER)
    before = held_world.effects()

    result = run_cli(list(arguments), capsys)

    assert (result.status, result.stdout, result.stderr) == (2, "", refusal)
    assert held_world.effects() == before


SCOPELESS = complete_contract("Build it.")
CHANGED_SCOPE = complete_contract("Build it.", scope=["src/x.py"])


def _hold_before_start(world: HeldWorld, _monkeypatch: pytest.MonkeyPatch) -> None:
    world.hold(protocol.IssueIdentity(ITEM), ITEM_BRANCH)


def _hold_while_start_fetches(world: HeldWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    real_fetch = checkout.fetch_remote

    def fetch_then_hold(remote: str, *, directory: Path) -> None:
        real_fetch(remote, directory=directory)
        world.hold(protocol.IssueIdentity(ITEM), ITEM_BRANCH)

    monkeypatch.setattr(checkout, "fetch_remote", fetch_then_hold)


@pytest.mark.parametrize(
    ("body", "arrange"),
    [
        pytest.param(SCOPELESS, _hold_before_start, id="body-names-no-scope"),
        pytest.param(CHANGED_SCOPE, _hold_before_start, id="body-scope-changed"),
        pytest.param(SCOPELESS, _hold_while_start_fetches, id="claimed-while-the-trunk-is-fetched"),
    ],
)
def test_a_held_item_names_its_holder_before_a_scope_is_derived(
    held_world: HeldWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    body: str,
    arrange: Callable[[HeldWorld, pytest.MonkeyPatch], object],
) -> None:
    """Spec: START-16, CLAIM-11"""
    held_world.serve_item(body)
    arrange(held_world, monkeypatch)
    _as(monkeypatch, OTHER)

    result = run_cli(list(START_ITEM), capsys)

    assert (result.status, result.stdout, result.stderr) == (2, "", ITEM_HELD)
    assert not held_world.worktree(ITEM_DIRECTORY).exists()


@pytest.mark.parametrize(
    ("arguments", "body"),
    [
        pytest.param((), complete_contract("Release x."), id="body-names-no-scope"),
        pytest.param(
            (), complete_contract("Release x.", scope=["uv.lock"]), id="body-scope-differs"
        ),
        pytest.param(
            ("--scope", "pyproject.toml"),
            complete_contract("Release x.", scope=["uv.lock"]),
            id="explicit-scope-differs",
        ),
    ],
)
def test_start_item_on_a_pull_request_names_the_holder_of_the_item_on_another_branch(
    world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    body: str,
) -> None:
    """Spec: START-40, CLAIM-11"""
    serve_work_item(world)
    world.forge.board_issues = (board_issue(5, "Release x", body),)
    claim_the_branch_as(
        "Bob", protocol.IssueIdentity(5), branch="bob/issue-5-held", scope=("README.md",)
    )(world)
    before = world.effects()

    result = start_work_item(capsys, *arguments)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == (
        "ERROR: issue #5 is claimed by Bob (builder) on issue #5 branch bob/issue-5-held\n"
    )
    assert world.effects() == before


def test_a_session_inside_its_own_lane_under_another_branch_name_still_resumes(
    held_world: HeldWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-20 -- the lane's slug differs from the one the item's title computes."""
    first = run_cli([*START_ITEM, "--slug", "named-by-hand"], capsys)
    first.expect_success()
    monkeypatch.chdir(held_world.worktree("issue-7-named-by-hand"))
    _dirty(held_world, "issue-7-named-by-hand")
    before = held_world.effects()

    inside = run_cli(list(START_ITEM), capsys)

    assert (inside.status, inside.stderr) == (0, "")
    assert inside.stdout == first.stdout
    assert held_world.effects() == before


def _head(lane: Path) -> str:
    return real_git(lane, "rev-parse", "HEAD").stdout.strip()


def _released_lane(world: HeldWorld, capsys: pytest.CaptureFixture[str]) -> Path:
    run_cli(list(START_ITEM), capsys).expect_success()
    run_cli(["release", str(ITEM), "--abandoned", "paused"], capsys).expect_success()
    return world.worktree(ITEM_DIRECTORY)


def _during_the_board_read(
    world: HeldWorld, monkeypatch: pytest.MonkeyPatch, change: Callable[[], object]
) -> None:
    """`change` happens while `start` checks the claim, as the forge answers its board read."""
    real_read = world.forge.list_open_board_issues

    def read_then_change() -> tuple[forge_records.Issue, ...]:
        issues = real_read()
        change()
        return issues

    monkeypatch.setattr(world.forge, "list_open_board_issues", read_then_change)


DIRTY_REFUSAL = "ERROR: claim must be acquired before the first worktree edit: unsaved.txt\n"


def _the_standing_lanes_head_moves(
    world: HeldWorld, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Callable[[], str]:
    lane = _released_lane(world, capsys)
    base = _head(lane)
    _during_the_board_read(
        world,
        monkeypatch,
        lambda: real_git(lane, "commit", "-q", "--allow-empty", "-m", "moved"),
    )
    return lambda: (
        f"ERROR: claim base {base} does not match checkout HEAD {_head(lane)}; run start again\n"
    )


def _the_standing_lane_turns_dirty(
    world: HeldWorld, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Callable[[], str]:
    _released_lane(world, capsys)
    _during_the_board_read(world, monkeypatch, lambda: _dirty(world, ITEM_DIRECTORY))
    return lambda: DIRTY_REFUSAL


def _a_checkout_hook_dirties_the_build(
    world: HeldWorld, _monkeypatch: pytest.MonkeyPatch, _capsys: pytest.CaptureFixture[str]
) -> Callable[[], str]:
    """Git will not remove a dirty worktree, so what the hook wrote stays and is named."""
    hook = world.clone / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho mid-edit > unsaved.txt\n")
    hook.chmod(0o755)
    kept = (
        f"worktree {world.worktree(ITEM_DIRECTORY)} and branch '{ITEM_BRANCH}' "
        "this start created kept: git failure: "
    )
    return lambda: DIRTY_REFUSAL + kept


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(_the_standing_lanes_head_moves, id="standing-lane-head-moves"),
        pytest.param(_the_standing_lane_turns_dirty, id="standing-lane-turns-dirty"),
        pytest.param(_a_checkout_hook_dirties_the_build, id="hook-dirties-the-build"),
    ],
)
def test_a_lane_that_changes_under_start_is_refused_unclaimed_and_stays(
    held_world: HeldWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    arrange: Callable[
        [HeldWorld, pytest.MonkeyPatch, pytest.CaptureFixture[str]], Callable[[], str]
    ],
) -> None:
    """Spec: CLM-04, CLM-05, START-23"""
    refusal = arrange(held_world, monkeypatch, capsys)
    state_before = state_ref_tip(held_world.remote)

    result = run_cli(list(START_ITEM), capsys)

    assert result.status == 2
    assert result.stderr.startswith(refusal())
    assert state_ref_tip(held_world.remote) == state_before
    assert held_world.worktree(ITEM_DIRECTORY).exists()
