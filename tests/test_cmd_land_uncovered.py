"""`aco land` of a pull request that changes a path its claim does not cover or that another live
claim holds: the notes before the merge and the count the release records."""

from pathlib import Path

import pytest
from cli_fixtures import real_git, run_cli
from github_fixtures import FakeForge, lane_landing_world
from landing_world_parts import landing_listing
from store_fixtures import claim_intent, lane_trailers, publish_claims_from_a_second_clone

from aco import protocol, store
from aco.board_config import MergeMethod

pytestmark = pytest.mark.integration


UNCOVERED = "uncovered: feature.txt"
OVERLAPS = "overlaps issue #55 on feature.txt"


def listing_the_lane_feature(client: FakeForge, head: str) -> None:
    client.changes_by_number[12] = landing_listing(head, "feature.txt")


def publish_bobs_claim(clone: Path, remote: Path) -> None:
    """Bob's claim on issue 55 over `feature.txt`, beside the lane's own."""
    peer = claim_intent(
        identity=protocol.IssueIdentity(55),
        agent="Bob",
        branch="bob/issue-55",
        scope=("feature.txt",),
        claim_id="peer",
        operation_id="op-peer",
    )
    publish_claims_from_a_second_clone(clone, remote, (peer,))


def test_a_landing_notes_its_uncovered_path_and_the_claim_it_meets_before_it_merges(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-102, LAND-87, LAND-98, LANREC-112"""
    world = lane_landing_world(
        github_clone,
        bare_remote,
        monkeypatch,
        identity=protocol.IssueIdentity(72),
        branch="codex/issue-72-claims",
        body="Work-Item: #72\n\nCloses #72",
        methods=None,
        scope=("README.md",),
        arrange=listing_the_lane_feature,
    )
    publish_bobs_claim(github_clone, bare_remote)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", world.head], capsys)

    lines = result.stdout.splitlines()
    assert (result.status, lines[:2], lines[2].startswith("RELEASED issue #72: ")) == (
        0,
        [UNCOVERED, OVERLAPS],
        True,
    )
    assert world.forge.landings[12].merged
    assert "lane_uncovered: 1" in lane_trailers(bare_remote)
    assert "rescope" not in real_git(bare_remote, "log", "--format=%s", store.STATE_REF).stdout


def test_a_landing_resumed_after_the_merge_prints_no_notes_and_its_release_still_counts(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-102, LANDCMD-18"""
    world = lane_landing_world(
        github_clone,
        bare_remote,
        monkeypatch,
        identity=protocol.IssueIdentity(72),
        branch="codex/issue-72-claims",
        body="Work-Item: #72\n\nCloses #72",
        methods=None,
        scope=("README.md",),
        arrange=listing_the_lane_feature,
    )
    world.forge.merge_landing(
        12,
        head_sha=world.head,
        method=MergeMethod.MERGE,
        title="feat: land the lane (#12)",
        body="Work-Item: #72",
    )
    capsys.readouterr()

    resumed = run_cli(["land", "12", "--head", world.head], capsys)

    assert (resumed.status, UNCOVERED in resumed.stdout) == (0, False)
    assert resumed.stdout.startswith("RELEASED issue #72: ")
    assert "lane_uncovered: 1" in lane_trailers(bare_remote)
