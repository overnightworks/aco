"""`aco next` and `aco item close` read the attempt of an item under `storage = "state-ref"`,
against a real bare remote (NEXT-07, NEXT-20, NEXT-75, NEXT-76, NEXT-77)."""

import tomllib
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli, set_git_identity
from store_fixtures import item_record, seed_state_ref_checkout

from aco import body

RUNNING_PHRASE = (
    "an attempt without its outcome: record it with aco outcome once it ended; "
    "while it runs, its work goes on a child or another item"
)
FREE_ID = "aco-000001"
ENDED_ID = "aco-000002"
RUNNING_ID = "aco-000003"
PARENT_ID = "aco-000004"
CHILD_ID = "aco-000005"


def stored_file(kind: str, table: dict[str, object] | None, *, parent: str | None = None) -> bytes:
    """The stored file of an open item of `kind` carrying `table` as its `[attempt]`, if any."""
    record = item_record(title="Karte", state="open", kind=kind, parent=parent)
    data = {**tomllib.loads(MINIMAL_BLOCK_TOML), "record": record}
    if table is not None:
        data["attempt"] = table
    return block_body(body.render_block(data).removesuffix("\n")).encode()


def seed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    files: dict[str, bytes],
) -> None:
    """Seeds `files` on the state ref under a commit identity every later git call keeps."""
    set_git_identity(monkeypatch)
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)


def test_an_ended_task_is_closed_and_a_running_one_is_not_pulled(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: NEXT-18, NEXT-75, NEXT-77 -- the free Task is first, the ended one is on `close:`,
    the running one stands under `SKIPPED`."""
    seed(
        monkeypatch,
        tmp_path,
        bare_remote,
        worktree,
        {
            f"{FREE_ID}.md": stored_file("task", None),
            f"{ENDED_ID}.md": stored_file("task", ENDED_TABLE),
            f"{RUNNING_ID}.md": stored_file("task", OPEN_TABLE),
        },
    )

    lines = run_cli(["next"], capsys).stdout.splitlines()

    assert (lines[0].startswith(f"{FREE_ID} "), lines[-4:]) == (
        True,
        [f"close: {ENDED_ID}", "", "SKIPPED", f"{RUNNING_ID}: {RUNNING_PHRASE}"],
    )


def test_an_ended_task_alone_is_listed_under_close_never_none(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: NEXT-20, NEXT-75"""
    seed(
        monkeypatch,
        tmp_path,
        bare_remote,
        worktree,
        {f"{ENDED_ID}.md": stored_file("task", ENDED_TABLE)},
    )

    result = run_cli(["next"], capsys)

    assert (result.status, result.stdout.splitlines()[-1]) == (3, f"close: {ENDED_ID}")


@pytest.mark.parametrize(
    ("parent_table", "hint"),
    [
        pytest.param(OPEN_TABLE, [], id="a-running-parent-names-no-hint"),
        pytest.param(
            ENDED_TABLE, [f"parent {PARENT_ID}: no open children — close it"], id="an-ended-parent"
        ),
    ],
)
def test_closing_the_last_child_hints_only_a_parent_whose_attempt_is_not_running(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    parent_table: dict[str, object],
    hint: list[str],
) -> None:
    """Spec: NEXT-07, NEXT-76"""
    seed(
        monkeypatch,
        tmp_path,
        bare_remote,
        worktree,
        {
            f"{PARENT_ID}.md": stored_file("container", parent_table),
            f"{CHILD_ID}.md": stored_file("task", None, parent=PARENT_ID),
        },
    )

    result = run_cli(["item", "close", CHILD_ID], capsys)

    assert (result.status, result.stdout.splitlines()) == (
        0,
        [f"CLOSED {CHILD_ID}", "freed: none", *hint],
    )
