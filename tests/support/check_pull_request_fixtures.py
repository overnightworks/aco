"""Worlds, cases and the `check_pull_request` fixture of the `aco check <pr>` tests."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from cli_fixtures import pull_request_listing, real_git, run_cli, track_board_config
from fake_gh import FakeGh, Resource
from github_fixtures import (
    LANDING_BRANCH,
    MERGE_COMMIT_SHA,
    WORK_ITEM_ISSUE,
    FakeForge,
    assert_github_world,
    landing_pull_request,
    serve_forge,
)
from github_pages import api_head, api_issue, api_pull_request
from store_fixtures import claim_intent, publish_claims_from_a_second_clone

from aco import board_config, body, forge, forge_records, protocol

ITEM_CLAIM = claim_intent(
    identity=protocol.IssueIdentity(72), branch=LANDING_BRANCH, scope=("README.md",)
)
LANE_BRANCH = "docs/tidy-readme"
LANE_CLAIM = claim_intent(
    identity=protocol.LaneIdentity(),
    branch=LANE_BRANCH,
    scope=("README.md", "pyproject.toml", "uv.lock", ".github/workflows", "src/x.py"),
)
WORK_ITEM = f"{REPOSITORY}#72"
PARENT_ISSUE = 79
PARENT = f"{REPOSITORY}#{PARENT_ISSUE}"
README_LISTING = forge.PullRequestChanges(
    forge.ListingReading(MERGE_COMMIT_SHA, 1),
    forge.ListingReading(MERGE_COMMIT_SHA, 1),
    (forge.ChangedFile("README.md", None),),
)


WORK_ITEM_PULL_REQUEST_ACCEPTED = (
    f"PR #12 by ada declares Work-Item: {REPOSITORY}#{WORK_ITEM_ISSUE}\n"
)


def serve_json(gh: FakeGh, path: str, answer: object) -> None:
    """`path` answered with `answer` behind an ETag."""
    gh.serve(path, Resource(json.dumps(answer), etag=f"E-{path}"))


def serve_work_item_pull_request(gh: FakeGh, clone: Path, remote: Path) -> None:
    """Pull request #12, declaring Work-Item #72, served by `gh`, and its claim on `remote`."""
    publish_claims_from_a_second_clone(clone, remote, (ITEM_CLAIM,))
    repository = f"repos/{REPOSITORY}"
    serve_json(gh, repository, {"default_branch": "main"})
    serve_json(gh, f"{repository}/issues/{WORK_ITEM_ISSUE}", api_issue())
    serve_json(
        gh,
        f"{repository}/pulls/12",
        api_pull_request(
            body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
            head=api_head(ref=LANDING_BRANCH),
            merged_at=None,
        ),
    )
    serve_json(
        gh, f"{repository}/pulls/12/files", [{"filename": "README.md", "status": "modified"}]
    )


def issue_reference_of_kind(kind: body.ItemKind | None) -> dict[int, forge.ItemReference]:
    """The work item's reference when the world gives it a kind; else the fake's default."""
    if kind is None:
        return {}
    return {WORK_ITEM_ISSUE: forge.ItemReference(forge.ItemState.OPEN, "", "", False, kind=kind)}


@dataclass(frozen=True)
class ParentWorld:
    text: str
    other_open_children: int = 0
    foreign_open_children: int = 0
    closed_children: int = 0
    kind: body.ItemKind | None = body.ItemKind.CONTAINER
    repository: str = REPOSITORY


@dataclass(frozen=True)
class PullRequestWorld:
    claims: tuple[protocol.ClaimIntent, ...] = (ITEM_CLAIM,)
    head_branch: str = LANDING_BRANCH
    head_repository: str = REPOSITORY
    target_branch: str = "main"
    default_branch: str = "main"
    dependency_paths: tuple[str, ...] = ()
    lane_shared: tuple[str, ...] = ()
    listing: forge.PullRequestChanges | forge.ForgeError = README_LISTING
    parent: ParentWorld | None = None
    item_kind: body.ItemKind | None = None
    ahead_of_caller: str | None = None
    author: str = "ada"
    author_is_dependency_bot: bool = False
    merged: bool = False

    def landing(self, body: str) -> forge.Landing:
        return landing_pull_request(
            body=body,
            head_ref_name=self.head_branch,
            head_repository=self.head_repository,
            base_ref_name=self.target_branch,
            default_branch=self.default_branch,
            merged=self.merged,
            author=self.author,
            author_is_dependency_bot=self.author_is_dependency_bot,
        )


ITEM_WORLD = PullRequestWorld()
LANE_WORLD = PullRequestWorld(claims=(LANE_CLAIM,), head_branch=LANE_BRANCH)


def listing_of(*paths: str) -> forge.PullRequestChanges:
    return pull_request_listing(
        MERGE_COMMIT_SHA, *(forge.ChangedFile(path, None) for path in paths)
    )


def item_world(
    listing: forge.PullRequestChanges,
    *,
    scope: tuple[str, ...] = ("README.md",),
    shared: str = "",
    peers: tuple[protocol.ClaimIntent, ...] = (),
) -> PullRequestWorld:
    """A work-item pull request on `LANDING_BRANCH` whose claim holds `scope`, beside the
    claims of `peers`."""
    claim = claim_intent(identity=protocol.IssueIdentity(72), branch=LANDING_BRANCH, scope=scope)
    return PullRequestWorld(
        claims=(claim, *peers), listing=listing, lane_shared=(shared,) if shared else ()
    )


@dataclass(frozen=True)
class PullRequestCase:
    body: str
    exit: int
    stdout: str
    stderr: str
    envelope: dict[str, object]
    forge_requests: int
    world: PullRequestWorld
    changes_reads: tuple[int, ...] = ()
    json_stderr: str = ""


@dataclass(frozen=True)
class WriteTrace:
    clone_refs: tuple[str, ...]
    remote_refs: str
    created_children: tuple[tuple[int, str, str, body.ItemKind], ...]
    created_issues: tuple[tuple[str, str, body.ItemKind], ...]
    linked_children: tuple[tuple[int, int], ...]
    item_bodies: dict[int, str]
    body_writes: tuple[tuple[int, str], ...]
    retyped_items: tuple[tuple[int, body.ItemKind], ...]
    merge_requests: tuple[tuple[str, board_config.MergeMethod], ...]
    merge_calls: tuple[tuple[int, str, board_config.MergeMethod, str, str], ...]
    deleted_branches: tuple[str, ...]
    landing_comments: dict[int, str]
    closed_issues: frozenset[int]
    landings: dict[int, forge.Landing]


@dataclass(frozen=True)
class PullRequestObservation:
    exit: int | str | None
    stdout: str
    stderr: str
    forge_requests: int
    changes_reads: tuple[int, ...]
    written: WriteTrace


def outside(named: str) -> str:
    return (
        f"changes {named}, which dependency_paths in .aco/board.toml does not name; "
        "a bump that needs a code edit lands as No-Item: fix"
    )


def declares(
    body: str,
    label: str,
    forge_requests: int,
    world: PullRequestWorld = ITEM_WORLD,
    changes_reads: tuple[int, ...] = (),
    *,
    notes: tuple[str, ...] = (),
) -> PullRequestCase:
    """An accepted declaration has read the listing once; only `deps` rows count that read.
    Its `notes` print after the declaration, on stderr under `--json`."""
    already_counted = bool(changes_reads)
    printed_notes = "".join(f"{note}\n" for note in notes)
    return PullRequestCase(
        body=body,
        exit=0,
        stdout=f"PR #12 by {world.author} declares {label}\n{printed_notes}",
        stderr="",
        envelope={"ok": True, "reason": "valid", "kind": "pull_request", "number": 12},
        forge_requests=forge_requests if already_counted else forge_requests + 1,
        world=world,
        changes_reads=(12,),
        json_stderr=printed_notes,
    )


def refused(
    body: str,
    message: str,
    forge_requests: int,
    world: PullRequestWorld = ITEM_WORLD,
    changes_reads: tuple[int, ...] = (),
) -> PullRequestCase:
    return PullRequestCase(
        body=body,
        exit=2,
        stdout="",
        stderr=f"REFUSED: pull request #12 {message}\n",
        envelope={
            "ok": False,
            "reason": "invalid_classification",
            "kind": "pull_request",
            "number": 12,
            "message": message,
        },
        forge_requests=forge_requests,
        world=world,
        changes_reads=changes_reads,
    )


def unavailable(
    body: str,
    message: str,
    forge_requests: int,
    world: PullRequestWorld,
    changes_reads: tuple[int, ...],
) -> PullRequestCase:
    return PullRequestCase(
        body=body,
        exit=2,
        stdout="",
        stderr=f"ERROR: {message}\n",
        envelope={"ok": False, "reason": "unavailable", "message": message},
        forge_requests=forge_requests,
        world=world,
        changes_reads=changes_reads,
        json_stderr=f"ERROR: {message}\n",
    )


def rendered(rows: dict[str, PullRequestCase]) -> list[object]:
    return [
        param
        for identifier, case in rows.items()
        for param in (
            pytest.param(case, [], id=identifier),
            pytest.param(
                replace(case, stdout=json.dumps(case.envelope) + "\n", stderr=case.json_stderr),
                ["--json"],
                id=identifier + "-json",
            ),
        )
    ]


def parent_of_work_item(parent: ParentWorld | None) -> dict[int, forge_records.ParentIssue]:
    if parent is None:
        return {}
    reference = forge_records.IssueReference(parent.repository, PARENT_ISSUE)
    return {WORK_ITEM_ISSUE: forge_records.ParentIssue(reference, parent.text, parent.kind)}


def children_of_parent(parent: ParentWorld | None) -> dict[int, forge_records.ChildList]:
    if parent is None:
        return {}
    open_numbers = (WORK_ITEM_ISSUE, *range(73, 73 + parent.other_open_children))
    closed_numbers = range(90, 90 + parent.closed_children)
    return {
        PARENT_ISSUE: (
            *(
                forge_records.ChildItem(n, forge_records.ChildState.OPEN, "Child")
                for n in open_numbers
            ),
            *(
                forge_records.ForeignChild(
                    forge_records.IssueReference("other/repo", number),
                    forge_records.ChildState.OPEN,
                )
                for number in range(954, 954 + parent.foreign_open_children)
            ),
            *(
                forge_records.ChildItem(number, forge_records.ChildState.CLOSED, "Child")
                for number in closed_numbers
            ),
        )
    }


def assert_parent_arranged(forge_world: FakeForge, parent: ParentWorld | None) -> None:
    if parent is None:
        assert (forge_world.parents, forge_world.children) == ({}, {})
        return
    assert set(forge_world.parents) == {WORK_ITEM_ISSUE}
    listed = forge_world.children.get(PARENT_ISSUE, ())
    children = forge_records.local_children(listed)
    open_numbers = [
        child.number for child in children if child.state is forge_records.ChildState.OPEN
    ]
    closed_numbers = [
        child.number for child in children if child.state is forge_records.ChildState.CLOSED
    ]
    assert WORK_ITEM_ISSUE in open_numbers
    assert len(open_numbers) - 1 == parent.other_open_children
    assert len(closed_numbers) == parent.closed_children
    assert len({*open_numbers, *closed_numbers}) == len(children)
    assert len(listed) - len(children) == parent.foreign_open_children


def written_by(forge_world: FakeForge, clone: Path, remote: Path) -> WriteTrace:
    return WriteTrace(
        clone_refs=tuple(
            record
            for record in real_git(
                clone, "for-each-ref", "--format=%(refname) %(objectname)"
            ).stdout.splitlines()
            if record.split(" ", 1)[0] != "refs/worktree/aco/state"
        ),
        remote_refs=real_git(remote, "for-each-ref").stdout,
        created_children=tuple(forge_world.created_children),
        created_issues=tuple(forge_world.created_issues),
        linked_children=tuple(forge_world.linked_children),
        item_bodies=dict(forge_world.item_bodies),
        body_writes=tuple(forge_world.body_writes),
        retyped_items=tuple(forge_world.retyped_items),
        merge_requests=tuple(forge_world.merge_requests),
        merge_calls=tuple(forge_world.merge_calls),
        deleted_branches=tuple(forge_world.deleted_branches),
        landing_comments=dict(forge_world.landing_comments),
        closed_issues=frozenset(forge_world.closed_issues),
        landings=dict(forge_world.landings),
    )


Flags = list[str]
PullRequestCheck = Callable[[PullRequestCase, Flags], None]


@pytest.fixture
def check_pull_request(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> PullRequestCheck:
    monkeypatch.setenv("LC_ALL", "C")
    assert_github_world(github_clone, bare_remote)

    def check(case: PullRequestCase, flags: Flags) -> None:
        if case.world.dependency_paths or case.world.lane_shared:
            track_board_config(
                github_clone,
                f"dependency_paths = {json.dumps(list(case.world.dependency_paths))}\n"
                f"lane_shared = {json.dumps(list(case.world.lane_shared))}\n",
            )
            real_git(github_clone, "push", "-q", "origin", "main")
        tracked = real_git(github_clone, "show", f"HEAD:{board_config.CONFIG_PATH}").stdout
        configured = board_config.parse_config(tracked, board_config.CONFIG_PATH)
        assert configured.dependency_paths == case.world.dependency_paths
        assert configured.lane_shared == case.world.lane_shared
        seeded = publish_claims_from_a_second_clone(github_clone, bare_remote, case.world.claims)
        assert {(claim.identity, claim.branch) for claim in seeded.claims.values()} == {
            (claim.identity, claim.branch) for claim in case.world.claims
        }
        forge_world = serve_forge(
            monkeypatch,
            FakeForge(
                landings={12: case.world.landing(case.body)},
                changes_by_number={12: case.world.listing},
                default_branch_error=forge.ForgeError(
                    "check reads the default branch off the pull request"
                ),
                head_list=case.world.ahead_of_caller,
                issue_references=issue_reference_of_kind(case.world.item_kind),
                parents=parent_of_work_item(case.world.parent),
                children=children_of_parent(case.world.parent),
            ),
        )
        assert_parent_arranged(forge_world, case.world.parent)
        before = written_by(forge_world, github_clone, bare_remote)
        result = run_cli(["check", "12", *flags], capsys)
        observed = PullRequestObservation(
            result.status,
            result.stdout,
            result.stderr,
            forge_world.requests,
            tuple(forge_world.changes_reads),
            written_by(forge_world, github_clone, bare_remote),
        )
        expected = PullRequestObservation(
            case.exit, case.stdout, case.stderr, case.forge_requests, case.changes_reads, before
        )
        assert observed == expected

    return check


def accepted_with_parent(body: str, parent: ParentWorld) -> PullRequestCase:
    return declares(body, f"Work-Item: {WORK_ITEM}", 4, PullRequestWorld(parent=parent))


def refused_with_parent(
    body: str, message: str, parent: ParentWorld, forge_requests: int = 4
) -> PullRequestCase:
    return refused(body, message, forge_requests, PullRequestWorld(parent=parent))
