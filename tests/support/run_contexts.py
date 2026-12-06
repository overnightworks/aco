"""`RunContext`s for tests whose command reaches neither a ruling search nor a board probe."""

from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from board_fixtures import NoBoardProbe

from aco import forge
from aco.session import ForgeBuilder, ForgeReach, RunContext, utc_today


class _NoRulingSearch:
    def read_hits(self, query: str) -> forge.RulingHits:
        raise AssertionError(f"this test searches no rulings, yet {query!r} was searched")


def searchless(
    repo: forge.RepositoryId | None,
    *,
    build_forge: ForgeBuilder,
    directory: Path | None = None,
    today: Callable[[], date] = utc_today,
) -> RunContext:
    """A `RunContext` whose test never searches rulings and never probes the board: either fails
    the test."""
    reach = ForgeReach(build_forge, _NoRulingSearch(), NoBoardProbe())
    return RunContext(repo, reach, directory=directory, today=today)


def forge_never_built(_context: RunContext) -> forge.ForgeReader:
    """A `build_forge` for a context whose command must never reach the forge."""
    pytest.fail("the forge must not be built")


def run_context_over(client: forge.ForgeReader) -> RunContext:
    """A cwd-rooted `RunContext` whose forge is `client`: a test driving a
    helper that takes a context reads the same toplevel and tracked
    `board.toml` a command would, with its own fake forge behind them."""
    return searchless(None, build_forge=lambda _context: client)
