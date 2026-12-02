"""A rewrite of a block keeps its `caller`, `attempt` and `said_twice` tables value for value,
a quote's words unstripped, at their place, under both storages (`specs/body-block.spec.md`)."""

import json
import tomllib
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from block_rewrites import data_after_codec_rewrite, data_after_item_edit_write
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, complete_contract
from cli_fixtures import run_cli
from item_base import edit_item
from option_cards import open_option_entry
from said_twice_tables import FENCE_TEXT, RECORD, words_of
from store_fixtures import item_record, seed_state_ref_checkout

from aco import body

ITEM_ID = "aco-000001"
TABLES = [
    pytest.param("caller", {"kind": "ruling"}, id="caller"),
    pytest.param("attempt", OPEN_TABLE, id="attempt-open"),
    pytest.param("attempt", ENDED_TABLE, id="attempt-ended"),
    pytest.param(
        "attempt",
        {**ENDED_TABLE, "words": [words_of(FENCE_TEXT), words_of(" padded ")]},
        id="attempt-words",
    ),
    pytest.param("said_twice", RECORD, id="said-twice"),
    pytest.param(
        "said_twice", {**RECORD, "words": words_of(FENCE_TEXT)}, id="said-twice-fence-text"
    ),
    pytest.param(
        "said_twice",
        {**RECORD, "words": words_of(" padded ")},
        id="said-twice-padded-text",
    ),
]
STORE_EDITS = [
    pytest.param("caller", {"kind": "agent"}, {"kind": "person"}, id="caller"),
    pytest.param("attempt", OPEN_TABLE, ENDED_TABLE, id="attempt"),
    pytest.param(
        "attempt",
        ENDED_TABLE,
        {**ENDED_TABLE, "words": [words_of(FENCE_TEXT)]},
        id="attempt-words",
    ),
    pytest.param(
        "said_twice",
        RECORD,
        {**RECORD, "words": words_of(FENCE_TEXT)},
        id="said-twice",
    ),
]
REFUSED_EDITS = [
    pytest.param(
        "caller",
        {"kind": "agent"},
        {"kind": "boss"},
        "caller.kind: caller.kind must be operator, person, incident, ruling, or agent",
        id="caller",
    ),
    pytest.param(
        "attempt",
        OPEN_TABLE,
        {**ENDED_TABLE, "outcome": "finished"},
        "attempt.outcome: attempt.outcome must be kept, taken_back, dropped, or replaced",
        id="attempt",
    ),
    pytest.param(
        "said_twice",
        RECORD,
        {**RECORD, "cause": "not_asked"},
        "said_twice.cause: said_twice.cause must be not_written, not_found, or not_followed",
        id="said-twice",
    ),
]
OTHER_TABLES = {
    "caller": {"kind": "operator"},
    "step": {"purpose": "Why.", "paste": "make rotate", "expected": "See that."},
    "attempt": OPEN_TABLE,
    "said_twice": RECORD,
}
HEADERS_IN_ORDER = (
    "[caller]",
    "[step]",
    "[attempt]",
    "[said_twice]",
    "[said_twice.words]",
    "[[expectation]]",
)


def _with_every_table(key: str, table: dict[str, object]) -> str:
    """A body whose block holds a `[caller]`, a `[step]`, an `[attempt]`, a `[said_twice]` and
    one open option line, `table` standing as `key`."""
    return complete_contract(
        "Next.", **{**OTHER_TABLES, key: table}, expectation=[open_option_entry()]
    )


def _rewritten(held: str) -> str:
    located = body.locate_block(held)
    return body.replace_block(held, located, located.data)


@pytest.mark.parametrize("newline", [pytest.param("\n", id="lf"), pytest.param("\r\n", id="crlf")])
@pytest.mark.parametrize(("key", "table"), TABLES)
def test_rewriting_the_block_keeps_the_table_value_for_value(
    key: str, table: dict[str, object], newline: str
) -> None:
    """Spec: BODY-137, BODY-157, BODY-168"""
    held = _with_every_table(key, table).replace("\n", newline)

    assert data_after_codec_rewrite(held)[key] == table


@pytest.mark.parametrize(("key", "table"), TABLES)
def test_the_tables_stand_after_the_step_and_ahead_of_every_expectation(
    key: str, table: dict[str, object]
) -> None:
    """Spec: BODY-137, BODY-157, BODY-168"""
    rewritten = _rewritten(_with_every_table(key, table))

    positions = [rewritten.index(header) for header in HEADERS_IN_ORDER]
    assert positions == sorted(positions)


@pytest.mark.parametrize(("key", "table"), TABLES)
def test_a_second_rewrite_changes_no_byte(key: str, table: dict[str, object]) -> None:
    """Spec: BODY-137, BODY-157, BODY-168"""
    first = _rewritten(_with_every_table(key, table))

    assert _rewritten(first) == first


@pytest.mark.parametrize(("key", "table"), TABLES)
def test_an_item_edit_write_to_a_github_item_keeps_the_table(
    key: str, table: dict[str, object]
) -> None:
    """Spec: BODY-137, BODY-157, BODY-168"""
    assert data_after_item_edit_write(_with_every_table(key, table))[key] == table


def _state_ref_item(key: str, table: dict[str, object]) -> str:
    data = {
        **tomllib.loads(MINIMAL_BLOCK_TOML),
        "record": item_record(title="Versuch", state="open", kind="task"),
        key: table,
    }
    return block_body(body.render_block(data).removesuffix("\n"))


def _seed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    held: str,
) -> None:
    """The checkout pinned to `storage = "state-ref"`, its state ref holding the one item."""
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, {f"{ITEM_ID}.md": held.encode()}
    )


def _stored(capsys: pytest.CaptureFixture[str], key: str) -> object:
    stored = json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)["body"]
    return body.locate_block(stored).data[key]


@pytest.mark.parametrize(("key", "stored", "edited"), STORE_EDITS)
def test_an_item_edit_under_state_ref_stores_the_edited_table(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    key: str,
    stored: dict[str, object],
    edited: dict[str, object],
) -> None:
    """Spec: BODY-137, BODY-157, BODY-168"""
    _seed(monkeypatch, tmp_path, bare_remote, worktree, _state_ref_item(key, stored))

    result = edit_item(ITEM_ID, capsys, stdin=_state_ref_item(key, edited))

    assert (result.status, result.stdout, _stored(capsys, key)) == (
        0,
        f"EDITED {ITEM_ID}\n",
        edited,
    )


@pytest.mark.parametrize(("key", "stored", "wrong", "refusal"), REFUSED_EDITS)
def test_an_item_edit_under_state_ref_refuses_a_wrong_table_and_keeps_the_stored_one(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    key: str,
    stored: dict[str, object],
    wrong: dict[str, object],
    refusal: str,
) -> None:
    """Spec: BODY-133, BODY-137, BODY-149, BODY-157, BODY-167"""
    _seed(monkeypatch, tmp_path, bare_remote, worktree, _state_ref_item(key, stored))

    result = edit_item(ITEM_ID, capsys, stdin=_state_ref_item(key, wrong))

    assert (result.status, result.stderr, _stored(capsys, key)) == (
        2,
        f"ERROR: body malformed: {refusal}\n",
        stored,
    )
