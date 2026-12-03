"""`aco land` of a pull request that changes a path its claim does not cover or that another live
claim holds: the notes before the merge and the count the release records."""

import shutil
from pathlib import Path

import pytest
from cli_fixtures import real_git, run_cli
from github_fixtures import FakeForge, lane_landing_world
from landing_world_parts import landing_listing
from store_fixtures import claim_intent, lane_trailers, publish_claims_from_a_second_clone

from aco import protocol, store

UNCOVERED = "uncovered: feature.txt"
OVERLAPS = "overlaps issue #55 on feature.txt"


def listing_the_lane_feature(client: FakeForge, head: str) -> None:
    client.changes_by_number[12] = landing_listing(head, "feature.txt")


def publish_bobs_claim(clone: Path, remote: Path) -> None:
    """Bob's claim on issue 55 over `feature.txt`, beside the lane's own, which the world's
    seeding clone already holds."""
    shutil.rmtree(clone.parent / "seed")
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


def test_a_landing_rerun_after_the_merge_prints_no_notes(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-102"""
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
    capsys.readouterr()
    arguments = ["land", "12", "--head", world.head]
    run_cli(arguments, capsys)

    rerun = run_cli(arguments, capsys)

    assert (rerun.status, rerun.stdout.splitlines()[0]) == (
        0,
        "LANDED pull request #12 already; nothing left to release",
    )
    assert UNCOVERED not in rerun.stdout
