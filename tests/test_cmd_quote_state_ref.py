"""`aco quote ITEM --text TEXT --source SOURCE` (`specs/quote.spec.md`) on a real
`storage = "state-ref"` checkout and a bare `file://` remote. The GitHub twins live in
`test_cmd_quote.py`."""

import json
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, state_ref_attempt_file, stored_attempt
from cli_fixtures import run_cli, set_git_identity
from item_base import edit_item
from store_fixtures import seed_state_ref_checkout, stored_item_file

ITEM_ID = "aco-000001"
SOURCE = "chat of today"
TWO_LINES = "two\nlines "
TWO_LINES_HASH = "sha256:009abd4d4e8c80a169526af8c6bdac63a4c05c9a89059e2f45a7fb725cfd70cb"
ENDED_ATTEMPT = state_ref_attempt_file(ENDED_TABLE)


def _seeded(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    remote: Path,
    worktree: Path,
    content: bytes,
) -> None:
    """Pins the checkout to `storage = "state-ref"` over `remote`, item `ITEM_ID` holding
    `content`."""
    set_git_identity(monkeypatch)
    items = {f"{ITEM_ID}.md": content}
    seed_state_ref_checkout(monkeypatch, tmp_path, remote, worktree, items)


def _shown_body(capsys: pytest.CaptureFixture[str]) -> str:
    return str(json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)["body"])


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(ENDED_ATTEMPT, id="open"),
        pytest.param(state_ref_attempt_file(ENDED_TABLE, closed=True), id="closed"),
    ],
)
def test_an_ended_attempt_takes_a_quote_of_two_lines_unchanged_and_no_label_is_called(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    content: bytes,
) -> None:
    """Spec: QUOTE-01, QUOTE-04, QUOTE-05, QUOTE-08, BODY-180 -- the item id in the line, the
    text read back by `item show` as given, and the body passes `check -`."""
    _seeded(monkeypatch, tmp_path, bare_remote, worktree, content)

    result = run_cli(["quote", ITEM_ID, "--text", TWO_LINES, "--source", SOURCE], capsys)

    shown = _shown_body(capsys)
    assert (result.status, result.stdout, result.stderr) == (
        0,
        f"QUOTED {ITEM_ID} {TWO_LINES_HASH}\n",
        "",
    )
    assert stored_attempt(shown)["words"] == [
        {"text": TWO_LINES, "source": SOURCE, "hash": TWO_LINES_HASH}
    ]
    assert run_cli(["check", "-"], capsys, stdin=shown).status == 0


def test_an_edit_of_the_quoted_text_in_place_is_refused_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: QUOTE-01, BODY-177 -- `item edit` of the shown body with one word of the text
    changed refuses `body_invalid` and the stored bytes stay as they were."""
    _seeded(monkeypatch, tmp_path, bare_remote, worktree, ENDED_ATTEMPT)
    run_cli(["quote", ITEM_ID, "--text", TWO_LINES, "--source", SOURCE], capsys)
    stored = stored_item_file(bare_remote, worktree, ITEM_ID)
    edited = _shown_body(capsys).replace("lines", "words")

    result = edit_item(ITEM_ID, capsys, stdin=edited)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        "ERROR: body malformed: attempt.words[0].hash: attempt.words[0] was edited after it "
        "was recorded; a corrected quote is recorded anew\n",
    )
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == stored


@pytest.mark.parametrize(
    ("content", "arguments", "reason", "message"),
    [
        pytest.param(
            state_ref_attempt_file(None),
            ["quote", ITEM_ID],
            "not_an_attempt",
            f"{ITEM_ID} is no attempt: its block holds no attempt table",
            id="no-attempt-table",
        ),
        pytest.param(
            ENDED_ATTEMPT,
            ["--repo", "acme/items", "quote", ITEM_ID],
            "invalid_usage",
            "--repo is meaningless under storage = state-ref",
            id="repo-flag",
        ),
    ],
)
def test_a_refused_quote_names_its_reason_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    content: bytes,
    arguments: list[str],
    reason: str,
    message: str,
) -> None:
    """Spec: QUOTE-03, QUOTE-06, QUOTE-07 -- the refusal's sentence, its `--json` envelope,
    exit 2, the stored bytes unchanged."""
    _seeded(monkeypatch, tmp_path, bare_remote, worktree, content)
    before = stored_item_file(bare_remote, worktree, ITEM_ID)

    result = run_cli([*arguments, "--text", "words", "--source", SOURCE, "--json"], capsys)

    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": reason, "message": message}
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == before
