"""The standard input of an `aco mcp` run, the `tools/call` lines it reads and a run of
`aco mcp` over the board's test forge."""

import io
import json
import os
import sys
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import board_forge
import pytest
from mcp_echoes import said_twice_arguments
from option_cards import ask_card

from aco import cli, forge, session

STEP = "Rotate the deploy key."
CHILD_PROGRAM = (
    "import board_forge, sys; from aco import cli, session; "
    "session.run_context = board_forge.run_context; raise SystemExit(cli.main(['mcp', '--direct']))"
)
"""What a child process runs to serve `aco mcp` over the board's test forge."""

type ContextFactory = Callable[[forge.RepositoryId | None], session.RunContext]
"""What builds a run, as `session.run_context` does."""


class Script:
    """Standard input that hands out its lines one by one and runs each
    callable between two of them, so the world changes while the server waits."""

    def __init__(self, *steps: str | bytes | Callable[[], None]) -> None:
        self._steps = steps

    @property
    def buffer(self) -> Iterator[bytes]:
        for step in self._steps:
            if callable(step):
                step()
            elif isinstance(step, bytes):
                yield step + b"\n"
            else:
                yield step.encode() + b"\n"


def call_line(
    request_id: int, name: str = "read_inbox", arguments: dict[str, object] | None = None
) -> str:
    params: dict[str, object] = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return json.dumps(
        {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": params}
    )


def child_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of a child running `CHILD_PROGRAM`: this test's own, `extra` added,
    with the board's test forge on its import path."""
    support = str(Path(board_forge.__file__).parent)
    path = os.pathsep.join([support, os.environ.get("PYTHONPATH", "")])
    return {**os.environ, "PYTHONPATH": path, **(extra or {})}


def step_line(request_id: int = 1, /, **changes: object) -> str:
    """A `step` call on item 1 of the test forge's repository; a change of `None` leaves
    its argument out."""
    arguments: dict[str, object | None] = {
        "repository": "board-forge/here",
        "step": STEP,
        "item": 1,
        "purpose": "The old key must not outlive the rotation.",
        "paste": "make rotate",
        "expected": "The vault shows a new key.",
        **changes,
    }
    given = {key: value for key, value in arguments.items() if value is not None}
    return call_line(request_id, "step", given)


def result_text(result: dict[str, Any]) -> str:
    """The text of the first content block of a tool result."""
    return result["content"][0]["text"]


def said_twice_line(request_id: int = 1, /, **changes: object) -> str:
    """A `record_said_twice` call on the test forge's repository; a change of `None` leaves
    its argument out."""
    arguments = said_twice_arguments(**{"repository": "board-forge/here", **changes})
    given = {key: value for key, value in arguments.items() if value is not None}
    return call_line(request_id, "record_said_twice", given)


def ask_line(request_id: int, repository: str = "board-forge/here", item: int = 1) -> str:
    card = ask_card(question="Soll der Take danach markiert bleiben?")
    return call_line(request_id, "ask", {"repository": repository, "item": item, **card})


def run_mcp(
    monkeypatch: pytest.MonkeyPatch,
    *steps: str | bytes | Callable[[], None],
    run_context: ContextFactory | None = board_forge.run_context,
) -> tuple[int, list[dict[str, Any]]]:
    """The exit code and every answer line of `cli.main(["mcp", "--direct"])` over the board's
    test forge, over `run_context` when given, or over the real run when it is None,
    reading `steps` as its standard input."""
    replies = io.StringIO()
    with monkeypatch.context() as served:
        if run_context is not None:
            served.setattr(session, "run_context", run_context)
        served.setattr(sys, "stdin", Script(*steps))
        served.setattr(sys, "stdout", replies)
        exit_code = cli.main(["mcp", "--direct"])
    return exit_code, [json.loads(line) for line in replies.getvalue().splitlines()]


def relay_mcp(
    monkeypatch: pytest.MonkeyPatch, *steps: str | bytes | Callable[[], None]
) -> tuple[int, list[dict[str, Any]]]:
    """The exit code and every answer line of `cli.main(["mcp"])`, the process the
    host starts, reading `steps` as its standard input; the fresh processes it
    starts are real."""
    replies = io.StringIO()
    with monkeypatch.context() as served:
        served.setattr(sys, "stdin", Script(*steps))
        served.setattr(sys, "stdout", replies)
        exit_code = cli.main(["mcp"])
    return exit_code, [json.loads(line) for line in replies.getvalue().splitlines()]


def serve_mcp(
    monkeypatch: pytest.MonkeyPatch,
    *steps: str | bytes | Callable[[], None],
    run_context: ContextFactory | None = board_forge.run_context,
) -> list[dict[str, Any]]:
    """The `result` of every answer line `aco mcp` writes for `steps`, which must end with exit
    code 0."""
    exit_code, replies = run_mcp(monkeypatch, *steps, run_context=run_context)
    assert exit_code == 0
    return [reply["result"] for reply in replies]
