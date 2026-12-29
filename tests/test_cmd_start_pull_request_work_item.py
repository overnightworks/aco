"""`aco start <item> --pr` through the real CLI (`docs/specs/start.spec.md`, START-39..44): an
item's lane on an open pull request's own head branch, claimed with the item's checks and no body
written."""

from collections.abc import Callable
from dataclasses import replace

import pytest
from adoption_world import (
    WORK_ITEM,
    AdoptionWorld,
    adopted_claim,
    build_lines,
    claim_the_branch_as,
    claims_on_the_branch,
    removed_pair,
    serve_work_item,
    start_work_item,
    the_forge_reads_the_branch_ready,
)
from board_fixtures import REPOSITORY, board_issue, complete_contract
from cli_fixtures import ADOPTED_BRANCH, ADOPTED_PULL_REQUEST, real_git, run_cli, track_board_config
from lane_run_entries import seed_approving_runs
from store_fixtures import fail_every_state_ref_push

from aco import cmd_start_claim, forge, github, protocol

pytestmark = pytest.mark.integration

OUT_OF_ORDER_REASON = "The release waits for it."


def _claimed_line(claim: protocol.ActiveClaim) -> str:
    return f"CLAIMED issue #{WORK_ITEM}: {claim.claim_id}\n"


def _a_higher_ranked_item_is_free(world: AdoptionWorld) -> None:
    top = board_issue(
        3, "Top work", complete_contract("Claim #3.", scope=["pyproject.toml"]), open_dependents=1
    )
    world.forge.board_issues = (*world.forge.board_issues, top)


@pytest.fixture
def work_item_world(world: AdoptionWorld) -> AdoptionWorld:
    serve_work_item(world)
    return world


def test_start_claims_the_item_on_the_pull_requests_head_branch_and_writes_no_body(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-39, START-44 -- the worktree on the head branch at the fetched head, one
    issue claim whose base is that head, and the pull request body untouched."""
    world = work_item_world

    result = start_work_item(capsys)

    claim = adopted_claim(world)
    assert (result.status, result.stderr) == (0, "")
    assert result.stdout.startswith(build_lines(world) + _claimed_line(claim))
    assert (claim.identity, claim.base) == (protocol.IssueIdentity(WORK_ITEM), world.head)
    assert real_git(world.pull_request_directory, "rev-parse", "HEAD").stdout.strip() == world.head
    assert world.forge.body_writes == []


@pytest.mark.parametrize(
    ("body", "refusal"),
    [
        pytest.param(
            "Release x\n\nWork-Item: #6\nCloses #6",
            f"pull request #{ADOPTED_PULL_REQUEST} declares Work-Item: {REPOSITORY}#6, "
            f"not Work-Item: #{WORK_ITEM}\n",
            id="another-item",
        ),
        pytest.param(
            "Release x\n\nNo-Item: deps",
            f"pull request #{ADOPTED_PULL_REQUEST} declares No-Item: deps, "
            f"not Work-Item: #{WORK_ITEM}\n",
            id="no-item-line",
        ),
        pytest.param(
            "Release x",
            f"pull request #{ADOPTED_PULL_REQUEST} declares No-Item: deps, "
            f"not Work-Item: #{WORK_ITEM}\n",
            id="dependency-bot-without-a-line",
        ),
    ],
)
def test_start_refuses_a_pull_request_that_does_not_declare_the_item_and_builds_nothing(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str], body: str, refusal: str
) -> None:
    """Spec: START-41 -- a body whose classification is not `Work-Item:` for the item refuses
    before the build, exit 2."""
    world = work_item_world
    world.serve(lambda landing: replace(landing, body=body))
    before = world.effects()

    result = start_work_item(capsys)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == f"ERROR: {refusal}"
    assert world.effects() == before


def test_start_refuses_a_pull_request_of_a_person_whose_body_declares_no_line(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-41 -- a body without a classification line refuses with the parser's own
    defect before the build, exit 2."""
    world = work_item_world
    world.serve(
        lambda landing: replace(
            landing, body="Release x", author="ada", author_is_dependency_bot=False
        )
    )
    before = world.effects()

    result = start_work_item(capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ERROR: pull request #{ADOPTED_PULL_REQUEST} carries no `Work-Item:` or `No-Item:` line\n",
    )
    assert world.effects() == before


def _the_pull_request_is_closed(world: AdoptionWorld) -> None:
    world.forge.closed_issues.add(ADOPTED_PULL_REQUEST)


def _the_pull_request_is_merged(world: AdoptionWorld) -> None:
    world.serve(lambda landing: replace(landing, merge_commit=world.head))
    _the_pull_request_is_closed(world)


def _the_head_branch_is_of_another_repository(world: AdoptionWorld) -> None:
    world.serve(
        lambda landing: replace(landing, source_repository=github.repository_id("fork/other"))
    )


def _the_storage_is_the_state_ref(world: AdoptionWorld) -> None:
    track_board_config(world.clone, 'storage = "state-ref"\n')


def _bob_holds_the_branch(world: AdoptionWorld) -> None:
    claim_the_branch_as("Bob", protocol.IssueIdentity(9))(world)


def _a_local_branch_stands(world: AdoptionWorld) -> None:
    real_git(world.clone, "branch", ADOPTED_BRANCH)


@pytest.mark.parametrize(
    ("arrange", "refusal"),
    [
        pytest.param(
            _bob_holds_the_branch,
            f"issue #{WORK_ITEM} is claimed by Bob (builder) on issue #9 branch {ADOPTED_BRANCH}",
            id="a-live-claim-of-another-session",
        ),
        pytest.param(
            _a_local_branch_stands,
            f"branch {ADOPTED_BRANCH!r} already exists here; remove it, then run start again",
            id="a-local-branch-of-the-head-branch-name",
        ),
        pytest.param(
            _the_storage_is_the_state_ref,
            "aco start --pr is a github command; storage = state-ref has no pull requests to adopt",
            id="state-ref-storage",
        ),
        pytest.param(
            _the_pull_request_is_closed,
            f"pull request #{ADOPTED_PULL_REQUEST} is not open; it cannot be adopted",
            id="closed-pull-request",
        ),
        pytest.param(
            _the_pull_request_is_merged,
            f"pull request #{ADOPTED_PULL_REQUEST} is not open; it cannot be adopted",
            id="merged-pull-request",
        ),
        pytest.param(
            _the_head_branch_is_of_another_repository,
            f"pull request #{ADOPTED_PULL_REQUEST} proposes a branch of fork/other; "
            "cross-repository pull requests are not classified",
            id="cross-repository-head",
        ),
    ],
)
def test_start_refuses_a_pull_request_that_fails_a_check_before_it_builds_anything(
    work_item_world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    arrange: Callable[[AdoptionWorld], None],
    refusal: str,
) -> None:
    """Spec: START-40 (ADOPT-01, ADOPT-02, ADOPT-03, ADOPT-13), START-42 -- a state-ref storage, a
    pull request not open or of another repository, a claim of anyone else on the head branch or
    a local branch of its name refuses before the build and leaves everything as found."""
    world = work_item_world
    arrange(world)
    before = world.effects()

    result = start_work_item(capsys)

    assert (result.status, result.stdout, result.stderr) == (2, "", f"ERROR: {refusal}\n")
    assert world.effects() == before


def test_start_rerun_by_the_holder_reprints_its_claim_and_builds_and_claims_nothing(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-42 -- this session's own builder claim, alone on the branch, is a rerun."""
    world = work_item_world
    start_work_item(capsys).expect_success()
    claim = adopted_claim(world)
    before = world.effects()

    rerun = start_work_item(capsys)

    assert (rerun.status, rerun.stdout, rerun.stderr) == (0, _claimed_line(claim), "")
    assert adopted_claim(world) == claim
    assert world.effects() == before


def test_start_applies_the_items_priority_check_until_out_of_order_gives_a_reason(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-40 (CLM-08, CLM-09) -- a higher-ranked free item refuses, and
    `--out-of-order` turns the refusal into a warning beside the claim."""
    world = work_item_world
    _a_higher_ranked_item_is_free(world)
    before = world.effects()

    refused = start_work_item(capsys)
    allowed = start_work_item(capsys, "--out-of-order", OUT_OF_ORDER_REASON)

    assert (refused.status, refused.stdout, world.effects() == before) == (2, "", False)
    assert refused.stderr.startswith("ERROR: higher-priority actionable item #3")
    assert allowed.status == 0
    assert "WARNING: higher-priority actionable item #3" in allowed.stdout
    assert adopted_claim(world).identity == protocol.IssueIdentity(WORK_ITEM)


def test_start_refuses_a_scope_that_differs_from_the_items_own(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-40 (CLAIM-54) -- the item's claim checks run unchanged at the head."""
    world = work_item_world
    before = world.effects()

    result = start_work_item(capsys, "--scope", "pyproject.toml")

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ERROR: {cmd_start_claim.CLAIM_SCOPE_MISMATCH}\n",
    )
    assert world.effects() == before


def _the_claim_push_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    fail_every_state_ref_push(
        monkeypatch, protocol.PushRejectedError("! [remote rejected] (failed to lock)")
    )


def _the_claim_push_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    fail_every_state_ref_push(monkeypatch, protocol.ClaimError("push timed out"), lands=False)


@pytest.mark.parametrize(
    ("arrange", "pair_stays"),
    [
        pytest.param(_the_claim_push_is_rejected, False, id="refused-claim-drops-the-pair"),
        pytest.param(_the_claim_push_is_sent, True, id="unknown-outcome-keeps-the-pair"),
    ],
)
def test_start_drops_the_pair_of_a_refused_claim_and_keeps_that_of_an_unknown_outcome(
    work_item_world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    arrange: Callable[[pytest.MonkeyPatch], None],
    pair_stays: bool,
) -> None:
    """Spec: START-43 (ADOPT-21, ADOPT-22) -- a claim refused after the build removes worktree
    and branch; one whose push outcome is unknown keeps both."""
    world = work_item_world
    arrange(monkeypatch)

    result = start_work_item(capsys)

    assert result.status == 2
    assert result.stdout == build_lines(world)
    assert (removed_pair(world) in result.stderr, world.pull_request_directory.exists()) == (
        not pair_stays,
        pair_stays,
    )
    assert world.forge.body_writes == []


def test_land_lands_the_pull_request_releases_the_item_claim_and_removes_the_worktree(
    work_item_world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: START-44 -- `aco land` lands the lane like any issue lane and removes its clean
    worktree on the merged head."""
    world = work_item_world
    world.forge.merge_remote = world.remote
    world.list_files("uv.lock")
    the_forge_reads_the_branch_ready(world)
    start_work_item(capsys).expect_success()

    seed_approving_runs(world.clone, world.remote, claims_on_the_branch(world), world.head)
    landed = run_cli(["land", *world.land_arguments()], capsys)

    assert (landed.status, landed.stderr) == (0, "")
    assert (world.pull_request_directory.exists(), claims_on_the_branch(world)) == (False, ())


@pytest.mark.parametrize(
    ("state", "flags", "refusal"),
    [
        pytest.param(
            forge.ItemState.CLOSED,
            ("--scope", "uv.lock"),
            f"issue #{WORK_ITEM} is closed",
            id="closed-after-the-pull-request-check",
        ),
        pytest.param(
            forge.ItemState.MISSING,
            ("--scope", "uv.lock"),
            f"issue #{WORK_ITEM} does not exist here",
            id="missing-after-the-pull-request-check",
        ),
        pytest.param(
            forge.ItemState.MISSING,
            (),
            f"#{WORK_ITEM} does not exist",
            id="missing-while-its-scope-is-derived",
        ),
    ],
)
def test_start_refuses_an_item_that_left_the_open_board_before_it_builds_anything(
    work_item_world: AdoptionWorld,
    capsys: pytest.CaptureFixture[str],
    state: forge.ItemState,
    flags: tuple[str, ...],
    refusal: str,
) -> None:
    """Spec: CLM-12, CLM-24 -- the slice rules and the scope derivation name a target that is
    closed or missing."""
    world = work_item_world
    world.forge.board_issues = ()
    world.forge.issue_references[WORK_ITEM] = forge.ItemReference(state, None, None)
    before = world.effects()

    result = start_work_item(capsys, *flags)

    assert (result.status, result.stdout, result.stderr) == (2, "", f"ERROR: {refusal}\n")
    assert world.effects() == before
