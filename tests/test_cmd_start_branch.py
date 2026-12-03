"""`aco start --branch` through the real CLI (`docs/specs/start.spec.md`, START-33..37): an
issue-less lane's worktree, branch and claim in one command, on real git over a bare remote."""

import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import board_issue, complete_contract
from cli_fixtures import (
    CliRun,
    fresh_observation,
    push_repository_trunk,
    real_git,
    run_cli,
    set_agent_identity_env,
    worktrees_and_branches,
)
from github_fixtures import FakeForge, serve_forge
from store_fixtures import claim_intent

from aco import checkout, protocol, store

LANE = "fix/tidy-readme"
LANE_DIRECTORY = "fix-tidy-readme"
CLAIMED_LINE = re.compile(rf"CLAIMED lane {LANE}: [0-9a-f]{{32}}")


@dataclass(frozen=True)
class LaneWorld:
    clone: Path
    remote: Path

    def worktree(self, name: str = LANE_DIRECTORY) -> Path:
        return self.clone.parent / f"{self.clone.name}-worktrees" / name

    def effects(self, capsys: pytest.CaptureFixture[str]) -> tuple[str, str, str]:
        """What `git worktree list`, `git branch --list` and `aco status` show."""
        listed, branches = worktrees_and_branches(self.clone)
        return listed, branches, run_cli(["status"], capsys).expect_success()


@pytest.fixture
def lane_world(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> LaneWorld:
    """A bootstrapped GitHub-form repository whose forge holds one free, complete item."""
    (github_clone / "README.md").write_text("readme\n")
    real_git(github_clone, "add", "README.md")
    real_git(github_clone, "commit", "-q", "-m", "add the readme")
    push_repository_trunk(github_clone, "origin")
    run_cli(["bootstrap"], capsys).expect_success()
    free_item = board_issue(7, "Free work", complete_contract("Build it.", scope=["src/x.py"]))
    serve_forge(monkeypatch, FakeForge(board_issues=(free_item,)))
    return LaneWorld(github_clone, bare_remote)


def start_lane(
    capsys: pytest.CaptureFixture[str],
    *arguments: str,
    branch: str = LANE,
    scope: str = "README.md",
) -> CliRun:
    return run_cli(["start", "--branch", branch, "--scope", scope, *arguments], capsys)


@pytest.mark.parametrize(
    ("branch", "directory"),
    [
        pytest.param("fix/tidy-readme", "fix-tidy-readme", id="fix-lane"),
        pytest.param("docs/notes", "docs-notes", id="docs-lane"),
    ],
)
def test_start_branch_builds_the_worktree_and_branch_and_claims_the_lane(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], branch: str, directory: str
) -> None:
    """Spec: START-33."""
    result = start_lane(capsys, branch=branch)

    worktree = lane_world.worktree(directory)
    lines = result.stdout.splitlines()
    assert (result.status, result.stderr) == (0, "")
    assert lines[:2] == [f"worktree: {worktree}", f"branch: {branch}"]
    assert re.fullmatch(rf"CLAIMED lane {branch}: [0-9a-f]{{32}}", lines[2])
    assert lines[3].startswith("1 of ")
    listed, branches, status = lane_world.effects(capsys)
    assert f"worktree {worktree}\n" in listed
    assert f"branch refs/heads/{branch}\n" in listed
    assert f"+ {branch}\n" in branches
    assert f"lane {branch}" in status
    assert (
        real_git(worktree, "rev-parse", "HEAD").stdout
        == real_git(lane_world.clone, "rev-parse", "origin/main").stdout
    )


def test_start_branch_run_again_reprints_the_live_claim_and_builds_nothing(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-36 (START-06)."""
    first = start_lane(capsys)
    after_first = lane_world.effects(capsys)

    again = start_lane(capsys)

    assert (first.status, again.status) == (0, 0)
    assert again.stdout == first.stdout
    assert lane_world.effects(capsys) == after_first


def test_start_branch_run_inside_the_lane_reprints_the_live_claim(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-36 (START-20)."""
    first = start_lane(capsys)
    after_first = lane_world.effects(capsys)
    monkeypatch.chdir(lane_world.worktree())

    inside = start_lane(capsys)

    assert (first.status, inside.status) == (0, 0)
    assert inside.stdout == first.stdout
    assert lane_world.effects(capsys) == after_first


def test_start_branch_claims_a_worktree_that_stands_without_a_claim(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-36 (START-11)."""
    first = start_lane(capsys)
    claim_id = CLAIMED_LINE.search(first.stdout)
    assert claim_id is not None
    run_cli(["release", "--branch", LANE, "--abandoned", "probe"], capsys).expect_success()

    again = start_lane(capsys)

    assert again.status == 0
    reclaimed = CLAIMED_LINE.search(again.stdout)
    assert reclaimed is not None
    assert reclaimed.group() != claim_id.group()
    assert f"lane {LANE}" in run_cli(["status"], capsys).expect_success()


@pytest.mark.parametrize(
    ("branch", "scope", "refusal"),
    [
        pytest.param(
            "feature/tidy",
            "README.md",
            "--branch must be fix/<slug> or docs/<slug>",
            id="a-branch-outside-fix-and-docs",
        ),
        pytest.param(
            "fix",
            "README.md",
            "--branch must be fix/<slug> or docs/<slug>",
            id="a-bare-prefix",
        ),
        pytest.param(
            "fix/Bad_Slug",
            "README.md",
            f"--branch slug must be {checkout.SLUG_SHAPE_RULE}",
            id="a-slug-off-the-slug-shape",
        ),
        pytest.param(
            "fix/a/b",
            "README.md",
            f"--branch slug must be {checkout.SLUG_SHAPE_RULE}",
            id="a-nested-slug",
        ),
    ],
)
def test_start_branch_refuses_a_branch_that_is_no_fix_or_docs_lane_before_any_git_write(
    lane_world: LaneWorld,
    capsys: pytest.CaptureFixture[str],
    branch: str,
    scope: str,
    refusal: str,
) -> None:
    """Spec: START-34."""
    before = lane_world.effects(capsys)

    result = start_lane(capsys, branch=branch, scope=scope)

    assert (result.status, result.stdout, result.stderr) == (2, "", f"ERROR: {refusal}\n")
    assert lane_world.effects(capsys) == before


def test_start_branch_refuses_a_missing_scope(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-35."""
    before = lane_world.effects(capsys)

    result = run_cli(["start", "--branch", LANE], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        "ERROR: lane claim requires --scope; a lane names no item to derive it from\n",
    )
    assert lane_world.effects(capsys) == before


def test_start_branch_refuses_a_missing_identity_with_the_branch_prefix_sentence(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-03 (every form)."""
    before = lane_world.effects(capsys)
    monkeypatch.delenv(checkout.ACO_AGENT_ENV)

    result = start_lane(capsys)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == (
        f"ERROR: branch prefix is required: set {checkout.IDENTITY_ENVIRONMENT_ORDER}\n"
    )
    assert lane_world.effects(capsys) == before


def test_start_branch_checks_no_slice_rule_so_a_free_item_never_blocks_a_lane(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-37 -- item #7 is free and higher ranked than any lane."""
    result = start_lane(capsys)

    assert (result.status, result.stderr) == (0, "")
    assert "WARNING" not in result.stdout


@pytest.mark.parametrize(
    ("arguments", "succeeds"),
    [
        pytest.param((), False, id="without-a-reason"),
        pytest.param(("--whole", "One sweep over four files."), True, id="with-a-reason"),
    ],
)
def test_start_branch_holds_a_wide_scope_to_the_width_gate_with_the_claims_wording(
    lane_world: LaneWorld,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    succeeds: bool,
) -> None:
    """Spec: START-37 -- `--whole` keeps CLM-18's wording, never CLM-22's."""
    before = lane_world.effects(capsys)
    wide = ("--scope", "a.md", "--scope", "b.md", "--scope", "c.md")

    result = start_lane(capsys, *wide, *arguments)

    assert (result.status == 0) is succeeds
    assert "pass --whole REASON or set whole in the body" not in result.stderr
    if succeeds:
        assert lane_world.effects(capsys) != before
        return
    assert "--whole" in result.stderr
    assert result.stdout == ""
    assert lane_world.effects(capsys) == before


def test_start_branch_refuses_a_lane_another_agent_holds_and_builds_nothing(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-36 (START-16)."""
    identity = protocol.LaneIdentity()
    store.commit_transition(
        observed=fresh_observation(lane_world.clone, lane_world.remote),
        subject=store.transition_subject("claim", identity, LANE),
        intent=claim_intent(
            identity=identity,
            agent="Bob",
            branch=LANE,
            base=protocol.ObjectId(
                real_git(lane_world.clone, "rev-parse", "origin/main").stdout.strip()
            ),
            scope=("README.md",),
            claim_id="b1",
            operation_id="op-b1",
        ),
    )
    before = lane_world.effects(capsys)

    result = start_lane(capsys)

    assert (result.status, result.stdout) == (2, "")
    assert f"lane '{LANE}' is claimed by Bob (builder)" in result.stderr
    assert lane_world.effects(capsys) == before
    assert not lane_world.worktree().exists()


def test_start_branch_removes_the_lane_it_built_when_the_claim_is_refused(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-36 (START-18)."""
    before = lane_world.effects(capsys)

    def refuse_the_write(**_arguments: object) -> protocol.ClaimState:
        raise protocol.ClaimUnavailableError("the store refuses")

    monkeypatch.setattr(store, "commit_transition", refuse_the_write)

    result = start_lane(capsys)

    assert result.status == 2
    assert result.stderr.rstrip().endswith(
        f"removed worktree {lane_world.worktree()} and branch '{LANE}' this start created"
    )
    assert not lane_world.worktree().exists()
    assert lane_world.effects(capsys) == before


def test_start_branch_refuses_a_branch_that_already_exists_elsewhere(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-36 (START-08)."""
    real_git(lane_world.clone, "branch", LANE)
    before = lane_world.effects(capsys)

    result = start_lane(capsys)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr.startswith(f"ERROR: branch '{LANE}' already exists")
    assert lane_world.effects(capsys) == before


def test_start_branch_resumes_with_a_scope_that_matches_the_live_claim_only(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-36 (START-17)."""
    start_lane(capsys).expect_success()
    after_first = lane_world.effects(capsys)

    result = start_lane(capsys, scope="docs/other.md")

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == "ERROR: live claim scope differs; release it first\n"
    assert lane_world.effects(capsys) == after_first


def test_start_branch_from_a_linked_worktree_builds_beside_the_main_checkout(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-36 (START-19)."""
    other = lane_world.worktree("fix-other")
    real_git(lane_world.clone, "worktree", "add", "-q", "-b", "scratch", str(other))
    monkeypatch.chdir(other)

    result = start_lane(capsys)

    assert (result.status, result.stderr) == (0, "")
    assert result.stdout.startswith(f"worktree: {lane_world.worktree()}\n")


def test_start_branch_claims_for_the_acting_agent(
    lane_world: LaneWorld, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: START-33 -- the claim names this session's agent as builder."""
    set_agent_identity_env(monkeypatch, {checkout.ACO_AGENT_ENV: "Codex Sol"})
    start_lane(capsys).expect_success()

    state = store.fetch_state(worktree=lane_world.clone, remote=str(lane_world.remote))

    [claim] = protocol.claims_on_branch(state.claims, LANE)
    assert (claim.agent, claim.role, claim.branch) == ("Codex Sol", "builder", LANE)
