"""Who a claim is made as, on real temporary git worktrees: the role it
records, the agent filled from the documented environment chain, and who may
release it. The forge is the only fake."""

from pathlib import Path

import pytest
from claim_worktrees import (
    ISSUE,
    StandIn,
    claimed_here,
    make_stand_in,
    release,
    serve_item,
    standing_claims,
    start,
    started_worktree,
)
from cli_fixtures import AGENT_IDENTITY_ENV_NAMES, set_agent_identity_env

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/widget.py",)


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def identity_from(monkeypatch: pytest.MonkeyPatch, environ: dict[str, str]) -> None:
    """The environment names exactly `environ` as the agent's identity; the
    scenario's own `ACO_AGENT` is gone."""
    for name in AGENT_IDENTITY_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    set_agent_identity_env(monkeypatch, environ)


def test_every_claim_start_makes_records_the_builder_role(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn
) -> None:
    """Spec: CLAIM-36, CLAIM-05."""
    standpoint = stand_in(at_main=True)
    serve_item(monkeypatch, ("src",))

    status = start(monkeypatch)

    assert (status, claimed_here(standpoint).role) == (0, "builder")


@pytest.mark.parametrize(
    ("environ", "agent"),
    [
        pytest.param({"ACO_AGENT": "Ada"}, "Ada", id="aco-agent"),
        pytest.param(
            {"ACO_AGENT": "", "GROK_SESSION_ID": "sess-1"},
            "Grok sess-1",
            id="an-empty-aco-agent-falls-through-to-grok",
        ),
        pytest.param(
            {"GROK_SESSION_ID": "sess-1", "CLAUDE_CODE_SESSION_ID": "sess-2"},
            "Grok sess-1",
            id="grok-beats-claude",
        ),
        pytest.param({"CLAUDE_CODE_SESSION_ID": "sess-2"}, "Claude sess-2", id="claude-session"),
        pytest.param(
            {"ACO_AGENT": "", "GROK_SESSION_ID": "", "CLAUDE_CODE_SESSION_ID": "sess-2"},
            "Claude sess-2",
            id="empty-variables-fall-through-to-claude",
        ),
    ],
)
def test_start_fills_the_agent_from_the_documented_chain(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    environ: dict[str, str],
    agent: str,
) -> None:
    """Spec: CLAIM-05, CLAIM-75."""
    standpoint = stand_in(at_main=True)
    serve_item(monkeypatch, ("src",))
    identity_from(monkeypatch, environ)

    status = start(monkeypatch, agent=None)

    assert (status, claimed_here(standpoint).agent) == (0, agent)


@pytest.mark.parametrize(
    "environ",
    [
        pytest.param({"ACO_AGENT": "Codex Sol"}, id="a-named-agent"),
        pytest.param({"GROK_SESSION_ID": "session-1"}, id="a-filled-session-identity"),
    ],
)
def test_the_session_that_is_the_claiming_agent_releases_its_claim(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    environ: dict[str, str],
) -> None:
    """Spec: CLAIM-38, REL-12."""
    standpoint = stand_in(at_main=True)
    serve_item(monkeypatch, ("src",))
    identity_from(monkeypatch, environ)
    claimed = start(monkeypatch, agent=None)
    monkeypatch.chdir(started_worktree(capsys.readouterr().out))

    released = release()

    assert (claimed, released) == (0, 0)
    assert not standing_claims(standpoint)


def test_another_session_cannot_release_a_claim_and_the_holder_keeps_it(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: CLAIM-38, REL-12."""
    standpoint = stand_in(at_main=True)
    serve_item(monkeypatch, ("src",))
    identity_from(monkeypatch, {"GROK_SESSION_ID": "session-1"})
    assert start(monkeypatch, agent=None) == 0
    monkeypatch.chdir(started_worktree(capsys.readouterr().out))
    identity_from(monkeypatch, {"CLAUDE_CODE_SESSION_ID": "session-2"})

    status = release()

    assert status == 2
    assert capsys.readouterr().err == (
        "ERROR: only the original claimant may release; take the claim over with "
        f"`aco handover {ISSUE} --from 'Grok session-1' --reason <text>` "
        "(holder='Grok session-1 (builder)', this session='Claude session-2 (builder)')\n"
    )
    assert claimed_here(standpoint).agent == "Grok session-1"
