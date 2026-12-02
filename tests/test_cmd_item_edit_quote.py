"""A whole-body `aco item edit` over his quoted words (`specs/body-block.spec.md` BODY-177):
an edit of a quote in place is refused, a removal passes, under both storages."""

import json
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, served_issue
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import serve_forge
from item_base import edit_item, shown_body_hash
from said_twice_tables import RECORD, words_of
from store_fixtures import item_record, seed_state_ref_checkout

from aco import body

GITHUB_NUMBER = 7
GITHUB_ITEM = str(GITHUB_NUMBER)
STATE_REF_ITEM = "aco-000001"
FIRST = words_of("First.")
SECOND = words_of("Second.")
ATTEMPT_WITH_WORDS = {**ENDED_TABLE, "words": [FIRST, SECOND]}
EDITED_FIRST = {**FIRST, "text": "Changed."}
EDITED_RECORD_WORDS = {**RECORD, "words": {**words_of("Said."), "text": "Changed."}}
STORED_RECORD = {**RECORD, "words": words_of("Said.")}


@dataclass(frozen=True)
class World:
    """One storage holding one item: how its body is written and read back."""

    item: str
    body_with: Callable[[Mapping[str, object]], str]
    stored_body: Callable[[pytest.CaptureFixture[str]], str]


def _block(tables: Mapping[str, object], record: dict[str, object] | None) -> str:
    data = {**tomllib.loads(MINIMAL_BLOCK_TOML), **tables}
    if record is not None:
        data["record"] = record
    return block_body(body.render_block(data).removesuffix("\n"))


def _shown(capsys: pytest.CaptureFixture[str], item: str) -> str:
    return str(json.loads(run_cli(["item", "show", item, "--json"], capsys).stdout)["body"])


@pytest.fixture(params=["github", "state-ref"])
def world(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> Callable[[Mapping[str, object]], World]:
    """Seeds the item with the tables a test names under the storage the parameter names."""

    def seed(tables: Mapping[str, object]) -> World:
        if request.param == "github":
            request.getfixturevalue("github_world")
            original = _block(tables, None)
            client = serve_forge(monkeypatch, served_issue(original))
            return World(
                GITHUB_ITEM,
                lambda changed: _block(changed, None),
                lambda _capsys: client.item_bodies.get(GITHUB_NUMBER, original),
            )
        set_git_identity(monkeypatch)
        record = item_record(title="Karte", state="open", kind="task")
        seed_state_ref_checkout(
            monkeypatch,
            tmp_path,
            bare_remote,
            worktree,
            {f"{STATE_REF_ITEM}.md": _block(tables, record).encode()},
        )
        return World(
            STATE_REF_ITEM,
            lambda changed: _block(changed, record),
            lambda capsys: _shown(capsys, STATE_REF_ITEM),
        )

    return seed


@pytest.mark.parametrize(
    ("stored", "edited", "path"),
    [
        pytest.param(
            {"attempt": ATTEMPT_WITH_WORDS},
            {"attempt": {**ENDED_TABLE, "words": [EDITED_FIRST, SECOND]}},
            "attempt.words[0]",
            id="text-of-attempt-entry-0",
        ),
        pytest.param(
            {"attempt": ATTEMPT_WITH_WORDS},
            {"attempt": {**ENDED_TABLE, "words": [FIRST, {**SECOND, "source": "elsewhere"}]}},
            "attempt.words[1]",
            id="source-of-attempt-entry-1",
        ),
        pytest.param(
            {"said_twice": STORED_RECORD},
            {"said_twice": EDITED_RECORD_WORDS},
            "said_twice.words",
            id="text-of-said-twice-words",
        ),
    ],
)
def test_an_edit_of_a_quote_in_place_is_refused_and_writes_nothing(
    world: Callable[[Mapping[str, object]], World],
    capsys: pytest.CaptureFixture[str],
    stored: dict[str, object],
    edited: dict[str, object],
    path: str,
) -> None:
    """Spec: BODY-177, ITEM-74 -- `body_invalid` with the sentence for the entry, the stored
    body unchanged."""
    held = world(stored)
    before = held.stored_body(capsys)
    arguments = ["item", "edit", held.item, "--base", shown_body_hash(held.item, capsys), "--json"]

    result = run_cli(arguments, capsys, stdin=held.body_with(edited))

    message = (
        f"body malformed: {path}.hash: {path} was edited after it was recorded; "
        "a corrected quote is recorded anew"
    )
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout)["reason"] == "body_invalid"
    assert held.stored_body(capsys) == before


@pytest.mark.parametrize(
    ("stored", "removed", "key"),
    [
        pytest.param(
            {"attempt": ATTEMPT_WITH_WORDS},
            {"attempt": {**ENDED_TABLE, "words": [SECOND]}},
            "attempt",
            id="one-attempt-entry",
        ),
        pytest.param({"attempt": ATTEMPT_WITH_WORDS}, {}, "attempt", id="the-attempt-table"),
        pytest.param({"said_twice": STORED_RECORD}, {}, "said_twice", id="the-said-twice-table"),
    ],
)
def test_a_removal_of_a_quote_passes(
    world: Callable[[Mapping[str, object]], World],
    capsys: pytest.CaptureFixture[str],
    stored: dict[str, object],
    removed: dict[str, object],
    key: str,
) -> None:
    """Spec: BODY-177 -- the removal of an entry, of the attempt or of the said-twice record
    is written."""
    held = world(stored)

    result = edit_item(held.item, capsys, stdin=held.body_with(removed))

    assert result.status == 0
    assert body.locate_block(held.stored_body(capsys)).data.get(key) == removed.get(key)
