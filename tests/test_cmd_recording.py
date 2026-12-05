"""`aco recording add` (`docs/specs/recording.spec.md`) at its entry point, against the test's own
state directory."""

import json
import os
from pathlib import Path

import pytest
from cli_fixtures import run_cli

from aco.expectation_grammar import content_hash

pytestmark = pytest.mark.integration


WEBM = b"\x1a\x45\xdf\xa3 made-up webm bytes"


def _stored(state: Path) -> list[Path]:
    store = state / "aco" / "recordings"
    return sorted(store.iterdir()) if store.exists() else []


def _state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    state = tmp_path / "xdg-state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    return state


def test_add_prints_the_digest_and_stores_the_file_under_it(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: RECORDING-01."""
    state = _state(monkeypatch, tmp_path)
    source = tmp_path / "demo.webm"
    source.write_bytes(WEBM)
    command = ["recording", "add", str(source)]

    result = run_cli(command, capsys)

    stored = _stored(state)
    assert (result.status, result.stdout, result.stderr) == (0, f"{content_hash(WEBM)}\n", "")
    assert [path.name for path in stored] == [content_hash(WEBM).removeprefix("sha256:")]


def test_add_with_json_prints_the_envelope_with_the_digest_and_repeats_it(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: RECORDING-04, RECORDING-05."""
    state = _state(monkeypatch, tmp_path)
    source = tmp_path / "demo.webm"
    source.write_bytes(WEBM)
    command = ["recording", "add", str(source), "--json"]

    first = run_cli(command, capsys)
    second = run_cli(command, capsys)

    expected = {"ok": True, "reason": "added", "digest": content_hash(WEBM)}
    assert (json.loads(first.stdout), json.loads(second.stdout), len(_stored(state))) == (
        expected,
        expected,
        1,
    )


def test_add_restores_a_damaged_stored_file(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: RECORDING-06."""
    state = _state(monkeypatch, tmp_path)
    source = tmp_path / "demo.webm"
    source.write_bytes(WEBM)
    command = ["recording", "add", str(source)]
    run_cli(command, capsys)
    (stored,) = _stored(state)
    stored.write_bytes(b"damaged")

    result = run_cli(command, capsys)

    assert (result.status, stored.read_bytes()) == (0, WEBM)


@pytest.mark.parametrize(
    ("reason", "name", "content", "sentence"),
    [
        pytest.param("empty", "empty.webm", b"", "empty.webm is empty", id="empty"),
        pytest.param(
            "unsupported_type",
            "notes.txt",
            b"text",
            "notes.txt is neither a WebM nor an MP4 file",
            id="other-type",
        ),
        pytest.param("missing", "absent.webm", None, "absent.webm does not exist", id="missing"),
    ],
)
def test_a_refused_file_prints_one_sentence_exits_two_and_writes_nothing(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    reason: str,
    name: str,
    content: bytes | None,
    sentence: str,
) -> None:
    """Spec: RECORDING-03, RECORDING-07."""
    state = _state(monkeypatch, tmp_path)
    monkeypatch.chdir(tmp_path)
    if content is not None:
        (tmp_path / name).write_bytes(content)
    plain = ["recording", "add", name]

    text = run_cli(plain, capsys)
    as_json = run_cli([*plain, "--json"], capsys)

    envelope = json.loads(as_json.stdout)
    assert (text.status, text.stdout, text.stderr.strip(), os.path.exists(state / "aco")) == (
        2,
        "",
        f"ERROR: {sentence}",
        False,
    )
    assert (as_json.status, envelope) == (2, {"ok": False, "reason": reason, "message": sentence})


def test_a_parser_refusal_names_the_missing_file_argument(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A missing FILE argument is a usage error."""
    result = run_cli(["recording", "add", "--json"], capsys)

    assert (result.status, json.loads(result.stdout)["reason"]) == (2, "invalid_usage")
