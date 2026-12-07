"""The branch and worktree names `start` derives and refuses, against `agent_identity`."""

import pytest

from aco import agent_identity
from aco.protocol import ClaimError


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        pytest.param("  Fix the Login Bug!! ", "fix-the-login-bug", id="punctuation-collapses"),
        pytest.param("Add __init__.py", "add-init-py", id="underscores-and-dots-collapse"),
    ],
)
def test_slug_from_title_lowercases_and_collapses_punctuation(title: str, slug: str) -> None:
    assert agent_identity.slug_from_title(title) == slug


def test_slug_from_title_truncates_to_forty_characters_with_no_trailing_hyphen() -> None:
    title = "a" * 45 + " tail words that overflow the forty character limit"

    assert agent_identity.slug_from_title(title) == "a" * 40


def test_slug_from_title_refuses_when_nothing_survives() -> None:
    """START-02: a title with no usable slug refuses."""
    with pytest.raises(ClaimError, match="no usable slug"):
        agent_identity.slug_from_title("!!! ??? ...")


def test_validate_slug_accepts_a_value_matching_the_derived_shape() -> None:
    assert agent_identity.validate_slug("fresh-slug-42") == "fresh-slug-42"


@pytest.mark.parametrize(
    "slug",
    [
        pytest.param("Fresh-Slug", id="uppercase"),
        pytest.param("-fresh-slug", id="leading-hyphen"),
        pytest.param("fresh-slug-", id="trailing-hyphen"),
        pytest.param("fresh--slug", id="doubled-hyphen"),
        pytest.param("a" * 41, id="too-long"),
        pytest.param("", id="empty"),
    ],
)
def test_validate_slug_refuses_a_value_the_derived_rule_would_never_produce(slug: str) -> None:
    """START-12: an explicit slug off the derived shape refuses."""
    with pytest.raises(ClaimError, match="--slug must be"):
        agent_identity.validate_slug(slug)


@pytest.mark.parametrize(
    ("environ", "prefix"),
    [
        pytest.param(
            {"ACO_AGENT": "Claude head (coordinator)"}, "claude", id="aco-agent-first-word"
        ),
        pytest.param({"GROK_SESSION_ID": "sess-1"}, "grok", id="grok-session"),
        pytest.param({"CLAUDE_CODE_SESSION_ID": "sess-1"}, "claude", id="claude-session"),
        pytest.param(
            {"ACO_AGENT": "Grok", "CLAUDE_CODE_SESSION_ID": "sess-1"},
            "grok",
            id="aco-agent-wins-over-a-session-id",
        ),
    ],
)
def test_branch_prefix_for_identity_reads_the_same_precedence_as_resolved_agent(
    monkeypatch: pytest.MonkeyPatch, environ: dict[str, str], prefix: str
) -> None:
    for name, value in environ.items():
        monkeypatch.setenv(name, value)

    assert agent_identity.branch_prefix_for_identity() == prefix


@pytest.mark.parametrize(
    ("environ", "refusal"),
    [
        pytest.param({}, "branch prefix is required", id="no-identity-signal"),
        pytest.param(
            {"ACO_AGENT": " Ada "},
            "agent must be one bounded non-empty line",
            id="aco-agent-with-surrounding-space",
        ),
    ],
)
def test_branch_prefix_for_identity_refuses_an_identity_claim_would_refuse(
    monkeypatch: pytest.MonkeyPatch, environ: dict[str, str], refusal: str
) -> None:
    """START-03: `start` refuses as `claim` would, with its sentence, before any worktree exists."""
    for name, value in environ.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(ClaimError, match=refusal):
        agent_identity.branch_prefix_for_identity()


def test_refuse_unsafe_start_branch_names_the_identity_word() -> None:
    """START-14: an unsafe branch prefix refuses naming the identity."""
    with pytest.raises(ClaimError, match="agent identity '-bad' is not usable"):
        agent_identity.refuse_unsafe_start_branch("-bad/issue-1-widget", prefix="-bad")


def test_refuse_unsafe_start_branch_accepts_a_safe_branch() -> None:
    agent_identity.refuse_unsafe_start_branch("codex/issue-1-widget", prefix="codex")


def test_refuse_unsafe_start_branch_refuses_an_overlong_identity_prefix() -> None:
    """START-14: an overlong prefix refuses before any git write, by the claim's length bound."""
    prefix = "a" * 300
    branch = f"{prefix}/issue-1-widget"

    with pytest.raises(ClaimError, match=f"agent identity {prefix!r} is not usable"):
        agent_identity.refuse_unsafe_start_branch(branch, prefix=prefix)
