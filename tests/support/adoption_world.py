"""The adoption world: pull request #45 of a GitHub-form repository whose head branch sits on
the bare remote, the fake forge that serves it, and the helpers every adoption test shares.
Registered as a pytest plugin, so its `world` fixture resolves by name in every module."""

import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from board_fixtures import board_issue, complete_contract
from cli_fixtures import (
    ADOPTED_BRANCH,
    ADOPTED_PULL_REQUEST,
    CliRun,
    dependabot_pull_request,
    fresh_observation,
    pull_request_listing,
    push_repository_trunk,
    real_git,
    run_cli,
    track_board_config,
    worktrees_and_branches,
)
from github_fixtures import FakeForge, landing_readiness, serve_forge
from lane_record_fixtures import land_arguments_with_record
from store_fixtures import claim_intent, state_ref_tip

from aco import forge, protocol, store

DEPENDENCY_PATHS_CONFIG = 'dependency_paths = ["uv.lock", "pyproject.toml"]\n'
ADOPTED_BODY = "Bump x\n\nNo-Item: deps"
WORK_ITEM = 5
WORK_ITEM_BODY = f"Release x\n\nWork-Item: #{WORK_ITEM}\nCloses #{WORK_ITEM}"


def publish_branch_tip(clone: Path, message: str) -> str:
    """A fresh commit adding an empty file on top of `clone`'s `HEAD` (a squash landing needs a
    change), forced onto the remote as the pull request's head branch; no local ref moves."""
    empty_blob = real_git(clone, "hash-object", "-w", "--no-filters", "/dev/null").stdout.strip()
    real_git(clone, "update-index", "--add", "--cacheinfo", f"100644,{empty_blob},{message}.txt")
    tree = real_git(clone, "write-tree").stdout.strip()
    real_git(clone, "reset", "-q")
    tip = real_git(clone, "commit-tree", tree, "-p", "HEAD", "-m", message).stdout.strip()
    real_git(clone, "push", "-q", "--force", "origin", f"{tip}:refs/heads/{ADOPTED_BRANCH}")
    return tip


@dataclass(frozen=True)
class Effects:
    """Everything a refusal before the build must leave exactly as it found it."""

    state_ref_tip: str | None
    worktrees_and_branches: tuple[str, str]
    pull_request_directory_exists: bool
    written_bodies: dict[int, str]


@dataclass
class AdoptionWorld:
    """Pull request #45 of a GitHub-form repository whose head branch sits on
    the bare remote, and the fake forge that serves it."""

    clone: Path
    remote: Path
    forge: FakeForge
    head: str

    @property
    def pull_request_directory(self) -> Path:
        return self.clone.parent / f"{self.clone.name}-worktrees" / f"pr-{ADOPTED_PULL_REQUEST}"

    def serve(self, edit: Callable[[forge.Landing], forge.Landing]) -> None:
        self.forge.landings[ADOPTED_PULL_REQUEST] = edit(self.forge.landings[ADOPTED_PULL_REQUEST])

    def land_arguments(self, reviewed: str | None = None) -> list[str]:
        """The `aco land` arguments for the pull request: the head reviewed (the world's by
        default) and a lane record file approving it, since an adopted lane stores no run."""
        head = self.head if reviewed is None else reviewed
        return land_arguments_with_record(self.clone.parent, head, ADOPTED_PULL_REQUEST)

    def list_files(self, *paths: str) -> None:
        self.forge.changes_by_number[ADOPTED_PULL_REQUEST] = pull_request_listing(
            self.head, *(forge.ChangedFile(path, None) for path in paths)
        )

    def move_the_head_while_listing(self) -> None:
        """The forge's second reading of the pull request names another head than its first."""
        listing = pull_request_listing(self.head, forge.ChangedFile("uv.lock", None))
        self.forge.changes_by_number[ADOPTED_PULL_REQUEST] = replace(
            listing, after=forge.ListingReading("b" * 40, listing.after.changed_files)
        )

    def effects(self) -> Effects:
        return Effects(
            state_ref_tip(self.remote),
            worktrees_and_branches(self.clone),
            os.path.lexists(self.pull_request_directory),
            dict(self.forge.item_bodies),
        )


@pytest.fixture
def world(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> AdoptionWorld:
    """Bootstrapped state, a tracked dependency configuration, and open pull
    request #45 changing `uv.lock` and `pyproject.toml` from `dependabot/uv/x`."""
    track_board_config(github_clone, DEPENDENCY_PATHS_CONFIG)
    push_repository_trunk(github_clone, "origin")
    run_cli(["bootstrap"], capsys).expect_success()
    head = publish_branch_tip(github_clone, "bump x")
    served = serve_forge(
        monkeypatch,
        FakeForge(
            landings={ADOPTED_PULL_REQUEST: dependabot_pull_request(head)},
            changes_by_number={
                ADOPTED_PULL_REQUEST: pull_request_listing(
                    head,
                    forge.ChangedFile("uv.lock", None),
                    forge.ChangedFile("pyproject.toml", None),
                )
            },
        ),
    )
    return AdoptionWorld(github_clone, bare_remote, served, head)


def serve_work_item(world: AdoptionWorld, body: str = WORK_ITEM_BODY) -> None:
    """Open item #5 over `uv.lock` on the forge, and pull request #45 declaring `body`."""
    item = board_issue(WORK_ITEM, "Release x", complete_contract("Release x.", scope=["uv.lock"]))
    world.forge.board_issues = (item,)
    world.forge.issue_references[WORK_ITEM] = forge.ItemReference(
        forge.ItemState.OPEN, item.title, item.body
    )
    world.serve(lambda landing: replace(landing, body=body))


def start_work_item(
    capsys: pytest.CaptureFixture[str], *arguments: str, item: int = WORK_ITEM
) -> CliRun:
    return run_cli(["start", str(item), "--pr", str(ADOPTED_PULL_REQUEST), *arguments], capsys)


def adopt(capsys: pytest.CaptureFixture[str], *arguments: str, kind: str = "deps") -> CliRun:
    return run_cli(
        ["start", "--pr", str(ADOPTED_PULL_REQUEST), "--no-item", kind, *arguments], capsys
    )


def claim_the_branch_as(
    agent: str,
    identity: protocol.ClaimIdentity | None = None,
    claim_id: str = "a1",
    *,
    role: str = "builder",
    branch: str = ADOPTED_BRANCH,
    scope: tuple[str, ...] = ("uv.lock",),
) -> Callable[[AdoptionWorld], None]:
    claimed_identity = protocol.LaneIdentity() if identity is None else identity

    def claim(world: AdoptionWorld) -> None:
        store.commit_transition(
            observed=fresh_observation(world.clone, world.remote),
            subject=store.transition_subject("claim", claimed_identity, branch),
            intent=claim_intent(
                identity=claimed_identity,
                agent=agent,
                role=role,
                branch=branch,
                base=protocol.ObjectId(world.head),
                scope=scope,
                claim_id=claim_id,
                operation_id=f"op-{claim_id}",
            ),
        )

    return claim


def build_lines(world: AdoptionWorld) -> str:
    return f"worktree: {world.pull_request_directory}\nbranch: {ADOPTED_BRANCH}\n"


def removed_pair(world: AdoptionWorld) -> str:
    return (
        f"removed worktree {world.pull_request_directory} and branch "
        f"'{ADOPTED_BRANCH}' this start created\n"
    )


def claims_on_the_branch(world: AdoptionWorld) -> tuple[protocol.ActiveClaim, ...]:
    state = store.fetch_state(worktree=world.clone, remote=str(world.remote))
    return protocol.claims_on_branch(state.claims, ADOPTED_BRANCH)


def adopted_claim(world: AdoptionWorld) -> protocol.ActiveClaim:
    """The one live claim on the head branch."""
    state = store.fetch_state(worktree=world.clone, remote=str(world.remote))
    [claim] = protocol.claims_on_branch(state.claims, ADOPTED_BRANCH)
    return claim


def released_line(claim: protocol.ActiveClaim) -> str:
    return f"RELEASED lane {ADOPTED_BRANCH}: {claim.claim_id}\nfreed: none\nnext: none\n"


def refusal_line(sentence: str) -> str:
    return f"ERROR: pull request #{ADOPTED_PULL_REQUEST} {sentence}\n"


def remote_tip(world: AdoptionWorld, branch: str) -> str:
    return real_git(world.clone, "ls-remote", "origin", f"refs/heads/{branch}").stdout.split()[0]


def repush_the_branch(world: AdoptionWorld, *paths: str) -> str:
    """The bot's force-push: the pull request's head, its listing and the list of files all
    move to a commit that is no descendant of the old head."""
    repushed = publish_branch_tip(world.clone, "re-push")
    world.serve(lambda landing: replace(landing, head_sha=repushed))
    world.head = repushed
    world.list_files(*paths)
    return repushed


def the_forge_reads_the_branch_ready(world: AdoptionWorld) -> None:
    world.forge.readiness_by_number[ADOPTED_PULL_REQUEST] = landing_readiness(
        ADOPTED_PULL_REQUEST, head_sha=world.head
    )


def hold_a_peer_branch(
    world: AdoptionWorld, branch: str, *, scope: tuple[str, ...], commits: tuple[str, ...]
) -> str:
    """Bob's live claim on issue 9 over `scope`, its local `branch` committing `commits`;
    returns the branch's tip."""
    current = real_git(world.clone, "branch", "--show-current").stdout.strip()
    real_git(world.clone, "checkout", "-q", "-b", branch)
    for name in commits:
        (world.clone / name).write_text("changed on the peer's branch\n")
    real_git(world.clone, "add", ".")
    real_git(world.clone, "commit", "-q", "-m", "peer work")
    tip = real_git(world.clone, "rev-parse", "HEAD").stdout.strip()
    real_git(world.clone, "checkout", "-q", current)
    store.commit_transition(
        observed=fresh_observation(world.clone, world.remote),
        subject=store.transition_subject("claim", protocol.IssueIdentity(9), branch),
        intent=claim_intent(
            identity=protocol.IssueIdentity(9),
            agent="Bob",
            branch=branch,
            base=protocol.ObjectId(world.head),
            scope=scope,
            claim_id="b9",
            operation_id="op-b9",
        ),
    )
    return tip
