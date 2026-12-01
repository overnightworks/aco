"""`aco item close` and `aco item edit` of an item whose `attempt` runs
(`specs/body-block.spec.md` BODY-160, BODY-162), on a real `storage = "state-ref"` checkout and a
bare `file://` remote."""

import json
from pathlib import Path

import pytest
from attempt_tables import (
    ENDED_TABLE,
    OPEN_TABLE,
    end_attempt,
    missing_outcome_sentence,
    state_ref_attempt_file,
)
from cli_fixtures import freeze_cli_now, run_cli, set_git_identity
from item_base import edit_with_base, shown_body_hash
from store_fixtures import seed_state_ref_checkout, stored_item_file

ITEM_ID = "aco-000001"
NOT_READ_BACK = "; stored, that body would not read back, so nothing was written"


@pytest.fixture(autouse=True)
def frozen_clock_and_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze_cli_now(monkeypatch)
    set_git_identity(monkeypatch)


@pytest.fixture
def seeded(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """The checkout pinned to `storage = "state-ref"` over `bare_remote`, item `ITEM_ID` holding
    the bytes a test names through `indirect` parametrization."""
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, {f"{ITEM_ID}.md": request.param}
    )


def _refusal(defect: str) -> str:
    return f"ERROR: body malformed: attempt: {missing_outcome_sentence(defect)}"


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize("seeded", [state_ref_attempt_file(OPEN_TABLE)], indirect=True, ids=["run"])
def test_a_running_attempt_refuses_its_close_and_closes_once_its_outcome_is_recorded(
    bare_remote: Path, worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-158, BODY-162 -- the close refuses in ITEM-52's frame before any write, the
    body hash and the stored bytes unchanged; after `aco outcome` the same close passes."""
    stored = stored_item_file(bare_remote, worktree, ITEM_ID)
    base = shown_body_hash(ITEM_ID, capsys)

    refused = run_cli(["item", "close", ITEM_ID], capsys)
    unchanged = (
        stored_item_file(bare_remote, worktree, ITEM_ID),
        shown_body_hash(ITEM_ID, capsys),
    )
    ended = end_attempt(ITEM_ID, capsys)
    closed = run_cli(["item", "close", ITEM_ID], capsys)

    assert (refused.status, refused.stderr) == (
        2,
        f"{_refusal('a closed item')}{NOT_READ_BACK}\n",
    )
    assert unchanged == (stored, base)
    assert (ended.status, closed.status) == (0, 0)
    assert closed.stdout.splitlines()[0] == f"CLOSED {ITEM_ID}"


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize(
    "seeded",
    [state_ref_attempt_file(None), state_ref_attempt_file(ENDED_TABLE)],
    indirect=True,
    ids=["no-table", "ended"],
)
def test_an_item_without_a_running_attempt_closes(capsys: pytest.CaptureFixture[str]) -> None:
    """Spec: BODY-158, BODY-161 -- no table and an ended table close as before."""
    result = run_cli(["item", "close", ITEM_ID], capsys)

    assert (result.status, result.stdout.splitlines()[0]) == (0, f"CLOSED {ITEM_ID}")


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize(
    ("seeded", "piped", "expected"),
    [
        pytest.param(
            state_ref_attempt_file(None, closed=True),
            state_ref_attempt_file(OPEN_TABLE, closed=True).decode(),
            _refusal("a closed item"),
            id="piped-closed-record",
        ),
        pytest.param(
            state_ref_attempt_file(None, closed=True),
            state_ref_attempt_file(OPEN_TABLE).decode(),
            f"{_refusal('a closed item')}{NOT_READ_BACK}",
            id="stored-state-closes-it",
        ),
    ],
    indirect=["seeded"],
)
def test_an_edit_that_would_store_a_closed_running_attempt_refuses_before_any_write(
    bare_remote: Path, worktree: Path, capsys: pytest.CaptureFixture[str], piped: str, expected: str
) -> None:
    """Spec: BODY-162 -- the piped closed `[record]` refuses by the shape check, an edit that
    keeps a stored closed state in ITEM-52's frame; the hash and the stored bytes stay."""
    stored = stored_item_file(bare_remote, worktree, ITEM_ID)
    command = edit_with_base(ITEM_ID, capsys)

    result = run_cli(command, capsys, stdin=piped)

    assert (result.status, result.stderr) == (2, f"{expected}\n")
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == stored


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize("seeded", [state_ref_attempt_file(None)], indirect=True, ids=["open"])
def test_the_refusal_of_a_close_has_its_json_envelope(capsys: pytest.CaptureFixture[str]) -> None:
    """Spec: BODY-162, ITEM-17 -- `--json` carries the sentence in the refusal envelope."""
    piped = state_ref_attempt_file(OPEN_TABLE).decode()
    edited = run_cli(edit_with_base(ITEM_ID, capsys), capsys, stdin=piped)
    result = run_cli(["item", "close", ITEM_ID, "--json"], capsys)

    envelope = json.loads(result.stdout)
    assert (edited.status, result.status, envelope["ok"]) == (0, 2, False)
    assert missing_outcome_sentence("a closed item") in envelope["message"]
