"""`aco check <pr>`: declarations, dependency paths and parents in the real GitHub world."""

from dataclasses import replace
from pathlib import Path

import pytest
from board_fixtures import (
    HELD_FOR_THE_OPERATOR,
    REPOSITORY,
    block_body,
    complete_contract,
    ruled_expectation,
    slice_entries,
)
from check_pull_request_fixtures import (
    ITEM_WORLD,
    LANE_BRANCH,
    LANE_WORLD,
    PARENT,
    PARENT_ISSUE,
    WORK_ITEM,
    Flags,
    ParentWorld,
    PullRequestCase,
    PullRequestCheck,
    PullRequestWorld,
    accepted_with_parent,
    declares,
    item_world,
    listing_of,
    outside,
    refused,
    refused_with_parent,
    rendered,
    unavailable,
)
from cli_fixtures import pull_request_listing
from git_on_path import git_on_path
from github_fixtures import LANDING_BRANCH, MERGE_COMMIT_SHA
from option_cards import open_option_entry, returned_option_entry
from store_fixtures import claim_intent

from aco import body, forge, protocol

pytestmark = pytest.mark.integration


WORK_ITEM_BODY = "Work-Item: #72\n\nCloses #72"
NO_ITEM_BODY = "No-Item: docs\n\nTidy the README."
FORK = "fork/agent-coordination"
FORK_REFUSAL = f"proposes a branch of {FORK}; cross-repository pull requests are not classified"
NO_LINE = "carries no `Work-Item:` or `No-Item:` line"
TWO_LINES = "carries 2 classification lines; exactly one is required"
NO_CLAIM = f"has no active claim for #72 on branch {LANDING_BRANCH!r}"
CONTAINER_REFUSAL = (
    f"Work-Item {WORK_ITEM} is a container; a container lands through its children: "
    "declare the child item this change lands, or cut one with aco cut 72"
)
NO_LANE = f"has no active issue-less lane claim on branch {LANE_BRANCH!r}"
DEPS_CLOSING_REFERENCE = (
    f"declares no work item but closes {REPOSITORY}#5; name it as the work item"
)
FORK_WORLD = PullRequestWorld(head_repository=FORK)
OTHER_ITEM_BRANCH = claim_intent(identity=protocol.IssueIdentity(72), branch="codex/other-lane")
OTHER_LANE_BRANCH = claim_intent(identity=protocol.LaneIdentity(), branch="docs/another-lane")
ITEM_CLAIM_ON_LANE_BRANCH = claim_intent(identity=protocol.IssueIdentity(72), branch=LANE_BRANCH)
DEPS_BODY = "No-Item: deps"
DEPENDENCY_PATHS = ("pyproject.toml", "uv.lock", ".github/workflows/")
NO_DEPENDENCY_PATHS = "declares No-Item: deps, but .aco/board.toml names no dependency_paths"
UNLISTED_CHANGE = "changed while aco listed its files; run the command again"
OTHER_HEAD = "b" * 40
DEPS_WORLD = replace(LANE_WORLD, dependency_paths=DEPENDENCY_PATHS)
UNCLAIMED_DEPS_WORLD = replace(DEPS_WORLD, claims=())


def deps_world(listing: forge.PullRequestChanges | forge.ForgeError) -> PullRequestWorld:
    return replace(DEPS_WORLD, listing=listing)


# Requests (the work item's own read apart) read the pull request alone; a work item also
# reads the sub-issue relation unless its claim fails first, a `deps` listing is one more,
# and so are a recorded parent's children unless the parent itself is refused before them.
DECLARATIONS = {
    "qualified-work-item": declares(
        f"Work-Item: {WORK_ITEM}\n\nCloses #72", f"Work-Item: {WORK_ITEM}", 3
    ),
    "short-work-item": declares(
        f"Work-Item: #72\n\nCloses {WORK_ITEM}", f"Work-Item: {WORK_ITEM}", 3
    ),
    "implements-is-no-closing-reference": declares(
        "Work-Item: #72\n\nCloses #72\n\nImplements #80", f"Work-Item: {WORK_ITEM}", 3
    ),
    "task-work-item": declares(
        WORK_ITEM_BODY,
        f"Work-Item: {WORK_ITEM}",
        3,
        replace(ITEM_WORLD, item_kind=body.ItemKind.TASK),
    ),
    "merged-pull-request": declares(
        "Work-Item: #72\n\nCloses #72",
        f"Work-Item: {WORK_ITEM}",
        3,
        replace(ITEM_WORLD, merged=True),
    ),
    "documentation": declares(NO_ITEM_BODY, "No-Item: docs", 1, LANE_WORLD),
    "keyword-and-value-in-any-case": declares(
        "no-item:  DOCS \n\nTidy.", "No-Item: docs", 1, LANE_WORLD
    ),
}

CLASSIFICATION_REFUSALS = {
    "no-classification-line": refused("Advances #72\n\nJust some prose.", NO_LINE, 1),
    "classification-line-in-a-fence": refused(
        "Documents the convention:\n\n```\nWork-Item: #72\n```\n", NO_LINE, 1
    ),
    "work-item-and-no-item": refused("Work-Item: #72\nNo-Item: docs\n\nCloses #72", TWO_LINES, 1),
    "two-no-item-lines": refused("No-Item: docs\nNo-Item: fix\n", TWO_LINES, 1),
    "two-work-items": refused(
        "Work-Item: #72\nWork-Item: #73\n\nCloses #72\nCloses #73",
        "names two work items, #72 and #73; split it",
        1,
    ),
    "free-text-work-item": refused(
        "Work-Item: soon\n\nCloses #72",
        "carries `Work-Item: soon`; a work item reads OWNER/REPO#n or #n",
        1,
    ),
    "bare-number-work-item": refused(
        "Work-Item: 72\n\nCloses #72",
        "carries `Work-Item: 72`; a work item reads OWNER/REPO#n or #n",
        1,
    ),
    "unknown-no-item-kind": refused(
        "No-Item: chore\n\nHousekeeping.",
        "carries `No-Item: chore`; an issue-less pull request is docs, fix, or deps",
        1,
    ),
    "branch-of-another-repository": refused(WORK_ITEM_BODY, FORK_REFUSAL, 1, FORK_WORLD),
    "branch-of-another-repository-for-deps": refused("No-Item: deps", FORK_REFUSAL, 1, FORK_WORLD),
    "branch-of-another-repository-before-the-body": refused(
        "Advances #72", FORK_REFUSAL, 1, FORK_WORLD
    ),
    "not-the-default-branch": refused(
        WORK_ITEM_BODY,
        "targets 'release', not the default branch 'trunk'",
        1,
        PullRequestWorld(target_branch="release", default_branch="trunk"),
    ),
}

CLAIM_AND_CLOSING_REFUSALS = {
    "work-item-of-another-repository": refused(
        "Work-Item: other/repo#5\n\nCloses other/repo#5",
        "names work item other/repo#5 of another repository, which holds no claim here",
        1,
    ),
    "work-item-of-another-repository-numbered-like-a-container": refused(
        "Work-Item: other/repo#72\n\nCloses other/repo#72",
        "names work item other/repo#72 of another repository, which holds no claim here",
        1,
        PullRequestWorld(item_kind=body.ItemKind.CONTAINER),
    ),
    "work-item-claimed-on-another-branch": refused(
        WORK_ITEM_BODY, NO_CLAIM, 2, PullRequestWorld(claims=(OTHER_ITEM_BRANCH,))
    ),
    "container-work-item-with-its-claim": refused(
        WORK_ITEM_BODY, CONTAINER_REFUSAL, 2, replace(ITEM_WORLD, item_kind=body.ItemKind.CONTAINER)
    ),
    "container-work-item-without-any-claim": refused(
        WORK_ITEM_BODY,
        CONTAINER_REFUSAL,
        2,
        PullRequestWorld(claims=(), item_kind=body.ItemKind.CONTAINER),
    ),
    "work-item-without-any-claim": refused(
        WORK_ITEM_BODY, NO_CLAIM, 2, PullRequestWorld(claims=())
    ),
    "lane-claimed-on-another-branch": refused(
        NO_ITEM_BODY,
        NO_LANE,
        1,
        PullRequestWorld(claims=(OTHER_LANE_BRANCH,), head_branch=LANE_BRANCH),
    ),
    "item-claim-on-the-head-branch": refused(
        NO_ITEM_BODY,
        NO_LANE,
        1,
        PullRequestWorld(claims=(ITEM_CLAIM_ON_LANE_BRANCH,), head_branch=LANE_BRANCH),
    ),
    "lane-without-any-claim": refused(
        NO_ITEM_BODY, NO_LANE, 1, PullRequestWorld(claims=(), head_branch=LANE_BRANCH)
    ),
    "issue-less-closing-reference": refused(
        "No-Item: fix\n\nCloses #72",
        f"declares no work item but closes {WORK_ITEM}; name it as the work item",
        1,
        LANE_WORLD,
    ),
    "lane-claim-before-closing-reference": refused(
        "No-Item: fix\n\nCloses #72",
        NO_LANE,
        1,
        PullRequestWorld(claims=(), head_branch=LANE_BRANCH),
    ),
    "deps-without-any-claim-before-the-configuration": refused(
        DEPS_BODY, NO_LANE, 1, replace(LANE_WORLD, claims=())
    ),
    "deps-without-any-claim-before-the-listing": refused(
        DEPS_BODY, NO_LANE, 1, replace(UNCLAIMED_DEPS_WORLD, listing=listing_of("uv.lock"))
    ),
    "deps-closing-reference-before-the-configuration": refused(
        "No-Item: deps\nCloses #5", DEPS_CLOSING_REFERENCE, 1, LANE_WORLD
    ),
    "deps-closing-reference-before-the-listing": refused(
        "No-Item: deps\nCloses #5", DEPS_CLOSING_REFERENCE, 1, deps_world(listing_of("uv.lock"))
    ),
    "missing-closing-reference": refused(
        "Work-Item: #72\n\nNo closing keyword here.",
        f"carries no closing reference for its work item {WORK_ITEM}",
        3,
    ),
    "closing-another-item": refused(
        "Work-Item: #72\n\nCloses #72\nCloses #99",
        f"closes {REPOSITORY}#99 besides its work item {WORK_ITEM}; a pull request lands one item",
        3,
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(DECLARATIONS))
def test_a_pull_request_declaring_a_claimed_item_or_lane_is_accepted(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-04, LAND-05, LAND-20, LAND-101, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(CLASSIFICATION_REFUSALS))
def test_a_pull_request_without_one_valid_classification_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-06, LAND-07, LAND-08, LAND-09, LAND-10, LAND-11, LAND-12, LAND-13,
    LAND-32, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(CLAIM_AND_CLOSING_REFUSALS))
def test_a_pull_request_without_its_claim_or_its_own_closing_reference_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-14, LAND-15, LAND-16, LAND-17, LAND-18, LAND-19, LAND-101, CHECK-01"""
    check_pull_request(case, flags)


def listed_and_accepted(*paths: str) -> PullRequestCase:
    return declares(DEPS_BODY, "No-Item: deps", 2, deps_world(listing_of(*paths)), (12,))


def listed_and_refused(
    message: str, listing: forge.PullRequestChanges | forge.ForgeError
) -> PullRequestCase:
    return refused(DEPS_BODY, message, 2, deps_world(listing), (12,))


def listing_of_files(count: int, reported: int) -> forge.PullRequestChanges:
    files = [forge.ChangedFile(f"file-{index}", None) for index in range(count)]
    return pull_request_listing(MERGE_COMMIT_SHA, *files, reported=reported)


DEPENDENCY_ACCEPTANCES = {
    "listing-inside-the-dependency-paths": listed_and_accepted("uv.lock", "pyproject.toml"),
    "listing-in-a-directory-entry": listed_and_accepted(".github/workflows/a/b.yml"),
    "fix-is-not-judged-by-its-paths": declares(
        "No-Item: fix", "No-Item: fix", 1, deps_world(listing_of("src/x.py"))
    ),
    "documentation-is-not-judged-by-its-paths": declares(
        NO_ITEM_BODY, "No-Item: docs", 1, deps_world(listing_of("src/x.py"))
    ),
}

DEPENDABOT_WORLD = replace(
    DEPS_WORLD,
    author="app/dependabot",
    author_is_dependency_bot=True,
    listing=listing_of("uv.lock"),
)

DEPENDABOT_ROWS = {
    "dependabot-without-a-line-declares-deps": declares(
        "Bumps ruff.", "No-Item: deps", 2, DEPENDABOT_WORLD, (12,)
    ),
    "dependabot-with-a-fix-line-declares-fix": declares(
        "No-Item: fix", "No-Item: fix", 1, DEPENDABOT_WORLD
    ),
    "dependabot-with-a-malformed-line-is-refused": refused(
        "No-Item: deeps",
        "carries `No-Item: deeps`; an issue-less pull request is docs, fix, or deps",
        1,
        DEPENDABOT_WORLD,
    ),
    "dependabot-with-a-line-only-in-a-fence-declares-deps": declares(
        "```\nNo-Item: fix\n```", "No-Item: deps", 2, DEPENDABOT_WORLD, (12,)
    ),
    "dependabot-changing-a-path-outside-is-refused": refused(
        "Bumps ruff.",
        outside("src/x.py"),
        2,
        replace(DEPENDABOT_WORLD, listing=listing_of("src/x.py")),
        (12,),
    ),
    "dependabot-without-dependency-paths-is-refused": refused(
        "Bumps ruff.",
        NO_DEPENDENCY_PATHS,
        1,
        replace(DEPENDABOT_WORLD, dependency_paths=()),
    ),
    "dependabot-without-a-claim-is-refused": refused(
        "Bumps ruff.", NO_LANE, 1, replace(DEPENDABOT_WORLD, claims=())
    ),
    "another-author-without-a-line-is-refused": refused(
        "Bumps ruff.", NO_LINE, 1, replace(DEPENDABOT_WORLD, author_is_dependency_bot=False)
    ),
}

DEPENDENCY_PATH_REFUSALS = {
    "no-dependency-paths": refused(DEPS_BODY, NO_DEPENDENCY_PATHS, 1, LANE_WORLD),
    "path-outside": listed_and_refused(outside("src/x.py"), listing_of("uv.lock", "src/x.py")),
    "five-paths-outside": listed_and_refused(outside("a, b, c, and 2 more"), listing_of(*"edcba")),
    "rename-from-outside": listed_and_refused(
        outside("src/a.py"),
        pull_request_listing(MERGE_COMMIT_SHA, forge.ChangedFile("uv.lock", "src/a.py")),
    ),
    "rename-into-outside": listed_and_refused(
        outside("uv2.lock"),
        pull_request_listing(MERGE_COMMIT_SHA, forge.ChangedFile("uv2.lock", "uv.lock")),
    ),
    "directory-prefix-is-no-directory": listed_and_refused(
        outside(".github/workflowsX/a.yml"), listing_of(".github/workflowsX/a.yml")
    ),
    "configuration-file-is-no-dependency-path": listed_and_refused(
        outside(".aco/board.toml"), listing_of(".aco/board.toml")
    ),
    "path-with-escape": listed_and_refused(
        outside(r"src/\x1b]0;pwned\x07x.py"), listing_of("src/\x1b]0;pwned\x07x.py")
    ),
    "path-with-newline": listed_and_refused(
        outside(r"src/x.py\nPR #12 by bot declares No-Ite…"),
        listing_of("src/x.py\nPR #12 by bot declares No-Item: deps"),
    ),
    "long-path": listed_and_refused(
        outside("src/" + "x" * 35 + "…"), listing_of("src/" + "x" * 300)
    ),
}

LISTING_REFUSALS = {
    "fewer-records-than-changed-files": listed_and_refused(
        "lists 3000 of its 3200 changed files; aco judges only a complete listing",
        listing_of_files(3000, reported=3200),
    ),
    "more-records-than-changed-files": listed_and_refused(
        "lists 2 of its 1 changed files; aco judges only a complete listing",
        listing_of_files(2, reported=1),
    ),
    "incomplete-listing-of-a-work-item-pull-request": refused(
        WORK_ITEM_BODY,
        "lists 2 of its 1 changed files; aco judges only a complete listing",
        4,
        item_world(listing_of_files(2, reported=1)),
        (12,),
    ),
    "head-moves-while-listing": listed_and_refused(
        UNLISTED_CHANGE,
        replace(listing_of("uv.lock"), after=forge.ListingReading(OTHER_HEAD, 1)),
    ),
    "listing-of-another-head": listed_and_refused(
        UNLISTED_CHANGE, pull_request_listing(OTHER_HEAD, forge.ChangedFile("uv.lock", None))
    ),
    "head-moves-and-listing-is-incomplete": listed_and_refused(
        UNLISTED_CHANGE,
        replace(
            listing_of_files(3000, reported=3200), after=forge.ListingReading(OTHER_HEAD, 3200)
        ),
    ),
    "malformed-listing": unavailable(
        DEPS_BODY,
        "GitHub returned a malformed changed file",
        2,
        deps_world(forge.ForgeMalformedResponseError("GitHub returned a malformed changed file")),
        (12,),
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(DEPENDENCY_ACCEPTANCES))
def test_a_pull_request_inside_the_dependency_paths_or_of_another_kind_is_accepted(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-71, LAND-72, CHECK-01, PIN-44"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(DEPENDENCY_PATH_REFUSALS))
def test_a_deps_pull_request_changing_a_path_no_dependency_path_names_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-70, LAND-71, LAND-74, LAND-77, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(LISTING_REFUSALS))
def test_a_pull_request_is_judged_only_on_a_complete_unchanged_listing(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-73, LAND-75, LAND-76, LAND-90, CHECK-10, CHECK-01"""
    check_pull_request(case, flags)


def item_noted(named: str, world: PullRequestWorld) -> PullRequestCase:
    return declares(
        WORK_ITEM_BODY,
        f"Work-Item: {WORK_ITEM}",
        4,
        world,
        (12,),
        notes=(f"uncovered: {named}",),
    )


NARROW_DEPS_WORLD = replace(
    DEPS_WORLD,
    dependency_paths=("uv.lock",),
    claims=(claim_intent(identity=protocol.LaneIdentity(), branch=LANE_BRANCH, scope=("docs",)),),
    listing=listing_of("uv.lock"),
)

COVERED_PATHS = {
    "directory-scope-covers-a-nested-path": declares(
        WORK_ITEM_BODY,
        f"Work-Item: {WORK_ITEM}",
        3,
        item_world(listing_of("docs/a/b.md"), scope=("docs",)),
    ),
    "tracked-lane-shared-file-covers": declares(
        WORK_ITEM_BODY,
        f"Work-Item: {WORK_ITEM}",
        3,
        item_world(listing_of("README.md", ".aco/board.toml"), shared=".aco/board.toml"),
    ),
}

UNCOVERED_PATHS = {
    "work-item-path-outside": item_noted(
        "docs/x.md", item_world(listing_of("README.md", "docs/x.md"))
    ),
    "four-paths-outside": item_noted("a, b, c, and 1 more", item_world(listing_of(*"dcba"))),
    "untracked-lane-shared-covers-nothing": item_noted(
        "scripts/registry.txt",
        item_world(listing_of("scripts/registry.txt"), shared="scripts/registry.txt"),
    ),
    "rename-from-outside-into-scope": item_noted(
        "docs/old.md",
        item_world(
            pull_request_listing(MERGE_COMMIT_SHA, forge.ChangedFile("README.md", "docs/old.md"))
        ),
    ),
    "scope-below-a-changed-path-covers-no-ancestor": item_noted(
        "a",
        item_world(
            pull_request_listing(
                MERGE_COMMIT_SHA, forge.ChangedFile("a", None), forge.ChangedFile("a/b", None)
            ),
            scope=("a/b",),
        ),
    ),
    "directory-prefix-is-no-directory": item_noted(
        "docsX/a.md", item_world(listing_of("docsX/a.md"), scope=("docs",))
    ),
    "path-with-escape": item_noted(
        r"src/\x1b]0;pwned\x07x.py", item_world(listing_of("src/\x1b]0;pwned\x07x.py"))
    ),
    "docs-lane-outside-its-scope": declares(
        NO_ITEM_BODY,
        "No-Item: docs",
        2,
        replace(LANE_WORLD, listing=listing_of("other/x.py")),
        (12,),
        notes=("uncovered: other/x.py",),
    ),
    "deps-lane-inside-dependency-paths-outside-its-claim": declares(
        DEPS_BODY,
        "No-Item: deps",
        2,
        NARROW_DEPS_WORLD,
        (12,),
        notes=("uncovered: uv.lock",),
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(COVERED_PATHS))
def test_a_pull_request_changing_only_paths_its_claim_covers_is_accepted(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-87, LAND-88, LAND-90, CHECK-01"""
    check_pull_request(case, flags)


def test_a_listing_the_claim_scope_covers_never_reads_the_trunk_configuration(
    check_pull_request: PullRequestCheck, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: LAND-90"""
    git_calls = git_on_path(monkeypatch, tmp_path)
    covered = declares(
        WORK_ITEM_BODY, f"Work-Item: {WORK_ITEM}", 3, item_world(listing_of("README.md"))
    )

    check_pull_request(covered, [])

    trunk_configuration_reads = [
        call for call in git_calls() if "cat-file" in call and call[-1].endswith(":.aco/board.toml")
    ]
    assert trunk_configuration_reads == []


@pytest.mark.parametrize(("case", "flags"), rendered(UNCOVERED_PATHS))
def test_a_pull_request_changing_a_path_its_claim_does_not_cover_is_accepted_and_noted(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-87, LAND-88, LAND-74, LAND-77, LAND-90, CHECK-26, CHECK-01"""
    check_pull_request(case, flags)


CLOSES_ITEM_AND_PARENT = f"Work-Item: #72\n\nCloses #72\nCloses #{PARENT_ISSUE}"
CLOSES_PARENT_ONLY = f"Work-Item: #72\n\nCloses #{PARENT_ISSUE}"
CLOSE_PARENT_TOO = f"closes the last open child of parent {PARENT}; close the parent too"
UNCUT_ROW = (
    f"closes parent {PARENT} although its body still holds an uncut slice row; "
    "cut it or delete the row first"
)
HELD_PARENT = (
    f"closes parent {PARENT} although it still holds an open option line or an operator wait; "
    "rule the line or answer the step first"
)
NO_NEXT_LINE = (
    f"leaves parent {PARENT} open with {{}} other open {{}}, whose body carries no Next line"
)
NOT_A_CONTAINER = (
    f"has parent {PARENT} of kind {{}}, which is not a container; only a container holds children"
)
ONE_UNCUT_ROW = slice_entries("Scheibe 1")


PARENT_ACCEPTANCES = {
    "last-child-with-an-uncut-row-leaves-the-parent-open": accepted_with_parent(
        WORK_ITEM_BODY, ParentWorld(complete_contract("keiner", slice=ONE_UNCUT_ROW))
    ),
    "closing-the-parent-with-further-next-work": accepted_with_parent(
        CLOSES_ITEM_AND_PARENT, ParentWorld(complete_contract("Cut the next slice."))
    ),
    "closing-the-completed-parent": accepted_with_parent(
        CLOSES_ITEM_AND_PARENT, ParentWorld(complete_contract("keiner", now="Epic."))
    ),
    "last-child-with-an-operator-wait-leaves-the-parent-open": accepted_with_parent(
        WORK_ITEM_BODY, ParentWorld(complete_contract("keiner", **HELD_FOR_THE_OPERATOR))
    ),
    "last-child-with-an-open-card-leaves-the-parent-open": accepted_with_parent(
        WORK_ITEM_BODY,
        ParentWorld(complete_contract("keiner", expectation=[open_option_entry()])),
    ),
    "last-child-with-a-returned-card-leaves-the-parent-open": accepted_with_parent(
        WORK_ITEM_BODY,
        ParentWorld(complete_contract("keiner", expectation=[returned_option_entry()])),
    ),
    "last-child-with-a-ruled-card-closes-the-parent": accepted_with_parent(
        CLOSES_ITEM_AND_PARENT,
        ParentWorld(complete_contract("keiner", expectation=[ruled_expectation("Alt")])),
    ),
    "closed-children-do-not-keep-the-parent-open": accepted_with_parent(
        CLOSES_ITEM_AND_PARENT, ParentWorld(complete_contract("keiner"), closed_children=2)
    ),
    "other-children-parent-says-what-comes-next": accepted_with_parent(
        WORK_ITEM_BODY, ParentWorld(complete_contract("Dispatch slice 4."), other_open_children=1)
    ),
    "foreign-child-and-next-names-no-work": accepted_with_parent(
        WORK_ITEM_BODY, ParentWorld(complete_contract("keiner"), foreign_open_children=1)
    ),
    "other-child-and-next-names-no-work": accepted_with_parent(
        WORK_ITEM_BODY, ParentWorld(complete_contract("keiner"), other_open_children=1)
    ),
    "parent-in-another-repository-sets-no-parent-rule": declares(
        WORK_ITEM_BODY,
        f"Work-Item: {WORK_ITEM}",
        3,
        PullRequestWorld(parent=ParentWorld(complete_contract("keiner"), repository="other/repo")),
    ),
}

PARENT_CLOSING_REFUSALS = {
    "last-child-must-close-the-parent": refused_with_parent(
        WORK_ITEM_BODY, CLOSE_PARENT_TOO, ParentWorld(complete_contract("keiner"))
    ),
    "last-child-must-close-the-parent-whose-next-names-work": refused_with_parent(
        WORK_ITEM_BODY, CLOSE_PARENT_TOO, ParentWorld(complete_contract("Cut the next slice."))
    ),
    "closing-the-parent-that-waits-on-the-operator": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        HELD_PARENT,
        ParentWorld(complete_contract("keiner", **HELD_FOR_THE_OPERATOR)),
    ),
    "closing-the-parent-with-an-open-card": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        HELD_PARENT,
        ParentWorld(complete_contract("keiner", expectation=[open_option_entry()])),
    ),
    "closing-the-parent-with-a-returned-card": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        HELD_PARENT,
        ParentWorld(complete_contract("keiner", expectation=[returned_option_entry()])),
    ),
    "other-children-and-no-next-line": refused_with_parent(
        WORK_ITEM_BODY,
        NO_NEXT_LINE.format(1, "child"),
        ParentWorld(complete_contract("", now="Epic without a next step."), other_open_children=1),
    ),
    "foreign-child-and-no-next-line": refused_with_parent(
        WORK_ITEM_BODY,
        NO_NEXT_LINE.format(1, "child"),
        ParentWorld(complete_contract(""), foreign_open_children=1),
    ),
    "two-other-children-and-no-next-line": refused_with_parent(
        WORK_ITEM_BODY,
        NO_NEXT_LINE.format(2, "children"),
        ParentWorld(complete_contract(""), other_open_children=2),
    ),
    "closing-the-parent-besides-other-children": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        f"closes {PARENT} besides its work item {WORK_ITEM}; a pull request lands one item",
        ParentWorld(complete_contract("Dispatch slice 4."), other_open_children=1),
    ),
    "closing-a-parent-in-another-repository": refused_with_parent(
        f"Work-Item: #72\n\nCloses #72\nCloses other/repo#{PARENT_ISSUE}",
        f"closes other/repo#{PARENT_ISSUE} besides its work item {WORK_ITEM}; "
        "a pull request lands one item",
        ParentWorld(complete_contract("keiner"), repository="other/repo"),
        forge_requests=3,
    ),
    "closing-the-parent-with-an-uncut-row": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        UNCUT_ROW,
        ParentWorld(complete_contract("keiner", slice=ONE_UNCUT_ROW)),
    ),
    "closing-the-parent-with-an-unprintable-uncut-row": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        UNCUT_ROW,
        ParentWorld(complete_contract("keiner", slice=slice_entries("Scheibe\nzwei"))),
    ),
    "uncut-row-before-one-item-per-landing": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        UNCUT_ROW,
        ParentWorld(
            complete_contract("Dispatch slice 4.", slice=ONE_UNCUT_ROW), other_open_children=1
        ),
    ),
    "no-next-line-before-the-uncut-row": refused_with_parent(
        CLOSES_ITEM_AND_PARENT,
        NO_NEXT_LINE.format(1, "child"),
        ParentWorld(complete_contract("", slice=ONE_UNCUT_ROW), other_open_children=1),
    ),
    "missing-closing-reference-before-the-uncut-row": refused_with_parent(
        CLOSES_PARENT_ONLY,
        f"carries no closing reference for its work item {WORK_ITEM}",
        ParentWorld(complete_contract("keiner", slice=ONE_UNCUT_ROW)),
    ),
}

PARENT_REFUSALS = {
    "blockless-parent": refused_with_parent(
        WORK_ITEM_BODY,
        f"has parent {PARENT} with a body malformed: aco: no aco block",
        ParentWorld("## Now\nOld prose.\n"),
        forge_requests=3,
    ),
    "malformed-parent-block": refused_with_parent(
        WORK_ITEM_BODY,
        f"has parent {PARENT} with a body malformed: version: version must be exactly 1",
        ParentWorld(block_body('version = 2\nnow = "N"\nnext = "X"\ndone_when = "D"\n')),
        forge_requests=3,
    ),
    "first-defect-of-a-malformed-parent": refused_with_parent(
        WORK_ITEM_BODY,
        f"has parent {PARENT} with a body malformed: version: version must be exactly 1",
        ParentWorld(block_body("version = 2\n")),
        forge_requests=3,
    ),
    "parent-that-is-no-container": refused_with_parent(
        WORK_ITEM_BODY,
        NOT_A_CONTAINER.format("task"),
        ParentWorld(complete_contract("keiner"), kind=body.ItemKind.TASK),
        forge_requests=3,
    ),
    "parent-of-unknown-kind": refused_with_parent(
        WORK_ITEM_BODY,
        NOT_A_CONTAINER.format("unknown"),
        ParentWorld(complete_contract("keiner"), kind=None),
        forge_requests=3,
    ),
    "parent-defect-before-the-closing-reference": refused_with_parent(
        CLOSES_PARENT_ONLY,
        NOT_A_CONTAINER.format("task"),
        ParentWorld(complete_contract("keiner"), kind=body.ItemKind.TASK),
        forge_requests=3,
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(PARENT_ACCEPTANCES))
def test_a_landing_is_accepted_when_its_parent_stays_open_or_closes_with_it(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-21, LAND-22, LAND-92, LAND-93, LAND-25, LAND-28, LAND-86, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(PARENT_CLOSING_REFUSALS))
def test_a_landing_that_contradicts_what_its_parent_still_holds_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-18, LAND-19, LAND-21, LAND-24, LAND-79, LAND-92, LAND-93, LAND-86, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(PARENT_REFUSALS))
def test_a_landing_whose_parent_cannot_be_read_or_holds_no_children_is_refused(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-18, LAND-26, LAND-27, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(DEPENDABOT_ROWS))
def test_a_dependabot_pull_request_without_a_line_is_judged_as_deps(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-91, LAND-06, LAND-11, LAND-70, LAND-71, CHECK-01"""
    check_pull_request(case, flags)
