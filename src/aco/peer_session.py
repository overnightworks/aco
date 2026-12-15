"""The peer address of this session (`docs/specs/peer.spec.md`, PEER-02 to PEER-04): the one rule
that names both the mailbox a session reads and the sender of the messages it writes, and where
that mailbox lives on this machine."""

import os
from collections.abc import Callable
from pathlib import Path

from . import agent_identity, checkout, peer_mailbox, protocol, repositories


class NoAddressError(protocol.ClaimError):
    """The session names no address."""

    def __init__(self) -> None:
        super().__init__(
            f"this session has no peer address: set {agent_identity.ACO_AGENT_ENV} "
            "to your head's name"
        )


class NotAnAddressError(protocol.ClaimError):
    """`ACO_AGENT` names the session, but not in the shape of an address."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"{agent_identity.ACO_AGENT_ENV} {name} is no peer address: "
            f"use {peer_mailbox.AGENT_NAME_RULE}"
        )


def session_mailbox(address: str) -> Path:
    """The mailbox of `address` on this machine, under aco's state directory."""
    return peer_mailbox.mailbox_directory(
        repositories.state_directory(os.environ, Path.home()), address
    )


def session_address(discover: Callable[[], repositories.Discovery]) -> str:
    """A set `ACO_AGENT` is the address. Otherwise a Claude or Grok session in a main checkout
    under aco's root takes that checkout's `owner/name`; the scan `discover` makes is read only
    then. Any other session has none."""
    configured = agent_identity.configured_agent()
    if configured is not None:
        if not peer_mailbox.is_agent_name(configured):
            raise NotAnAddressError(configured)
        return configured
    if agent_identity.session_agent() is None:
        raise NoAddressError
    holding = repositories.repository_holding(discover(), Path.cwd())
    if holding is None or not _stands_in_checkout_itself(holding):
        raise NoAddressError
    return holding.label


def _stands_in_checkout_itself(repository: repositories.Repository) -> bool:
    """Whether the working directory belongs to the checkout itself, not to a worktree nested
    below it nor to a git directory."""
    try:
        resolved = checkout.resolve_path_checkout(Path.cwd())
    except checkout.InsideGitDirectoryError:
        return False
    return resolved is not None and resolved.toplevel.resolve() == repository.directory.resolve()


def watched_address(discover: Callable[[], repositories.Discovery]) -> str | None:
    """The address a wait that merely watches takes: `None` for a session with no address or no
    config file, whose waiting is the board's alone; every other failure is raised."""
    try:
        return session_address(discover)
    except NoAddressError:
        return None
    except repositories.MissingRootConfigError:
        return None
