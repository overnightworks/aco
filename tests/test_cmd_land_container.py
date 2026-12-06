"""`aco land` refuses a pull request whose work item is a container, before any claim check."""

from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from cli_fixtures import run_cli
from github_fixtures import (
    MERGE_COMMIT_SHA,
    WORK_ITEM_ISSUE,
    FakeForge,
    assert_github_world,
    landing_pull_request,
    landing_readiness,
    landing_world,
    serve_forge,
)
from landing_refusals import refusal_observations
from store_fixtures import publish_claims_from_a_second_clone

from aco import body, forge

pytestmark = pytest.mark.integration

CONTAINER_REFUSAL = (
    f"pull request #12 Work-Item {REPOSITORY}#72 is a container; a container lands through "
    "its children: declare the child item this change lands, or cut one with aco cut 72"
)


def test_a_container_work_item_refuses_the_landing_though_no_claim_exists(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LAND-101, LANDCMD-09"""
    monkeypatch.setenv("LC_ALL", "C")
    assert_github_world(github_clone, bare_remote)
    seeded = publish_claims_from_a_second_clone(github_clone, bare_remote, ())
    client = serve_forge(
        monkeypatch,
        FakeForge(
            landings={12: landing_pull_request(body="Work-Item: #72\n\nCloses #72")},
            readiness_by_number={12: landing_readiness()},
            issue_references={
                WORK_ITEM_ISSUE: forge.ItemReference(
                    forge.ItemState.OPEN, "", "", False, kind=body.ItemKind.CONTAINER
                )
            },
        ),
    )
    world = landing_world(github_clone, bare_remote, client, remote_tip=seeded.tip)

    result = run_cli(["land", "12", "--head", MERGE_COMMIT_SHA], capsys)

    observed, expected = refusal_observations(world, result, CONTAINER_REFUSAL)
    assert observed == expected
