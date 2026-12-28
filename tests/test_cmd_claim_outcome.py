"""What a claim `aco start` makes leaves behind, on real temporary git worktrees and the real
state ref: a lane opened by start and released again. The forge is the only fake."""

from pathlib import Path

import pytest
from board_fixtures import REPOSITORY
from claim_worktrees import LANE_MODE_BRANCH, StandIn, make_stand_in, standing_claims
from cli_fixtures import set_agent_identity_env

from aco import cli as issue_claim
from aco import protocol

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py", "docs/guide.md", "tests/c.py", "scripts/d.py")


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def test_a_lane_claim_and_its_release_never_name_an_issue_number(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn
) -> None:
    """Spec: REL-03."""
    standpoint = stand_in(at_main=True)
    set_agent_identity_env(monkeypatch, {"ACO_AGENT": "Codex Sol"})

    claimed = issue_claim.main(
        ["--repo", REPOSITORY, "start", "--branch", LANE_MODE_BRANCH, "--scope", "docs/guide.md"]
    )
    [live] = standing_claims(standpoint)
    released = issue_claim.main(
        ["--repo", REPOSITORY, "release", "--branch", LANE_MODE_BRANCH, "--abandoned", "stopped"]
    )

    assert (claimed, live.identity, live.branch, live.scope) == (
        0,
        protocol.LaneIdentity(),
        LANE_MODE_BRANCH,
        ("docs/guide.md",),
    )
    assert released == 0
    assert not standing_claims(standpoint)
