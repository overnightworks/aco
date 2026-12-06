"""The option-card arrangement that drives the CLI or serves a forge: the `check` and `rule`
runs, the served item and the recording store."""

import hashlib
import json
import os
from pathlib import Path

import pytest
from board_fixtures import board_issue
from cli_fixtures import FROZEN_CLI_NOW, run_cli
from github_fixtures import FakeForge, serve_forge
from option_cards import NOTE, RECORDING_BYTES, card_body, returned_card

from aco import forge, recordings, repositories


def check_defects(capsys: pytest.CaptureFixture[str], raw_body: str) -> tuple[object, list[str]]:
    result = run_cli(["check", "-", "--json"], capsys, stdin=raw_body)
    return result.status, json.loads(result.stdout)["defects"]


def serve_item(monkeypatch: pytest.MonkeyPatch, raw_body: str) -> FakeForge:
    reference = forge.ItemReference(forge.ItemState.OPEN, "Karte", raw_body)
    return serve_forge(monkeypatch, FakeForge(issue_references={7: reference}))


def assert_refusal_writes_nothing(
    client: FakeForge,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    message: str,
    reason: str,
) -> None:
    """`rule 7 <arguments>` refuses with `message` in both forms and writes no body."""
    command = ["rule", "7", *arguments]
    text = run_cli(command, capsys)
    wire = run_cli([*command, "--json"], capsys)
    assert (text.status, text.stderr) == (2, f"ERROR: {message}\n")
    assert (wire.status, json.loads(wire.stdout)) == (
        2,
        {"ok": False, "reason": reason, "message": message},
    )
    assert client.body_writes == []


TODAY = FROZEN_CLI_NOW.date().isoformat()


def returned_today(note: str | None = NOTE) -> str:
    """The open option line as `--unclear` writes it on the frozen day."""
    note_key = "" if note is None else f"returned_note = {json.dumps(note, ensure_ascii=False)}\n"
    return returned_card(f"returned_on = {TODAY}\n{note_key}")


def rulings_line_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], line: str
) -> dict[str, object]:
    """The one line of issue 7's body `line`, as `aco rulings --json` prints it."""
    issue = board_issue(7, "Karte", card_body(line))
    serve_forge(monkeypatch, FakeForge(board_issues=(issue,)))
    return json.loads(run_cli(["rulings", "--json"], capsys).stdout)["rulings"][0]["lines"][0]


def stored_recording(tmp_path: Path, content: bytes = RECORDING_BYTES) -> Path:
    """The recording store of this test's state directory holds `content`; the path of its
    file, named by the SHA-256 hex of the bytes."""
    source = tmp_path / "demo.webm"
    source.write_bytes(content)
    state = repositories.state_directory(os.environ, Path.home())
    recordings.add(state, source)
    return state / recordings.STORE_DIRECTORY / hashlib.sha256(content).hexdigest()
