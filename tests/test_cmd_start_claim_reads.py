"""What the claim `aco start` makes reads of the repository and of the state ref, counted on a
real checkout and the real state ref. The forge is the only fake."""

from pathlib import Path

import pytest
from board_fixtures import complete_contract
from claim_worktrees import StandIn, Standing, make_stand_in, serve_body, serve_item, start
from cli_fixtures import count_context_reads

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py",)
COMMA_REFUSAL_OPENING = "ERROR: 'a,b' matches no versioned file; "


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def test_a_start_beside_a_touched_peer_reads_the_same_as_one_beside_none(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn
) -> None:
    """Spec: CAS-53, CAS-55, CLAIM-78. Reading a peer branch's touched paths asks git
    only; it resolves no toplevel or configuration again, and the state ref is read for the
    holder and once more after the trunk fetch, as beside no peer."""
    peer = Standing(
        ("src/widget.py",), issue=55, branch="bob/issue-55", agent="Bob", commits=("README.md",)
    )
    standpoint = stand_in(at_main=True, standing=(peer,))
    serve_item(monkeypatch, TRUNK_FILES)
    reads = count_context_reads(monkeypatch)

    status = start(monkeypatch, scope=TRUNK_FILES)

    toplevels, configurations, states = reads.drain()
    assert (status, toplevels, configurations, states[standpoint.directory]) == (
        0,
        {None: 1, standpoint.directory: 1},
        {standpoint.directory: 1},
        2,
    )


def test_a_start_refused_for_a_comma_scope_matching_nothing_adds_no_state_ref_read(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CAS-53, CLAIM-18. The comma guard lists the checkout's versioned
    files; it refuses after the one state-ref read the holder lookup made, and
    reads the state ref no second time."""
    standpoint = stand_in(at_main=True)
    serve_body(monkeypatch, complete_contract("Build it."))
    reads = count_context_reads(monkeypatch)

    status = start(monkeypatch, scope=("a,b",))

    refusal = capsys.readouterr().err
    toplevels, configurations, states = reads.drain()
    assert (status, refusal.startswith(COMMA_REFUSAL_OPENING)) == (2, True)
    assert (toplevels, configurations, states) == (
        {None: 1, standpoint.directory: 1},
        {standpoint.directory: 1},
        {standpoint.directory: 1},
    )
