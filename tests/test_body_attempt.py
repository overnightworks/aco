"""A rewrite of a block keeps its `attempt` table key for key, at its place, under both
storages (`specs/body-block.spec.md`)."""

import json
import tomllib
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, complete_contract
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge
from item_base import edit_item
from option_cards import open_option_entry
from store_fixtures import item_record, seed_state_ref_checkout

from aco import body, cmd_item_edit, forge
from aco.decide import FreshItem

ITEM_ID = "aco-000001"
TABLES = [pytest.param(OPEN_TABLE, id="open"), pytest.param(ENDED_TABLE, id="ended")]
STEP_TABLE = {"purpose": "Why.", "paste": "make rotate", "expected": "See that."}
HEADERS_IN_ORDER = ("[step]", "[attempt]", "[[expectation]]")


def _with_every_table(attempt: dict[str, object]) -> str:
    """A body whose block holds a `[step]`, the `[attempt]` and one open option line."""
    return complete_contract(
        "Next.", step=STEP_TABLE, attempt=attempt, expectation=[open_option_entry()]
    )


def _rewritten(held: str) -> str:
    located = body.locate_block(held)
    return body.replace_block(held, located, located.data)


@pytest.mark.parametrize("newline", [pytest.param("\n", id="lf"), pytest.param("\r\n", id="crlf")])
@pytest.mark.parametrize("attempt", TABLES)
def test_rewriting_the_block_keeps_the_attempt_table_key_for_key(
    attempt: dict[str, object], newline: str
) -> None:
    """Spec: BODY-137"""
    held = complete_contract("Next.", attempt=attempt).replace("\n", newline)
    located = body.locate_block(held)

    rewritten = body.replace_block(held, located, {**located.data, "next": "Other."})

    assert body.locate_block(rewritten).data["attempt"] == attempt


@pytest.mark.parametrize("attempt", TABLES)
def test_the_attempt_table_stands_after_the_step_and_ahead_of_every_expectation(
    attempt: dict[str, object],
) -> None:
    """Spec: BODY-137"""
    rewritten = _rewritten(_with_every_table(attempt))

    positions = [rewritten.index(header) for header in HEADERS_IN_ORDER]
    assert positions == sorted(positions)


@pytest.mark.parametrize("attempt", TABLES)
def test_a_second_rewrite_changes_no_byte(attempt: dict[str, object]) -> None:
    """Spec: BODY-137"""
    first = _rewritten(_with_every_table(attempt))

    assert _rewritten(first) == first


@pytest.mark.parametrize("attempt", TABLES)
def test_an_item_edit_write_to_a_github_item_keeps_the_attempt_table(
    attempt: dict[str, object],
) -> None:
    """Spec: BODY-137"""
    held = _with_every_table(attempt)
    located = body.locate_block(held)
    client = FakeForge()
    fresh = FreshItem(7, "", held, body.Storage.GITHUB, forge.ItemState.OPEN, located, True)

    cmd_item_edit.write_block_data(client, fresh, {**located.data, "next": "Weiter."})

    assert body.locate_block(client.item_bodies[7]).data["attempt"] == attempt


def _state_ref_item(attempt: dict[str, object]) -> str:
    data = {
        **tomllib.loads(MINIMAL_BLOCK_TOML),
        "record": item_record(title="Versuch", state="open", kind="task"),
        "attempt": attempt,
    }
    return block_body(body.render_block(data).removesuffix("\n"))


@pytest.fixture(autouse=True)
def commit_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    set_git_identity(monkeypatch)


@pytest.fixture
def state_ref_item(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bare_remote: Path, worktree: Path
) -> None:
    """The checkout pinned to `storage = "state-ref"`, its state ref holding one open attempt."""
    seed_state_ref_checkout(
        monkeypatch,
        tmp_path,
        bare_remote,
        worktree,
        {f"{ITEM_ID}.md": _state_ref_item(OPEN_TABLE).encode()},
    )


def _stored_attempt(capsys: pytest.CaptureFixture[str]) -> object:
    stored = json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)["body"]
    return body.locate_block(stored).data["attempt"]


@pytest.mark.usefixtures("state_ref_item")
def test_an_item_edit_under_state_ref_stores_the_ended_attempt_table(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: BODY-137"""
    ended = _state_ref_item(ENDED_TABLE)

    edited = edit_item(ITEM_ID, capsys, stdin=ended)

    assert (edited.status, edited.stdout) == (0, f"EDITED {ITEM_ID}\n")
    assert _stored_attempt(capsys) == ENDED_TABLE


@pytest.mark.usefixtures("state_ref_item")
def test_an_item_edit_under_state_ref_refuses_a_wrong_outcome_and_keeps_the_stored_table(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: BODY-133, BODY-137"""
    wrong = _state_ref_item({**ENDED_TABLE, "outcome": "kept"})

    edited = edit_item(ITEM_ID, capsys, stdin=wrong)

    assert (edited.status, edited.stderr) == (
        2,
        "ERROR: body malformed: attempt.outcome: "
        "attempt.outcome must be taken_back, dropped or replaced\n",
    )
    assert _stored_attempt(capsys) == OPEN_TABLE
