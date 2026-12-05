"""`aco land` and the list of code built ahead of its caller."""

from pathlib import Path

import pytest
from cli_fixtures import run_cli
from github_fixtures import FakeForge, landed_world, lane_landing_world
from landing_refusals import refusal_observations

from aco import ahead_of_caller, protocol

pytestmark = pytest.mark.integration


MALFORMED_LIST = "[[cod]]\n"
REFUSAL = (
    f"pull request #12 leaves {ahead_of_caller.LIST_PATH} malformed: "
    f"{ahead_of_caller.LIST_PATH} has the unknown top-level key 'cod'"
)


def malformed_at_head(client: FakeForge, _head: str) -> None:
    client.head_list = MALFORMED_LIST


def test_a_pull_request_leaving_the_list_malformed_is_refused_before_the_merge(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LAND-94, LANDCMD-09"""
    world = lane_landing_world(
        github_clone,
        bare_remote,
        monkeypatch,
        identity=protocol.IssueIdentity(72),
        branch="codex/issue-72-claims",
        body="Work-Item: #72\n\nCloses #72",
        methods=None,
        scope=(ahead_of_caller.LIST_PATH,),
        arrange=malformed_at_head,
    )
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", world.head], capsys)

    observed, expected = refusal_observations(world, result, REFUSAL)
    assert observed == expected


def test_a_pull_request_not_changing_the_list_lands_whatever_the_head_holds(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LAND-94, LANDCMD-09"""
    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=malformed_at_head)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", landed.landing.head], capsys)

    assert (result.status, landed.landing.forge.landings[12].merged) == (0, True)
