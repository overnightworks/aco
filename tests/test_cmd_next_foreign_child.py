"""`aco next` reads a container whose sub-issues include one from another
repository and never offers that child (BOARD-60)."""

import pytest
from board_fixtures import board_issue, complete_contract, container_with_children
from cli_fixtures import freeze_cli_now, run_cli
from github_fixtures import FakeForge, serve_forge

from aco import forge_records

pytestmark = pytest.mark.integration


CONTAINER = 243
LOCAL_CHILD = 244
FOREIGN_REPOSITORY = "other/repo"
FOREIGN_NUMBER = 954
FOREIGN_LABEL = f"{FOREIGN_REPOSITORY}#{FOREIGN_NUMBER}"
FOREIGN_CHILD = forge_records.IssueReference(FOREIGN_REPOSITORY, FOREIGN_NUMBER)


@pytest.mark.usefixtures("github_world")
def test_next_offers_the_local_child_of_a_container_that_also_has_a_foreign_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BOARD-60"""
    container, children = container_with_children(
        CONTAINER,
        closed=1,
        open_children=(LOCAL_CHILD,),
        foreign_open=(FOREIGN_CHILD,),
        body=complete_contract("Cut the next slice."),
    )
    local_child = board_issue(LOCAL_CHILD, "Local child", complete_contract("Ship it."))
    freeze_cli_now(monkeypatch)
    forge = FakeForge(board_issues=(container, local_child), children={CONTAINER: children})
    serve_forge(monkeypatch, forge)

    result = run_cli(["next"], capsys)

    assert (
        result.status,
        f"#{LOCAL_CHILD}" in result.stdout,
        str(FOREIGN_NUMBER) in result.stdout,
    ) == (
        0,
        True,
        False,
    )


@pytest.mark.usefixtures("github_world")
def test_next_reads_a_container_whose_only_open_child_is_foreign_as_waiting_on_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-60"""
    container, children = container_with_children(
        CONTAINER, closed=1, foreign_open=(FOREIGN_CHILD,), body=complete_contract("Wait.")
    )
    freeze_cli_now(monkeypatch)
    forge = FakeForge(board_issues=(container,), children={CONTAINER: children})
    serve_forge(monkeypatch, forge)

    result = run_cli(["next"], capsys)

    waiting_line = f"#{CONTAINER}: container; waiting on {FOREIGN_LABEL}"
    assert (result.status, waiting_line in result.stdout.splitlines()) == (3, True)
