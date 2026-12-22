"""The URL of the board the configuration names; `board_address` builds its form."""

import os
from pathlib import Path

from . import protocol, repositories
from .board_address import CardLink, StepLink, board_url
from .board_token import (
    MalformedTokenFileError,
    MissingTokenFileError,
    UnreadableTokenFileError,
    existing_board_token,
    token_path,
)


def configured_board_url(selection: CardLink | StepLink | None = None) -> str:
    """The URL of the board the configuration names: the port from `board_port`
    and the token from the token file, which a board start wrote. Refused by
    name when either is missing."""
    environment, home = os.environ, Path.home()
    config = repositories.config_path(environment, home)
    port = repositories.configured_board_port(config)
    if port is None:
        raise protocol.ClaimError(f"board_port is not set in {config}")
    try:
        token = existing_board_token(token_path(environment, home))
    except (MalformedTokenFileError, MissingTokenFileError, UnreadableTokenFileError) as error:
        raise protocol.ClaimError(str(error)) from error
    return board_url(port, token, selection)


def configured_board_url_or_none(selection: CardLink | StepLink | None = None) -> str | None:
    """`configured_board_url`, or `None` where the configuration cannot give one."""
    try:
        return configured_board_url(selection)
    except protocol.ClaimError:
        return None
