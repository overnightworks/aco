"""Who the agent is and how `start` names its branch: the identity environment
names, the session identity and role, the branch prefix and the slug rules."""

import os
import re

from .protocol import (
    AGENT_MAX_LENGTH,
    ClaimError,
    has_line_control,
    is_safe_branch_name,
    outbound_text,
)

ACO_AGENT_ENV = "ACO_AGENT"
GROK_SESSION_ID_ENV = "GROK_SESSION_ID"
CLAUDE_CODE_SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
ROLE_ENV = "ACO_ROLE"
ASKED_BY_MINIMUM_LENGTH = 1
ASKED_BY_MAXIMUM_LENGTH = 512
# `session_agent`'s own order, for the sentences built from it: `claim`'s and
# `start`'s identity refusals and `--agent`'s help.
IDENTITY_ENVIRONMENT_ORDER = (
    f"{ACO_AGENT_ENV}, {GROK_SESSION_ID_ENV}, or {CLAUDE_CODE_SESSION_ID_ENV}"
)


def resolved_agent(explicit: str | None) -> str:
    if explicit is not None:
        return outbound_text(explicit, "agent", maximum=AGENT_MAX_LENGTH)
    agent = session_agent()
    if agent is None:
        raise ClaimError(
            f"agent identity is required: pass --agent or set {IDENTITY_ENVIRONMENT_ORDER}"
        )
    return agent


def configured_agent() -> str | None:
    """The name `ACO_AGENT` gives this session, or `None` when it is unset or empty."""
    configured = os.environ.get(ACO_AGENT_ENV)
    if configured:
        return outbound_text(configured, "agent", maximum=AGENT_MAX_LENGTH)
    return None


def session_agent() -> str | None:
    """This session's own agent identity from its environment, or `None`
    when it names none -- each caller says how to supply one, since only
    the CLI commands have an `--agent` flag."""
    configured = configured_agent()
    if configured is not None:
        return configured
    grok_session = os.environ.get(GROK_SESSION_ID_ENV)
    if grok_session:
        return outbound_text(f"Grok {grok_session}", "agent", maximum=AGENT_MAX_LENGTH)
    claude_session = os.environ.get(CLAUDE_CODE_SESSION_ID_ENV)
    if claude_session:
        return outbound_text(f"Claude {claude_session}", "agent", maximum=AGENT_MAX_LENGTH)
    return None


def asked_by_defect(value: object) -> str | None:
    """Why `value` is no `asked_by`, the opaque one-line role name of an option line or a
    step table that asked, unpadded and of at most `ASKED_BY_MAXIMUM_LENGTH` characters;
    `None` when it is one."""
    if (
        isinstance(value, str)
        and not has_line_control(value)
        and value == value.strip()
        and ASKED_BY_MINIMUM_LENGTH <= len(value) <= ASKED_BY_MAXIMUM_LENGTH
    ):
        return None
    return f"must be one unpadded non-empty line of at most {ASKED_BY_MAXIMUM_LENGTH} characters"


def session_role() -> str | None:
    """The role this session's starter named in its environment as `ACO_ROLE`: `None` when it
    names none (unset or empty), never a default. Raises `protocol.ClaimError` naming the
    variable when it holds no valid role."""
    role = os.environ.get(ROLE_ENV)
    if not role:
        return None
    reason = asked_by_defect(role)
    if reason is not None:
        raise ClaimError(f"{ROLE_ENV} {reason}")
    return role


# One owner for `start`'s own path/branch naming scheme: the same shape
# `ISOLATED_WORKTREE_RECIPE` spells out by hand.
_SLUG_MAX_LENGTH = 40
_SLUG_COLLAPSE_PATTERN = re.compile(r"[^a-z0-9]+")


def slug_from_title(title: str) -> str:
    """`start`'s own worktree/branch slug, derived from an item's title when
    `--slug` is not given: lowercased, every run of characters
    outside `[a-z0-9]` collapsed to one hyphen, at most 40 characters, with
    no leading or trailing hyphen. Refuses when nothing usable survives (a
    title that is empty or pure punctuation), rather than emitting a
    trailing-bare `issue-<n>-` path silently."""
    collapsed = _SLUG_COLLAPSE_PATTERN.sub("-", title.strip().lower()).strip("-")
    slug = collapsed[:_SLUG_MAX_LENGTH].rstrip("-")
    if not slug:
        raise ClaimError("no usable slug in this item's title: pass --slug explicitly")
    return slug


# The shape `slug_from_title` always produces:
# an explicit `--slug` value is held to the identical rule rather than used
# verbatim, since it lands unescaped in a worktree path and a branch name.
SLUG_SHAPE_RULE = (
    "lowercase letters, digits, and single '-' separators only, at most 40 characters, "
    "never leading or trailing '-'"
)
_SLUG_SHAPE_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def validate_slug(slug: str, *, subject: str = "--slug") -> str:
    """`slug`, refused by name when it does not match the shape
    `slug_from_title` always produces: a given slug is never sanitized the
    way a derived one is, so uppercase letters, punctuation, or a
    leading/trailing/doubled `-` never reach a worktree path or branch name.
    `subject` names where the slug came from."""
    if len(slug) > _SLUG_MAX_LENGTH or _SLUG_SHAPE_PATTERN.fullmatch(slug) is None:
        raise ClaimError(f"{subject} must be {SLUG_SHAPE_RULE}")
    return slug


def required_session_agent() -> str:
    """This session's own identity, refused when none resolves: a worktree,
    branch or claim needs a real name, never a guess (START-03)."""
    agent = session_agent()
    if agent is None:
        raise ClaimError(f"branch prefix is required: set {IDENTITY_ENVIRONMENT_ORDER}")
    return agent


def branch_prefix_for_identity() -> str:
    """`start`'s own branch prefix: the identity's first word, lowercased
    (`"Claude head (coordinator)"` -> `"claude"`, `"Grok <id>"` -> `"grok"`)."""
    return required_session_agent().split()[0].lower()


def refuse_unsafe_start_branch(branch: str, *, prefix: str) -> None:
    """Refuse `start`'s own built branch name before any git write (an unsafe `ACO_AGENT` first
    word would reach `git
    worktree add` before the claim machinery validated the resulting
    branch, so an invalid name could leave an orphan worktree and branch
    behind). `slug_from_title`/`validate_slug` already bind the slug's own
    shape and `number` is always an int, so the one unsanitized ingredient
    left in `branch` is `prefix` -- the identity word this names as the
    refusal's cause.
    """
    if not is_safe_branch_name(branch):
        raise ClaimError(
            f"agent identity {prefix!r} is not usable in a branch name: "
            f"{branch!r} is not a safe Git ref"
        )
