"""Pull-request scenario values and the fake forge."""

import os
import re
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, board_issue
from cli_fixtures import (
    FROZEN_CLI_NOW,
    GITHUB_REMOTE_URL,
    CliRun,
    add_lane_worktree,
    local_branches,
    push_lane_branch,
    real_git,
    worktrees_and_branches,
)
from landing_world_parts import landing_listing, merge_on_the_forge, observe_merge_entry
from lane_run_entries import seed_landing_claim
from run_contexts import searchless
from store_fixtures import (
    claim_intent,
    lineage_observation,
    state_ref_tip,
)

from aco import (
    ahead_of_caller,
    body,
    cmd_land_door,
    forge,
    forge_records,
    github,
    protocol,
    session,
    store,
)
from aco.board_config import MergeMethod
from aco.forge import RepositoryId
from aco.forge_records import IssueDependency
from aco.session import RunContext

WORK_ITEM_ISSUE = 72
LANDING_BRANCH = f"codex/issue-{WORK_ITEM_ISSUE}-claims"
# A well-formed 40-hex sha (`protocol.COMMIT_PATTERN`) for every scenario that
# just needs one.
MERGE_COMMIT_SHA = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2"


Checks = tuple[forge.CheckRun, ...] | forge.ForgeError


def landing_pull_request(
    *,
    body: str,
    number: int = 12,
    base_ref_name: str = "main",
    head_ref_name: str = LANDING_BRANCH,
    head_repository: str = REPOSITORY,
    author: str = "ada",
    merged: bool = False,
    merge_commit: str | None = None,
    title: str = "feat: land the lane",
    author_is_dependency_bot: bool = False,
    changed_files: int = 1,
    default_branch: str | None = None,
) -> forge.Landing:
    """`merge_commit` defaults to a shared sha once `merged` is true and an unmerged pull request
    has none; `default_branch` defaults to the branch the pull request targets."""
    return forge.Landing(
        number,
        author,
        body,
        github.repository_id(head_repository),
        head_ref_name,
        base_ref_name,
        (merge_commit or MERGE_COMMIT_SHA) if merged else None,
        title,
        MERGE_COMMIT_SHA,
        author_is_dependency_bot,
        changed_files,
        base_ref_name if default_branch is None else default_branch,
    )


def landing_readiness(
    number: int = 12,
    *,
    head_sha: str = MERGE_COMMIT_SHA,
    mergeable_state: str = forge.MERGEABLE_STATE_CLEAN,
    checks: tuple[forge.CheckRun, ...] = (forge.CheckRun("ci", forge.CHECK_CONCLUSION_SUCCESS),),
) -> forge.LandingReadiness:
    return forge.LandingReadiness(number, True, False, head_sha, mergeable_state, checks)


def serve_forge[ServedForge: "FakeForge | github.GitHubForge"](
    monkeypatch: pytest.MonkeyPatch, forge: ServedForge
) -> ServedForge:
    """Installs one arranged forge, a fake or an adapter over a fake transport, as GitHub's."""

    def arranged(repository: RepositoryId) -> ServedForge:
        return forge

    monkeypatch.setattr(github, "GitHubForge", arranged)
    return forge


@dataclass
class FakeForge:
    board_issues: tuple[forge_records.Issue, ...] = ()
    board_open_pull_requests: tuple[forge_records.PullRequest, ...] = ()
    board_merged_pull_requests: tuple[forge_records.PullRequest, ...] = ()
    board_builds: int = 0
    board_dependencies: dict[int, tuple[IssueDependency, ...]] = field(
        default_factory=dict[int, tuple[IssueDependency, ...]]
    )
    board_reopened: dict[int, datetime] = field(default_factory=dict[int, datetime])
    repository: forge.RepositoryId = field(default_factory=lambda: github.repository_id(REPOSITORY))
    default_branch_name: str = "main"
    landings: dict[int, forge.Landing] = field(default_factory=dict[int, forge.Landing])
    landing_reads: list[int] = field(default_factory=list[int])
    changes_by_number: dict[int, forge.PullRequestChanges | forge.ForgeError] = field(
        default_factory=dict[int, forge.PullRequestChanges | forge.ForgeError]
    )
    changes_reads: list[int] = field(default_factory=list[int])
    parents: dict[int, forge_records.ParentIssue] = field(
        default_factory=dict[int, forge_records.ParentIssue]
    )
    children: dict[int, forge_records.ChildList] = field(
        default_factory=dict[int, forge_records.ChildList]
    )
    closed_issues: set[int] = field(default_factory=set[int])
    recently_closed_issues: tuple[forge.ClosedIssue, ...] = ()
    closed_issue_cutoffs: list[datetime] = field(default_factory=list[datetime])
    labelled_issues: dict[str, tuple[forge_records.Issue, ...]] = field(
        default_factory=dict[str, tuple[forge_records.Issue, ...]]
    )
    labelled_listing_error: protocol.ClaimError | None = None
    labelled_listings: list[str] = field(default_factory=list[str])
    landing_comments: dict[int, str] = field(default_factory=dict[int, str])
    issue_references: dict[int, forge.ItemReference] = field(
        default_factory=dict[int, forge.ItemReference]
    )
    issue_reference_lookups: list[int] = field(default_factory=list[int])
    created_children: list[tuple[int, str, str, body.ItemKind]] = field(
        default_factory=list[tuple[int, str, str, body.ItemKind]]
    )
    created_issues: list[tuple[str, str, body.ItemKind]] = field(
        default_factory=list[tuple[str, str, body.ItemKind]]
    )
    linked_children: list[tuple[int, int]] = field(default_factory=list[tuple[int, int]])
    retyped_items: list[tuple[int, body.ItemKind]] = field(
        default_factory=list[tuple[int, body.ItemKind]]
    )
    added_labels: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])
    add_label_error: protocol.ClaimError | None = None
    removed_labels: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])
    next_created_child_number: int = 900
    item_bodies: dict[int, str] = field(default_factory=dict[int, str])
    fail_update_item_body: bool = False
    update_item_body_error: protocol.ClaimError | None = None
    update_item_body_lands_before_error: bool = False
    body_writes: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])
    body_replacings: list[str] = field(default_factory=list[str])
    scripted_item_reads: list[str | forge.ItemReference | forge.ForgeError | None] = field(
        default_factory=list[str | forge.ItemReference | forge.ForgeError | None]
    )
    fail_create_child_relation: bool = False
    fail_set_item_kind: bool = False
    lists_pull_requests: bool = True
    drop_created_issue_type: bool = False
    readiness_by_number: dict[int, forge.LandingReadiness] = field(
        default_factory=dict[int, forge.LandingReadiness]
    )
    # Each read after the first answers, the last state repeating: `mergeable_state` settling.
    later_readiness_by_number: dict[int, tuple[forge.LandingReadiness, ...]] = field(
        default_factory=dict[int, tuple[forge.LandingReadiness, ...]]
    )
    readiness_reads: dict[int, int] = field(default_factory=dict[int, int])
    commit_checks_by_sha: dict[str, Checks | Callable[[bool], Checks]] = field(
        default_factory=dict[str, Checks | Callable[[bool], Checks]]
    )
    merge_calls: list[tuple[int, str, MergeMethod, str, str]] = field(
        default_factory=list[tuple[int, str, MergeMethod, str, str]]
    )
    merge_requests: list[tuple[str, MergeMethod]] = field(
        default_factory=list[tuple[str, MergeMethod]]
    )
    merge_error: forge.ForgeError | None = None
    delete_error: forge.ForgeError | None = None
    close_error: forge.ForgeError | None = None
    merge_sha: str = MERGE_COMMIT_SHA
    merge_remote: Path | None = None
    closes_on_merge: bool = False
    allowed_methods: frozenset[MergeMethod] | None = None
    branch_rules: dict[str, tuple[frozenset[MergeMethod], ...]] = field(
        default_factory=dict[str, tuple[frozenset[MergeMethod], ...]]
    )
    merge_rules_reads: list[str] = field(default_factory=list[str])
    deleted_branches: list[str] = field(default_factory=list[str])
    head_board_config: str | None = ""
    head_list: str | None = None
    file_reads: list[tuple[Path, str]] = field(default_factory=list[tuple[Path, str]])
    quality_config: str | None = None
    quality_config_at_other_refs: str | None = None
    quality_config_error: forge.ForgeError | None = None
    quality_config_reads: list[str] = field(default_factory=list[str])
    requests: int = field(default=0, init=False)
    _requests_lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def _run(self) -> None:
        """Mirrors `GitHubForge._run`: every read that would cost a round trip
        calls this once. Locked because `board` fans reads out across threads."""
        with self._requests_lock:
            self.requests += 1

    def create_issue(self, *, title: str, body: str, kind: body.ItemKind) -> int:
        """This fake's mirror of `GitHubForge.create_issue`: a fresh issue with no recorded
        parent, the orphan shape a failed `link_child` leaves behind. `drop_created_issue_type`
        simulates GitHub dropping the type: the issue exists untyped and the create raises."""
        number = self.next_created_child_number
        self.next_created_child_number += 1
        self.created_issues.append((title, body, kind))
        stored_kind = None if self.drop_created_issue_type else kind
        self.board_issues = (
            *self.board_issues,
            board_issue(number, title, body, kind=stored_kind),
        )
        if self.drop_created_issue_type:
            raise forge.ForgeIssueTypeNotSetError(
                created=number, type_name=github.ITEM_KIND_TYPE_NAMES[kind]
            )
        return number

    def link_child(self, parent: int, child: int) -> None:
        """This fake's mirror of `GitHubForge.link_child`: records `child` as `parent`'s open
        sub-issue; `fail_create_child_relation` fails the POST, leaving the orphan `cut` adopts."""
        self.linked_children.append((parent, child))
        if self.fail_create_child_relation:
            raise protocol.ClaimError("relation POST failed (simulated)")
        self.children[parent] = (
            *self.children.get(parent, ()),
            forge_records.ChildItem(child, forge_records.ChildState.OPEN, f"Child {child}"),
        )
        self.parents[child] = forge_records.ParentIssue(
            forge_records.IssueReference(self.repository.path, parent), ""
        )

    def create_child(self, *, parent: int, title: str, body: str, kind: body.ItemKind) -> int:
        """This fake's mirror of `GitHubForge.create_child`: composed from `create_issue` and
        `link_child` as the real adapter is."""
        self.created_children.append((parent, title, body, kind))
        number = self.create_issue(title=title, body=body, kind=kind)
        try:
            self.link_child(parent, number)
        except protocol.ClaimError as error:
            raise forge.ForgePartialChildCreationError(
                child=number,
                parent=parent,
                step=f"record #{number} as a sub-issue of #{parent}",
                cause=error,
            ) from error
        return number

    def update_item_body(self, number: int, body: str, *, replacing: str) -> None:
        """`update_item_body_error` answers instead of a write unless the write landed first
        (`update_item_body_lands_before_error`). A pull request's body is its landing's."""
        if self.fail_update_item_body:
            raise protocol.ClaimError("update item body failed (simulated)")
        if self.update_item_body_error is None or self.update_item_body_lands_before_error:
            self.body_writes.append((number, body))
            self.body_replacings.append(replacing)
            self.item_bodies[number] = body
            if number in self.landings:
                self.landings[number] = replace(self.landings[number], body=body)
        if self.update_item_body_error is not None:
            raise self.update_item_body_error

    def set_item_kind(self, number: int, kind: body.ItemKind) -> None:
        """`fail_set_item_kind` simulates GitHub dropping the new type
        (ITEM-46): the item keeps its old type and the retype raises."""
        if self.fail_set_item_kind:
            raise forge.ForgeError("retype dropped (simulated)")
        self.retyped_items.append((number, kind))

    def add_label(self, number: int, label: str) -> None:
        """Records the call; `add_label_error` answers instead of the label."""
        self.added_labels.append((number, label))
        if self.add_label_error is not None:
            raise self.add_label_error

    def remove_label(self, number: int, label: str) -> None:
        self.removed_labels.append((number, label))

    def close_landed_item(self, number: int, *, pull_request: int) -> None:
        """Records the comment and the close as state."""
        if self.close_error is not None:
            raise self.close_error
        self.landing_comments[number] = github.landing_comment(pull_request)
        self.closed_issues.add(number)

    def landing_readiness(self, number: int) -> forge.LandingReadiness:
        """A test seeds `readiness_by_number` directly."""
        self._run()
        readiness = self.readiness_by_number.get(number)
        if readiness is None:
            raise protocol.ClaimError(f"GitHub has no readiness for pull request #{number}")
        reads = self.readiness_reads.get(number, 0)
        self.readiness_reads[number] = reads + 1
        later = self.later_readiness_by_number.get(number, ())
        if reads > 0 and later:
            return later[min(reads - 1, len(later) - 1)]
        return readiness

    def commit_checks(self, sha: str, *, push_only: bool = False) -> tuple[forge.CheckRun, ...]:
        """This fake's mirror of `GitHubForge.commit_checks`: scripted per sha (a callable is
        given the caller's `push_only`), no checks (or the scripted error) otherwise."""
        self._run()
        checks = self.commit_checks_by_sha.get(sha, ())
        checks = checks(push_only) if callable(checks) else checks
        if isinstance(checks, forge.ForgeError):
            raise checks
        return checks

    def allowed_merge_methods(self) -> frozenset[MergeMethod] | None:
        """This fake's mirror of `GitHubForge.allowed_merge_methods`:
        `allowed_methods`, `None` -- settings withheld -- by default."""
        self._run()
        return self.allowed_methods

    def merge_rules(self, branch: str) -> forge.BranchMergeRules:
        """This fake's mirror of `GitHubForge.merge_rules`: `branch_rules` for `branch`,
        no rule and no queue by default; every read is recorded in `merge_rules_reads`."""
        self._run()
        self.merge_rules_reads.append(branch)
        return forge.BranchMergeRules(False, self.branch_rules.get(branch, ()))

    def merge_landing(
        self,
        number: int,
        *,
        head_sha: str,
        method: MergeMethod,
        title: str,
        body: str,
    ) -> str:
        """This fake's mirror of `GitHubForge.merge_landing`: records every call, merges
        into `merge_remote`'s default branch with `method` when it names a real bare
        repository, and closes every issue the body names with `Closes #<n>` when
        `closes_on_merge`. The pull request keeps `head_sha` as its recorded head."""
        self._run()
        self.merge_requests.append((head_sha, method))
        if self.merge_error is not None:
            raise self.merge_error
        self.merge_calls.append((number, head_sha, method, title, body))
        sha = self.merge_sha
        landing = self.landings[number]
        if self.closes_on_merge:
            self.closed_issues.update(
                int(closed) for closed in re.findall(r"Closes #(\d+)", landing.body)
            )
        if self.merge_remote is not None:
            sha = merge_on_the_forge(
                self.merge_remote,
                self.default_branch_name,
                landing.source_branch,
                f"{title}\n\n{body}",
                method,
            )
        self.landings[number] = replace(landing, merge_commit=sha, head_sha=head_sha)
        return sha

    def delete_branch(self, branch: str) -> None:
        if self.delete_error is not None:
            raise self.delete_error
        self._run()
        self.deleted_branches.append(branch)

    def file_at_commit(self, path: Path, sha: str) -> str | None:
        """This fake's mirror of `GitHubForge.file_at_commit`: every pull request head carries
        `head_board_config` (empty by default) and `head_list` (the list of code built ahead
        of its caller) as its files, `None` removing one. Each read's path and commit land in
        `file_reads`."""
        self._run()
        if path == cmd_land_door.QUALITY_CONFIG_PATH:
            self.quality_config_reads.append(sha)
            if self.quality_config_error is not None:
                raise self.quality_config_error
            if sha == self.default_branch_name:
                return self.quality_config
            return self.quality_config_at_other_refs
        self.file_reads.append((path, sha))
        return self.head_list if path == Path(ahead_of_caller.LIST_PATH) else self.head_board_config

    def list_open_board_issues(self) -> tuple[forge_records.Issue, ...]:
        self._run()
        return self.board_issues

    def find_landing(self, number: int) -> forge.Landing | None:
        self._run()
        self.landing_reads.append(number)
        return self.landings.get(number)

    def landing(self, number: int) -> forge.Landing:
        detail = self.find_landing(number)
        if detail is None:
            raise protocol.ClaimError(f"GitHub has no pull request #{number}")
        return detail

    def pull_request_changes(self, detail: forge.Landing) -> forge.PullRequestChanges:
        self._run()
        self.changes_reads.append(detail.number)
        changes = self.changes_by_number[detail.number]
        if isinstance(changes, forge.ForgeError):
            raise changes
        return changes

    def _item_reference_value(self, number: int) -> forge.ItemReference:
        served = self.issue_references.get(number)
        if served is not None:
            return served
        state = forge.ItemState.CLOSED if number in self.closed_issues else forge.ItemState.OPEN
        # `landings` is this fake's set of pull requests, so the one flag that
        # distributes `check` is derived from it rather than set twice, and
        # a pull request's body is its landing's.
        landing = self.landings.get(number)
        return forge.ItemReference(
            state, "", "" if landing is None else landing.body, landing is not None
        )

    def item_reference(self, number: int) -> forge.ItemReference:
        """`scripted_item_reads` answers the next reads in order -- a body, a whole
        reference, a failure, or `None` for the served reference -- before the
        served one."""
        self._run()
        self.issue_reference_lookups.append(number)
        served = self._item_reference_value(number)
        scripted = self.scripted_item_reads.pop(0) if self.scripted_item_reads else None
        if isinstance(scripted, forge.ForgeError):
            raise scripted
        if isinstance(scripted, forge.ItemReference):
            return scripted
        return served if scripted is None else replace(served, body=scripted)

    def item_references(self, numbers: Iterable[int]) -> Mapping[int, forge.ItemReference]:
        """Stands in for the state-ref board's batched read that `item close` uses."""
        ordered = tuple(dict.fromkeys(numbers))
        if not ordered:
            return {}
        self._run()
        self.issue_reference_lookups.extend(ordered)
        return {number: self._item_reference_value(number) for number in ordered}

    def parent_issue(self, number: int) -> forge_records.ParentIssue | None:
        self._run()
        return self.parents.get(number)

    def parent_number(self, number: int) -> int | None:
        self._run()
        parent = self.parents.get(number)
        return parent.reference.number if parent else None

    def board_relations(self, numbers: Iterable[int]) -> Mapping[int, forge.ItemRelations]:
        """A number that exists only as another repository's issue is answered as GitHub
        answers a relations read of a missing issue: not found."""
        asked = tuple(dict.fromkeys(numbers))
        if not asked:
            return {}
        self._run()
        missing = self._numbers_of_other_repositories().intersection(asked)
        if missing:
            raise forge.ForgeNotFoundError(f"#{min(missing)} does not exist in {self.repository}")
        return {
            number: forge.ItemRelations(
                self.board_dependencies.get(number, ()), self.children.get(number, ())
            )
            for number in asked
        }

    def _numbers_of_other_repositories(self) -> set[int]:
        return {
            parent.reference.number
            for parent in self.parents.values()
            if not parent.sits_in(self.repository.path)
        } - self.children.keys()

    def list_open_board_pull_requests(self) -> tuple[forge_records.PullRequest, ...]:
        self._run()
        return self.board_open_pull_requests

    def reopened_at(self, numbers: Iterable[int]) -> Mapping[int, datetime | None]:
        asked = dict.fromkeys(numbers)
        if asked:
            self._run()
        return {number: self.board_reopened.get(number) for number in asked}

    def list_recent_merged_board_pull_requests(
        self, since: datetime
    ) -> tuple[forge_records.PullRequest, ...]:
        self._run()
        self.board_builds += 1
        return self.board_merged_pull_requests

    def list_recently_closed_issues(self, since: datetime) -> tuple[forge.ClosedIssue, ...]:
        self._run()
        self.closed_issue_cutoffs.append(since)
        return self.recently_closed_issues

    def newest_labelled_issues(self, label: str) -> tuple[forge_records.Issue, ...]:
        self._run()
        self.labelled_listings.append(label)
        if self.labelled_listing_error is not None:
            raise self.labelled_listing_error
        return self.labelled_issues.get(label, ())


def assert_github_world(github_clone: Path, bare_remote: Path) -> None:
    """Verify the arranged GitHub checkout before running its command."""
    assert real_git(github_clone, "ls-files", ".aco/board.toml").stdout == ".aco/board.toml\n"
    main = real_git(github_clone, "rev-parse", "main").stdout.strip()
    assert real_git(github_clone, "rev-parse", "origin/HEAD").stdout.strip() == main
    assert (
        real_git(github_clone, "config", "--get", "remote.origin.url").stdout
        == f"{GITHUB_REMOTE_URL}\n"
    )
    assert (
        real_git(github_clone, "ls-remote", "origin", "refs/heads/main").stdout
        == f"{main}\trefs/heads/main\n"
    )
    assert state_ref_tip(bare_remote) is None


@pytest.fixture
def github_world(github_clone: Path, bare_remote: Path) -> Path:
    """The checkout and bare remote of a GitHub-hosted board, asserted to be
    a consistent world; a module that only needs the check ignores the path."""
    assert_github_world(github_clone, bare_remote)
    return github_clone


@pytest.fixture
def frozen_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's clock, `RunContext.today`, reads the frozen day; nothing else is patched."""

    def frozen(repo: RepositoryId | None) -> RunContext:
        return searchless(repo, build_forge=session.build_forge, today=FROZEN_CLI_NOW.date)

    monkeypatch.setattr(session, "run_context", frozen)


LANDING_DEFAULT_BRANCH = "main"


@dataclass
class LandingWorld:
    clone: Path
    remote: Path
    forge: FakeForge
    unchanged: dict[str, object]
    default_branch: str = field(default=LANDING_DEFAULT_BRANCH, kw_only=True)


@dataclass
class LaneLandingWorld(LandingWorld):
    head: str
    entry_lineage: list[tuple[object, object]]


def lane_landing_world(
    clone: Path,
    remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    identity: protocol.ClaimIdentity,
    branch: str,
    body: str,
    methods: frozenset[MergeMethod] | None,
    default_branch: str = LANDING_DEFAULT_BRANCH,
    holder: str = "Ada",
    role: str = "builder",
    distinct_detail: bool = False,
    error: forge.ForgeError | None = None,
    rules: tuple[frozenset[MergeMethod], ...] = (),
    head_config: str = "",
    arrange: Callable[[FakeForge, str], None] | None = None,
    scope: tuple[str, ...] | None = None,
    stored_run: bool = True,
) -> LaneLandingWorld:
    """Publish a claimed lane and snapshot it after the caller's final arrangement."""
    head = push_lane_branch(clone, branch)
    changed = tuple(real_git(clone, "diff", "--name-only", default_branch, head).stdout.split())
    intent = claim_intent(
        identity=identity,
        branch=branch,
        agent=holder,
        role=role,
        claim_id="landing",
        scope=scope or changed,
        base=protocol.ObjectId(real_git(clone, "rev-parse", default_branch).stdout.strip()),
    )
    seeded = seed_landing_claim(clone, remote, intent, head, stored_run=stored_run)
    detail = replace(
        landing_pull_request(body=body, head_ref_name=branch, base_ref_name=default_branch),
        head_sha=real_git(clone, "rev-parse", default_branch).stdout.strip()
        if distinct_detail
        else head,
    )
    client = serve_forge(
        monkeypatch,
        FakeForge(
            landings={12: detail, 13: replace(detail, number=13)},
            readiness_by_number={12: landing_readiness(head_sha=head)},
            changes_by_number={n: landing_listing(head, *(scope or changed)) for n in (12, 13)},
            merge_remote=remote,
            merge_error=error,
            allowed_methods=methods,
            branch_rules={default_branch: rules},
            default_branch_name=default_branch,
            head_board_config=head_config,
        ),
    )
    if arrange is not None:
        arrange(client, head)
    shared = landing_world(
        clone, remote, client, remote_tip=seeded.tip, default_branch=default_branch
    )
    entry = observe_merge_entry(monkeypatch, client, clone)
    return LaneLandingWorld(
        clone, remote, client, shared.unchanged, head, entry, default_branch=shared.default_branch
    )


@dataclass(frozen=True)
class LandedWorld:
    landing: LaneLandingWorld
    lane: Path


def arrange_follow_up_failures(
    client: FakeForge,
    close_error: str | None,
    delete_error: str | None,
) -> None:
    """Keep the item open until release and install the requested follow-up failures."""
    client.closes_on_merge = False
    client.close_error = forge.ForgeError(close_error) if close_error else None
    client.delete_error = forge.ForgeError(delete_error) if delete_error else None


def landed_world(
    github_clone: Path,
    remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    identity: protocol.ClaimIdentity | None = None,
    branch: str = "codex/issue-72-claims",
    body: str = "Work-Item: #72\n\nCloses #72",
    extra_arrange: Callable[[FakeForge, str], None] | None = None,
    default_branch: str = LANDING_DEFAULT_BRANCH,
    head_config: str = "",
    stored_run: bool = True,
) -> LandedWorld:
    """Add the claimed lane beside the landing checkout and verify the common setup."""
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("GIT_DISCOVERY_ACROSS_FILESYSTEM", "1")
    lane = github_clone.parent / "lane"

    def arrange(client: FakeForge, head: str) -> None:
        if extra_arrange is not None:
            extra_arrange(client, head)
        add_lane_worktree(github_clone, lane, branch)
        observed = {
            "locale": os.environ["LC_ALL"],
            "discovery": os.environ["GIT_DISCOVERY_ACROSS_FILESYSTEM"],
            "checkout.branch": real_git(github_clone, "branch", "--show-current").stdout,
            "checkout.status": real_git(github_clone, "status", "--porcelain").stdout,
            "landing.merged": client.landings[12].merged,
        }
        expected = {
            "locale": "C",
            "discovery": "1",
            "checkout.branch": default_branch + "\n",
            "checkout.status": "",
            "landing.merged": False,
        }
        assert observed == expected

    landing = lane_landing_world(
        github_clone,
        remote,
        monkeypatch,
        identity=protocol.IssueIdentity(72) if identity is None else identity,
        branch=branch,
        body=body,
        methods=None,
        default_branch=default_branch,
        head_config=head_config,
        arrange=arrange,
        stored_run=stored_run,
    )
    return LandedWorld(landing, lane)


def landing_world(
    clone: Path,
    remote: Path,
    forge: FakeForge,
    *,
    remote_tip: str | None = None,
    default_branch: str = LANDING_DEFAULT_BRANCH,
) -> LandingWorld:
    """Snapshot the fully arranged checkout before invoking land."""
    worktrees, branches = worktrees_and_branches(clone)
    world = LandingWorld(clone, remote, forge, {}, default_branch=default_branch)
    unchanged: dict[str, object] = {
        "merge": [],
        "delete": [],
        "close": set(forge.closed_issues),
        "body": [],
        "remote": remote_tip,
        "local": None,
        "worktrees": worktrees,
        "branches": branches,
        "trunk": real_git(clone, "rev-parse", world.default_branch).stdout,
        "stamp": None,
        "anchor": None,
    }
    world.unchanged = unchanged
    observed = landing_effects(world)
    assert observed == unchanged
    return world


def landing_effects(world: LandingWorld) -> dict[str, object]:
    worktrees, branches = worktrees_and_branches(world.clone)
    stamp, anchor = lineage_observation(world.clone)
    return {
        "merge": list(world.forge.merge_calls),
        "delete": list(world.forge.deleted_branches),
        "close": set(world.forge.closed_issues),
        "body": list(world.forge.body_writes),
        "remote": state_ref_tip(world.remote),
        "local": state_ref_tip(world.clone),
        "worktrees": worktrees,
        "branches": branches,
        "trunk": real_git(world.clone, "rev-parse", world.default_branch).stdout,
        "stamp": stamp,
        "anchor": anchor,
    }


def landed_observations(
    world: LaneLandingWorld,
    result: CliRun,
    *,
    branch: str,
    method: MergeMethod,
    title: str,
    parents: int,
    closed: frozenset[int],
    release: str,
    remaining_branches: frozenset[str],
) -> tuple[dict[str, object], dict[str, object]]:
    """Observe a completed landing against caller-owned outcomes without invoking land."""
    effects = landing_effects(world)
    calls = world.forge.merge_calls
    trunk = real_git(world.clone, "rev-parse", world.default_branch).stdout.strip()
    remote_claims = store.peek_state(worktree=world.clone, remote=str(world.remote)).claims
    topology = tuple(
        line
        for line in real_git(world.clone, "worktree", "list", "--porcelain").stdout.splitlines()
        if line.startswith(("worktree ", "branch "))
    )
    branches = local_branches(world.clone)
    entry = world.entry_lineage[0] if world.entry_lineage else ("missing", "missing")
    merge = calls[0] if calls else (None, None, None, None, "")
    comparisons: dict[str, tuple[object, object]] = {
        "exit": (result.status, 0),
        "stderr": (result.stderr, ""),
        "stdout.release": (release in result.stdout, True),
        "merge.count": (len(calls), 1),
        "merge.number": (merge[0], 12),
        "merge.head": (merge[1], world.head),
        "merge.method": (merge[2], method),
        "merge.title": (merge[3], title),
        "delete": (effects["delete"], [branch]),
        "close": (effects["close"], set(closed)),
        "body": (effects["body"], []),
        "remote.moved": (effects["remote"] != world.unchanged["remote"], True),
        "claims": (remote_claims, {}),
        "local": (effects["local"], None),
        "worktrees": (
            topology,
            (f"worktree {world.clone}", f"branch refs/heads/{world.default_branch}"),
        ),
        "branches": (branches, remaining_branches),
        "trunk.changed": (trunk + "\n" != world.unchanged["trunk"], True),
        "trunk.same": (trunk == world.forge.landings[12].merge_commit, True),
        "trunk.parents": (
            len(real_git(world.clone, "rev-list", "--parents", "-n", "1", trunk).stdout.split())
            - 1,
            parents,
        ),
        "stamp": (effects["stamp"] is not None, True),
        "anchor": (effects["anchor"] is not None, True),
        "entry.stamp": (entry[0], None),
        "entry.anchor": (entry[1], None),
    }
    return (
        {key: actual for key, (actual, _) in comparisons.items()},
        {key: wanted for key, (_, wanted) in comparisons.items()},
    )
