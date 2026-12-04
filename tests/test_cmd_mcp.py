"""`aco mcp` (`docs/specs/mcp.spec.md`) as a real child process over pipes, its forge
the board's test forge."""

import io
import json
import os
import select
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import IO, Any, cast

import board_forge
import pytest
from aco_board_fixtures import board_checkout
from board_fixtures import (
    OPERATOR_WAIT,
    complete_contract,
    searchless,
)
from cli_fixtures import run_cli
from discovery_fixtures import BoardUnit, repository_with_card, write_config
from mcp_lines import CHILD_PROGRAM, Script, ask_line, call_line, child_environment, run_mcp
from option_cards import (
    RECORDING_DIGEST,
    ROLLBACK_TEXT,
    ask_card,
    open_option_entry,
    stored_recording,
)

from aco import cli, session

_WAIT_SECONDS = 30
_CARD = {"purpose": "Why.", "paste": "make rotate", "expected": "See that."}


pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")


@dataclass
class _Child:
    process: subprocess.Popen[str]

    @property
    def stdin(self) -> IO[str]:
        return cast("IO[str]", self.process.stdin)

    @property
    def stdout(self) -> IO[str]:
        return cast("IO[str]", self.process.stdout)

    def send(self, message: dict[str, object] | str) -> None:
        self.stdin.write((message if isinstance(message, str) else json.dumps(message)) + "\n")
        self.stdin.flush()

    def receive(self) -> dict[str, Any]:
        ready, _, _ = select.select([self.stdout], [], [], _WAIT_SECONDS)
        assert ready, "the child answered nothing in time"
        return json.loads(self.stdout.readline())

    def ask(
        self, request_id: int, method: str, params: dict[str, object] | None = None
    ) -> dict[str, Any]:
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
        answer = self.receive()
        assert answer["id"] == request_id
        return answer

    def read_inbox(self, request_id: int) -> dict[str, Any]:
        answer = self.ask(request_id, "tools/call", {"name": "read_inbox", "arguments": {}})
        return answer["result"]


@contextmanager
def _started() -> Iterator[_Child]:
    process = subprocess.Popen(  # noqa: S603 - the interpreter running these tests
        [sys.executable, "-c", CHILD_PROGRAM],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=child_environment(),
    )
    child = _Child(process)
    try:
        yield child
    finally:
        process.kill()
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        process.wait(timeout=_WAIT_SECONDS)


def _finish(child: _Child) -> tuple[int, str, str]:
    """End the child by closing its stdin: its exit code, the rest of its
    stdout and its stderr."""
    child.stdin.close()
    rest = child.stdout.read()
    stderr = cast("IO[str]", child.process.stderr).read()
    return child.process.wait(timeout=_WAIT_SECONDS), rest, stderr


def test_a_session_lists_the_tool_and_reads_the_waiting_lines_of_every_repository(
    root: Path,
) -> None:
    """MCP-02, MCP-05, MCP-12, MCP-13."""
    repository_with_card(root / "here", 1, "Here")
    elsewhere = repository_with_card(root / "elsewhere", 2, "Elsewhere")
    ruled = {**open_option_entry(), "ruling": "A", "ruled_on": date(2026, 10, 28), "via": "board"}
    elsewhere.put_item(3, board_forge.item_body(ruled), title="Ruled")
    board_checkout(root / "settled").put_item(4, board_forge.item_body(ruled), title="Settled")

    with _started() as child:
        initialized = child.ask(1, "initialize", {"protocolVersion": "2025-06-18"})
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        child.send("")
        listed = child.ask(2, "tools/list")
        inbox = child.read_inbox(3)
        exit_code, rest, stderr = _finish(child)

    assert initialized["result"]["protocolVersion"] == "2025-06-18"
    assert [tool["name"] for tool in listed["result"]["tools"]] == [
        "read_inbox",
        "ask",
        "record_answer",
        "step",
        "answer_step",
        "record_said_twice",
        "read_startable",
        "read_attempts",
        "read_rulings",
    ]
    assert inbox["isError"] is False
    structured = inbox["structuredContent"]
    assert structured["root"] == str(root)
    assert [
        (entry["repository"], [item["number"] for item in entry["items"]])
        for entry in structured["repositories"]
    ] == [("board-forge/elsewhere", [2]), ("board-forge/here", [1]), ("board-forge/settled", [])]
    assert structured["unreadable"] == []
    assert (exit_code, rest, stderr) == (0, "", "")


def test_a_session_lists_read_startable_read_only_and_reads_every_repository_in_order(
    root: Path,
) -> None:
    repository_with_card(root / "here", 1, "Here")
    repository_with_card(root / "elsewhere", 2, "Elsewhere")

    with _started() as child:
        child.ask(1, "initialize", {"protocolVersion": "2025-06-18"})
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = child.ask(2, "tools/list")
        read_startable = child.ask(3, "tools/call", {"name": "read_startable", "arguments": {}})[
            "result"
        ]
        _finish(child)

    assert next(tool for tool in listed["result"]["tools"] if tool["name"] == "read_startable")[
        "annotations"
    ] == {"readOnlyHint": True}
    assert read_startable["isError"] is False
    assert [
        entry["repository"] for entry in read_startable["structuredContent"]["repositories"]
    ] == [
        "board-forge/elsewhere",
        "board-forge/here",
    ]


def _arrive(root: Path) -> None:
    repository_with_card(root / "arrived", 1, "Arrived")


def test_every_call_scans_afresh_and_a_refusal_is_a_tool_error_the_next_call_recovers_from(
    root: Path, config_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-16, MCP-19."""
    config_text = config_file.read_text(encoding="utf-8")
    config_file.unlink()

    exit_code, answers = run_mcp(
        monkeypatch,
        "",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        call_line(1),
        lambda: write_config(config_file, config_text),
        call_line(2),
        lambda: _arrive(root),
        call_line(3),
    )

    missing, empty, found = (answer["result"] for answer in answers)
    assert (exit_code, missing["isError"]) == (0, True)
    assert str(config_file) in missing["content"][0]["text"]
    assert empty["isError"] is True
    assert str(root) in empty["content"][0]["text"]
    assert [entry["repository"] for entry in found["structuredContent"]["repositories"]] == [
        "board-forge/arrived"
    ]


def _malformed(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, "root = ")
    return f"{config_file} is not valid TOML: "


def _without_root(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, 'directory = "/somewhere"\n')
    return f'{config_file} sets no root = "<absolute path>"'


def _relative_root(config_file: Path, _tmp_path: Path) -> str:
    write_config(config_file, 'root = "repositories"\n')
    return f"{config_file}: root repositories is not an absolute path"


def _root_that_is_no_directory(config_file: Path, tmp_path: Path) -> str:
    missing = tmp_path / "no-such-root"
    write_config(config_file, f'root = "{missing}"\n')
    return f"{config_file}: root {missing} is not a directory"


def _missing(config_file: Path, _tmp_path: Path) -> str:
    return f"{config_file} does not exist"


@pytest.mark.parametrize(
    "arrange",
    [_missing, _malformed, _without_root, _relative_root, _root_that_is_no_directory],
    ids=["missing", "malformed", "no-root", "relative-root", "no-directory"],
)
def test_a_config_file_without_a_usable_root_is_a_tool_error_naming_the_file(
    tmp_path: Path,
    config_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    arrange: Callable[[Path, Path], str],
) -> None:
    """MCP-15."""
    refusal = arrange(config_file, tmp_path)

    _, [answer] = run_mcp(monkeypatch, call_line(1))

    result = answer["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"].startswith(refusal)


def test_a_root_holding_only_unreadable_directories_is_a_tool_error_naming_the_root_and_the_reasons(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-16."""
    (root / "broken" / ".git").mkdir(parents=True)

    _, [answer] = run_mcp(monkeypatch, call_line(1))

    result = answer["result"]
    assert result["isError"] is True
    assert str(root) in result["content"][0]["text"]
    assert str(root / "broken") in result["content"][0]["text"]


@pytest.mark.parametrize(
    "bad_line", [b"\xff\xfe", b"[" * 100_000, b"1" * 5_000], ids=["not-utf-8", "nested", "digits"]
)
def test_a_line_the_parser_cannot_handle_is_answered_and_the_next_request_still_is(
    bad_line: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-04."""
    exit_code, [bad, ping] = run_mcp(
        monkeypatch, bad_line, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    )

    assert (exit_code, bad["id"], bad["error"]["code"], ping["id"]) == (0, None, -32700, 1)


def test_a_repository_whose_read_fails_is_listed_as_unavailable_beside_the_others(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_with_card(root / "good", 1, "Good")
    repository_with_card(root / "broken", 2, "Broken").fail_listing("the forge is down")

    _, [answer] = run_mcp(monkeypatch, call_line(1))

    assert [
        (entry["repository"], entry.get("unavailable"))
        for entry in answer["result"]["structuredContent"]["repositories"]
    ] == [("board-forge/broken", "the forge is down"), ("board-forge/good", None)]


def test_a_step_shows_in_the_inbox_read_and_each_repository_is_listed_once(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-39, MCP-41, MCP-94"""
    here = repository_with_card(root / "here", 1, "Here")
    waiting = complete_contract(
        "Work.", wait={**OPERATOR_WAIT, "operator": "Rotate the key."}, step=_CARD
    )
    here.put_item(2, waiting, title="Key")
    here.put_item(3, complete_contract("Not a step."), title="Plain")
    elsewhere = repository_with_card(root / "elsewhere", 4, "Elsewhere")

    def build_forge(context: session.RunContext) -> board_forge.BoardForge:
        return board_forge.BoardForge(context.toplevel)

    monkeypatch.setattr(
        session,
        "run_context",
        lambda repo: searchless(
            repo, build_forge=build_forge, today=lambda: board_forge.RULING_DAY
        ),
    )
    monkeypatch.setattr(sys, "stdin", Script(call_line(1)))
    replies = io.StringIO()
    monkeypatch.setattr(sys, "stdout", replies)

    exit_code = cli.main(["mcp", "--direct"])

    [answer] = [json.loads(line) for line in replies.getvalue().splitlines()]
    entries = {
        entry["repository"]: entry
        for entry in answer["result"]["structuredContent"]["repositories"]
    }
    assert exit_code == 0
    assert entries["board-forge/here"]["steps"] == [
        {
            **_CARD,
            "paste_kind": "command",
            "number": 2,
            "title": "Key",
            "step": "Rotate the key.",
            "since": cast("date", OPERATOR_WAIT["since"]).isoformat(),
            "url": "https://github.com/board-forge/here/issues/2",
        },
    ]
    assert [item["number"] for item in entries["board-forge/here"]["items"]] == [1]
    assert entries["board-forge/elsewhere"]["steps"] == []
    for checkout in (here, elsewhere):
        listings = [
            request
            for request in checkout.request_log()
            if request.operation == board_forge.ForgeOperation.LIST_OPEN_ISSUES
        ]
        assert len(listings) == 1


def test_an_asked_card_shows_in_the_inbox_read_and_is_stored_once(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = repository_with_card(root / "here", 1, "Here")

    _, [asked, repeated, inbox] = run_mcp(monkeypatch, ask_line(1), ask_line(2), call_line(3))

    written, again = asked["result"], repeated["result"]
    line = written["structuredContent"]["line"]
    assert (written["isError"], written["structuredContent"]["written"]) == (False, True)
    assert written["structuredContent"]["repository"] == "board-forge/here"
    assert (line["index"], line["asked_on"]) == (2, board_forge.RULING_DAY.isoformat())
    assert (again["structuredContent"]["written"], again["structuredContent"]["line"]) == (
        False,
        line,
    )
    [item] = inbox["result"]["structuredContent"]["repositories"][0]["items"]
    assert [shown["index"] for shown in item["lines"]] == [1, 2]
    assert item["lines"][1] == line
    assert here.body_writes() == [1]


def _ask_recorded_card(
    root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, stored: bool
) -> tuple[dict[str, Any], list[int | None]]:
    """The answer of `ask` for a card naming `RECORDING_DIGEST`, and the items it wrote."""
    here = repository_with_card(root / "here", 1, "Here")
    if stored:
        stored_recording(tmp_path)
    card = ask_card(recording=RECORDING_DIGEST, rollback=ROLLBACK_TEXT)
    ask = call_line(1, "ask", {"repository": "board-forge/here", "item": 1, **card})
    _, [asked] = run_mcp(monkeypatch, ask)
    return asked["result"], here.body_writes()


def test_a_recorded_card_with_its_recording_stored_is_asked_and_carries_both_keys(
    root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MCP-100."""
    result, writes = _ask_recorded_card(root, monkeypatch, tmp_path, stored=True)

    line = result["structuredContent"]["line"]
    assert (result["isError"], line["recording"], writes) == (False, RECORDING_DIGEST, [1])
    assert line["rollback"] == ROLLBACK_TEXT


def test_a_recorded_card_whose_recording_is_absent_is_refused_and_writes_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MCP-101."""
    result, writes = _ask_recorded_card(root, monkeypatch, tmp_path, stored=False)

    assert (result["isError"], writes) == (True, [])
    assert "is not in the recording store" in result["content"][0]["text"]


def test_an_asked_card_answers_the_link_that_opens_it_on_the_board(
    root: Path, board_unit: BoardUnit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-79"""
    repository_with_card(root / "here", 1, "Here")

    _, [asked, repeated] = run_mcp(monkeypatch, ask_line(1), ask_line(2))

    expected = f"http://127.0.0.1:{board_unit.port}/#t={board_unit.token}&c=board-forge/here/1/2"
    assert asked["result"]["structuredContent"]["link"] == expected
    assert repeated["result"]["structuredContent"]["link"] == expected


def test_an_asked_card_answers_no_link_where_no_board_port_is_configured(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-80"""
    repository_with_card(root / "here", 1, "Here")

    _, [asked] = run_mcp(monkeypatch, ask_line(1))

    assert asked["result"]["isError"] is False
    assert asked["result"]["structuredContent"]["link"] is None


def test_an_asked_card_answers_no_link_where_the_token_file_is_unreadable(
    root: Path, board_unit: BoardUnit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-80"""
    repository_with_card(root / "here", 1, "Here")
    board_unit.token_file.unlink()
    board_unit.token_file.mkdir()

    _, [asked] = run_mcp(monkeypatch, ask_line(1))

    assert asked["result"]["isError"] is False
    assert asked["result"]["structuredContent"]["link"] is None
    assert asked["result"]["structuredContent"]["written"] is True


@pytest.mark.parametrize("malformed_port", ["0", '"8765"'])
def test_an_asked_card_answers_no_link_where_the_board_port_is_malformed(
    root: Path,
    board_unit: BoardUnit,
    config_file: Path,
    malformed_port: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-80"""
    repository_with_card(root / "here", 1, "Here")
    configured = config_file.read_text(encoding="utf-8")
    config_file.write_text(
        configured.replace(f"board_port = {board_unit.port}", f"board_port = {malformed_port}"),
        encoding="utf-8",
    )

    _, [asked] = run_mcp(monkeypatch, ask_line(1))

    assert asked["result"]["isError"] is False
    assert asked["result"]["structuredContent"]["link"] is None
    assert asked["result"]["structuredContent"]["written"] is True


@pytest.mark.parametrize(
    ("asked", "sentence"),
    [
        pytest.param(ask_line(1, repository="board-forge/nowhere"), "no repository", id="unknown"),
        pytest.param(ask_line(1, item=9), "9", id="missing-item"),
    ],
)
def test_a_card_for_an_undiscovered_repository_or_item_is_a_tool_error_that_writes_nothing(
    asked: str, sentence: str, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-24."""
    _, [answer] = run_mcp(monkeypatch, asked)

    result = answer["result"]
    assert result["isError"] is True
    assert sentence in result["content"][0]["text"]
    assert here.body_writes() == []


class _ClosedPipe(io.StringIO):
    """Standard output whose reader is gone, over a descriptor the test owns."""

    def __init__(self, descriptor: int) -> None:
        super().__init__()
        self._descriptor = descriptor

    def write(self, text: str) -> int:
        raise BrokenPipeError

    def fileno(self) -> int:
        return self._descriptor


def test_a_broken_pipe_ends_the_server_with_exit_0(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-03, MCP-84."""
    repository_with_card(root / "here", 1, "Here")
    read_end, write_end = os.pipe()
    os.close(read_end)
    monkeypatch.setattr(session, "run_context", board_forge.run_context)
    monkeypatch.setattr(sys, "stdin", Script(call_line(1)))
    monkeypatch.setattr(sys, "stdout", _ClosedPipe(write_end))
    try:
        exit_code = cli.main(["mcp", "--direct"])
    finally:
        os.close(write_end)

    assert exit_code == 0


def test_a_host_that_closed_its_pipe_ends_the_server_without_a_traceback() -> None:
    """MCP-03."""
    with _started() as child:
        child.stdout.close()
        child.send({"jsonrpc": "2.0", "id": 1, "method": "ping"})
        child.stdin.close()
        stderr = cast("IO[str]", child.process.stderr).read()
        exit_code = child.process.wait(timeout=_WAIT_SECONDS)

    assert (exit_code, stderr) == (0, "")


def test_the_global_repo_is_refused_before_anything_is_served(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """MCP-01."""
    exit_code = cli.main(["--repo", "owner/name", "mcp"])

    captured = capsys.readouterr()
    assert (exit_code, captured.out) == (2, "")
    assert (
        captured.err
        == "ERROR: aco mcp finds its repositories itself; --repo does not apply to it\n"
    )


def test_the_direct_flag_is_hidden_from_help(capsys: pytest.CaptureFixture[str]) -> None:
    """MCP-84."""
    shown = run_cli(["mcp", "--help"], capsys).expect_success()

    assert "usage: aco mcp" in shown
    assert "--direct" not in shown


def test_an_unwritable_lock_directory_is_a_tool_error_that_writes_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    here = repository_with_card(root / "here", 1, "Here")
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))

    _, [answer] = run_mcp(monkeypatch, ask_line(1))

    result = answer["result"]
    assert result["isError"] is True
    assert "cannot lock the item" in result["content"][0]["text"]
    assert here.body_writes() == []
