"""No state-ref item body write carries the board's address with its token
(`docs/specs/output.spec.md` OUT-22), on a real `storage = "state-ref"` checkout."""

from collections.abc import Callable
from pathlib import Path

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import CliRun, run_cli, set_git_identity
from item_base import edit_with_base
from store_fixtures import (
    SEEDED_ITEM_ID,
    SeedItem,
    state_ref_body,
    state_ref_listing,
    stored_item_file,
)

from aco import board_address

pytestmark = pytest.mark.integration

LEAKED = f"Open http://127.0.0.1:8765/#t={'t' * 43} now."


def _write_row(write: Callable[[pytest.CaptureFixture[str]], CliRun], *, id: str):
    return pytest.param(write, id=id)


@pytest.mark.parametrize(
    "write",
    [
        _write_row(
            lambda capsys: run_cli(
                ["item", "new", "--title", "Slice", "--kind", "task"],
                capsys,
                stdin=block_body(MINIMAL_BLOCK_TOML, before=f"{LEAKED}\n\n"),
            ),
            id="a-new-body",
        ),
        _write_row(
            lambda capsys: run_cli(
                ["item", "new", "--title", "Slice", "--kind", "task", "--parent", SEEDED_ITEM_ID],
                capsys,
                stdin=block_body(MINIMAL_BLOCK_TOML, before=f"{LEAKED}\n\n"),
            ),
            id="a-new-child-of-a-task",
        ),
        _write_row(
            lambda capsys: run_cli(
                edit_with_base(SEEDED_ITEM_ID, capsys), capsys, stdin=state_ref_body(LEAKED)
            ),
            id="a-replaced-body",
        ),
    ],
)
def test_a_body_holding_a_tokened_address_is_not_stored(
    write: Callable[[pytest.CaptureFixture[str]], CliRun],
    seed_item: SeedItem,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_git_identity(monkeypatch)
    seed_item(state_ref_body("Stored.").encode())
    before = state_ref_listing(bare_remote)

    result = write(capsys)

    assert (result.status, result.stderr) == (
        2,
        f"ERROR: {board_address.TOKENED_ADDRESS_REFUSAL}\n",
    )
    assert state_ref_listing(bare_remote) == before


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["item", "close", SEEDED_ITEM_ID], id="close"),
        pytest.param(["item", "edit", SEEDED_ITEM_ID, "--kind", "container"], id="retype"),
    ],
)
def test_an_item_already_holding_a_tokened_address_is_still_closed_and_retyped(
    command: list[str],
    seed_item: SeedItem,
    bare_remote: Path,
    worktree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """OUT-22."""
    set_git_identity(monkeypatch)
    seed_item(state_ref_body(LEAKED).encode())

    result = run_cli(command, capsys)

    assert (result.status, result.stderr) == (0, "")
    assert LEAKED.encode() in stored_item_file(bare_remote, worktree, SEEDED_ITEM_ID)
