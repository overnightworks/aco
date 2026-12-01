"""The decision board's shared arrangement: the real aco library over each
checkout's own forge, board checkouts, and the real board server serving one
of them."""

import io
from collections.abc import Iterator
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from typing import Any, cast

import board_forge
import pytest
from aco_board_fixtures import (
    BoardClient,
    Lister,
    LoggedLines,
    RecordedPort,
    board_checkout,
    decision_port,
    serving,
)
from board_forge import BoardForge
from logline.testing import configured

from aco import session
from aco.board.aco_source import AcoSource

_REAL_RUN_CONTEXT = session.run_context
"""Taken before `board_forge_seam` replaces it with the test forge."""


@pytest.fixture(autouse=True)
def board_forge_seam(monkeypatch: pytest.MonkeyPatch, isolated_global_git_config: Path) -> Path:
    """Every context aco builds in this process -- the board's own and `aco
    serve`'s -- reaches the forge of its checkout; aco's own git reads the
    empty global configuration it returns."""
    monkeypatch.setattr(session, "run_context", board_forge.run_context)
    return isolated_global_git_config


@pytest.fixture
def real_run_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """The context aco's own builder makes replaces the forge seam, for a test over a real
    state-ref checkout with no forge."""
    monkeypatch.setattr(session, "run_context", _REAL_RUN_CONTEXT)


@pytest.fixture
def logged() -> Iterator[LoggedLines]:
    """logline configured as the board's service for the length of the test,
    writing to a stream of its own: pytest's capture handlers would take every
    record otherwise, and a capture fixture's stream is replaced between the
    setup and the call of a test."""
    standard_output = io.StringIO()
    with ExitStack() as scope:
        with redirect_stdout(standard_output):
            scope.enter_context(configured("aco-board"))
        yield LoggedLines(standard_output)


@pytest.fixture
def repository(tmp_path: Path) -> BoardForge:
    return board_checkout(tmp_path / "repository")


@pytest.fixture
def port(repository: BoardForge) -> RecordedPort:
    """The board's port over `repository`, every call to it recorded."""
    return decision_port(repository)


@pytest.fixture
def board(port: RecordedPort, logged: LoggedLines) -> Iterator[BoardClient]:
    """The real board server over `port`; its request lines go to `logged`, never to a
    test's captured output."""
    with serving(port) as client:
        yield client


@pytest.fixture
def listed_items() -> Lister:
    """The one listing reader: the items a board lists for one of its repos."""

    def read(board: BoardClient, repo: str | None = None) -> list[dict[str, Any]]:
        response = board.get_board_json()
        assert response.status == 200
        repos = cast(list[dict[str, Any]], response.json()["repos"])
        [shown] = [entry for entry in repos if entry["name"] == (repo or board.repo)]
        assert shown["error"] is None
        return cast(list[dict[str, Any]], shown["items"])

    return read


@pytest.fixture
def two_repositories(tmp_path: Path) -> tuple[BoardForge, BoardForge]:
    """Two labelled board checkouts, `a` and `b`."""
    return board_checkout(tmp_path / "a"), board_checkout(tmp_path / "b")


@pytest.fixture
def state_ref_board(
    checkout: object, worktree: Path, real_run_context: None, logged: LoggedLines
) -> Iterator[BoardClient]:
    """The real board server over the state-ref `checkout` a test module seeds, read by aco's
    real context builder; its request lines go to `logged`."""
    with serving(AcoSource(directory=worktree)) as client:
        yield client
