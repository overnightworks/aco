"""The line naming the standing claims a new scope of `aco start` overlaps, on real temporary git
worktrees. The forge is the only fake."""

from pathlib import Path

import pytest
from claim_worktrees import (
    StandIn,
    Standing,
    claimed_here,
    make_stand_in,
    serve_item,
    start,
)

pytestmark = pytest.mark.integration


TRUNK_FILES = (
    "src/widget.py",
    "src/a.py",
    "docs/b.md",
    "tests/c.py",
    "scripts/d.py",
    "tests/adapters/test_claim_cli.py",
)


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


@pytest.mark.parametrize(
    ("standing", "own_scope", "touches"),
    [
        pytest.param(
            (Standing(("src",), issue=55),),
            ("src/widget.py",),
            "overlaps issue #55 on src/widget.py",
            id="an-overlapping-standing-claim",
        ),
        pytest.param(
            (Standing(("docs",), branch="docs/foo"),),
            ("src",),
            "overlaps no other open claims",
            id="no-overlap",
        ),
        pytest.param(
            (
                Standing(("src",), issue=55),
                Standing(("docs",), branch="docs/foo"),
            ),
            ("src", "docs"),
            "overlaps issue #55 on src, lane docs/foo on docs",
            id="an-issue-claim-and-a-lane-claim",
        ),
        pytest.param(
            (Standing(("src/widget.py",), issue=55),),
            ("src/widget.py",),
            "overlaps issue #55 on src/widget.py",
            id="an-identical-file",
        ),
        pytest.param(
            (Standing(("src",), issue=55),),
            ("src",),
            "overlaps issue #55 on src",
            id="an-identical-directory",
        ),
        pytest.param(
            (Standing(("tests/adapters/test_claim_cli.py",), issue=1400),),
            ("tests",),
            "overlaps issue #1400 on tests/adapters/test_claim_cli.py",
            id="a-directory-meeting-a-single-file-of-a-standing-claim",
        ),
        pytest.param(
            (Standing(("src/a.py", "docs/b.md", "tests/c.py", "scripts/d.py"), issue=55),),
            ("src", "docs", "tests", "scripts"),
            "overlaps issue #55 on docs/b.md, scripts/d.py, src/a.py, and 1 more",
            id="overflow-counts-the-paths-past-the-named-three",
        ),
        pytest.param(
            (
                Standing(("src/a.py",), issue=55),
                Standing(("docs/b.md",), issue=57),
                Standing(("tests/c.py",), branch="docs/foo"),
            ),
            ("src", "docs", "tests"),
            "overlaps issue #55 on src/a.py, issue #57 on docs/b.md, lane docs/foo on tests/c.py",
            id="every-overlapping-claim-separately",
        ),
    ],
)
def test_start_prints_the_standing_claims_its_scope_overlaps(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    standing: tuple[Standing, ...],
    own_scope: tuple[str, ...],
    touches: str,
) -> None:
    standpoint = stand_in(at_main=True, standing=standing)
    serve_item(monkeypatch, own_scope)

    status = start(monkeypatch, scope=own_scope)

    assert status == 0
    cost_lines = [
        line for line in capsys.readouterr().out.splitlines() if " versioned files (" in line
    ]
    assert [line.endswith(f"; {touches}") for line in cost_lines] == [True]
    assert claimed_here(standpoint).scope == tuple(sorted(own_scope))
