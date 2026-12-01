"""A forge operation that fails on its first call and works on every later one."""

import board_forge
import pytest

from aco import protocol


def fail_once(
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    error: protocol.ClaimError,
    *,
    after_real_call: bool,
) -> None:
    """The first call of `operation` on the forge raises `error`, after the
    real call when `after_real_call`; the next calls are real."""
    real = getattr(board_forge.BoardForge, operation)
    failed: list[bool] = []

    def wrapper(self: board_forge.BoardForge, *args: object, **kwargs: object) -> object:
        if failed:
            return real(self, *args, **kwargs)
        failed.append(True)
        if after_real_call:
            real(self, *args, **kwargs)
        raise error

    monkeypatch.setattr(board_forge.BoardForge, operation, wrapper)
