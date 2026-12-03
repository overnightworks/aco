"""`aco check <pr>` beside the live claims its paths meet: the overlap note and the warnings an
unread branch or trunk leaves, in the real GitHub world."""

from pathlib import Path

import pytest
from check_pull_request_fixtures import (
    WORK_ITEM,
    Flags,
    PullRequestCase,
    PullRequestCheck,
    PullRequestWorld,
    declares,
    item_world,
    listing_of,
    rendered,
)
from cli_fixtures import real_git, stub_one_git_call
from store_fixtures import claim_intent

from aco import policy, protocol, session

WORK_ITEM_BODY = "Work-Item: #72\n\nCloses #72"
PEER_BRANCH = "bob/issue-55"
TRUNK = "refs/remotes/origin/main"
UNCOVERED_X = "uncovered: docs/x.md"
OVERLAPS_X = "overlaps issue #55 on docs/x.md"


def peer(*scope: str) -> tuple[protocol.ClaimIntent, ...]:
    """Bob's claim on issue 55 over `scope`."""
    return (
        claim_intent(
            identity=protocol.IssueIdentity(55),
            agent="Bob",
            branch=PEER_BRANCH,
            scope=scope,
            claim_id="peer",
            operation_id="op-peer",
        ),
    )


def accepted(*notes: str, world: PullRequestWorld) -> PullRequestCase:
    return declares(WORK_ITEM_BODY, f"Work-Item: {WORK_ITEM}", 5, world, (12,), notes=notes)


MEETINGS = {
    "a-peer-scope-meets-an-uncovered-path": accepted(
        UNCOVERED_X,
        OVERLAPS_X,
        world=item_world(listing_of("README.md", "docs/x.md"), peers=peer("docs/x.md")),
    ),
    "a-peer-meets-a-covered-path-without-an-uncovered-line": accepted(
        "overlaps issue #55 on README.md",
        world=item_world(listing_of("README.md"), peers=peer("README.md")),
    ),
    "a-directory-scope-names-the-deeper-listed-path": accepted(
        UNCOVERED_X, OVERLAPS_X, world=item_world(listing_of("docs/x.md"), peers=peer("docs"))
    ),
    "a-listed-path-with-escape-is-named-escaped": accepted(
        r"uncovered: docs/\x1b[31mx.md",
        r"overlaps issue #55 on docs/\x1b[31mx.md",
        world=item_world(listing_of("docs/\x1b[31mx.md"), peers=peer("docs")),
    ),
}

NO_OVERLAP = {
    "a-peer-meeting-only-an-unchanged-scope-path": accepted(
        world=item_world(
            listing_of("README.md"), scope=("README.md", "docs/x.md"), peers=peer("docs/x.md")
        ),
    ),
    "a-listed-path-only-lane-shared-covers-meets-no-peer": accepted(
        world=item_world(
            listing_of("README.md", ".aco/board.toml"),
            shared=".aco/board.toml",
            peers=peer(".aco/board.toml"),
        ),
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(MEETINGS))
def test_a_pull_request_meeting_another_live_claim_names_it_and_is_accepted(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-98, LAND-77, CLAIM-31, CLAIM-33, CHECK-26, CHECK-01"""
    check_pull_request(case, flags)


@pytest.mark.parametrize(("case", "flags"), rendered(NO_OVERLAP))
def test_a_pull_request_meeting_no_other_live_claim_prints_no_overlap_line(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-98, LAND-99, CHECK-26"""
    check_pull_request(case, flags)


def commit_peer_branch(clone: Path, *committed: str) -> str:
    """Bob's branch, committing `committed`, kept local; its tip."""
    real_git(clone, "checkout", "-q", "-b", PEER_BRANCH)
    for name in committed:
        (clone / name).parent.mkdir(parents=True, exist_ok=True)
        (clone / name).write_text("changed on the branch\n")
    real_git(clone, "add", ".")
    real_git(clone, "commit", "-q", "-m", "branch work")
    tip = real_git(clone, "rev-parse", "HEAD").stdout.strip()
    real_git(clone, "checkout", "-q", "main")
    return tip


def test_a_peer_whose_branch_only_commits_the_path_is_named(
    github_clone: Path, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-98, CLAIM-78"""
    commit_peer_branch(github_clone, "docs/x.md")
    case = accepted(
        UNCOVERED_X,
        OVERLAPS_X,
        world=item_world(listing_of("README.md", "docs/x.md"), peers=peer("src")),
    )

    check_pull_request(case, [])


def test_an_unreadable_peer_branch_warns_before_the_overlap_line_and_the_pull_request_is_accepted(
    github_clone: Path, check_pull_request: PullRequestCheck, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: LAND-100, CLAIM-80"""
    tip = commit_peer_branch(github_clone, "docs/x.md")
    answered = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken",
    )
    warning = (
        "WARNING: issue #55's branch is unread, so it overlaps on its scope alone: fatal: broken"
    )
    case = accepted(
        UNCOVERED_X,
        warning,
        OVERLAPS_X,
        world=item_world(listing_of("README.md", "docs/x.md"), peers=peer("docs/x.md")),
    )

    check_pull_request(case, [])

    assert answered


def test_with_no_other_live_claim_no_branch_is_read_and_no_warning_is_printed(
    github_clone: Path, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-100"""
    real_git(github_clone, "update-ref", "-d", TRUNK)
    case = accepted(world=item_world(listing_of("README.md")))

    check_pull_request(case, [])


def test_the_trunk_configuration_is_read_once_for_the_pull_request_and_its_peers(
    github_clone: Path, check_pull_request: PullRequestCheck, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: LAND-90"""
    commit_peer_branch(github_clone, "docs/y.md")
    reads: list[session.LaneSharedReading] = []

    def counted_read(
        remote: str, toplevel: Path, *, revision: str | None = None
    ) -> session.LaneSharedReading:
        reading = session.trunk_lane_shared_reading(remote, toplevel, revision=revision)
        reads.append(reading)
        return reading

    monkeypatch.setattr(policy, "trunk_lane_shared_reading", counted_read)
    case = accepted(
        "uncovered: docs/x.md, docs/y.md",
        "overlaps issue #55 on docs/y.md",
        world=item_world(listing_of("README.md", "docs/x.md", "docs/y.md"), peers=peer("src")),
    )

    check_pull_request(case, [])

    assert len(reads) == 1
