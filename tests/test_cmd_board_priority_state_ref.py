"""`aco board --json` under `storage = "state-ref"`: each item's level, its source and the lift,
read from the records' `labels`, `parent` and `blocked_by` and the block's `caller` table
(`specs/next.spec.md` NEXT-78..81, `specs/board.spec.md` BOARD-74, BOARD-75), against a real
bare remote."""

import json
from pathlib import Path

import pytest
from cli_fixtures import run_cli, set_git_identity
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import items

FIRST_LABEL = "priority:first"
OPERATOR_CALLER = '[caller]\nkind = "operator"\n'

Row = tuple[int, str, str | None, int]


def _file(
    number: int,
    *,
    kind: str = "task",
    caller: bool = False,
    labels: tuple[str, ...] = (),
    parent: int | None = None,
    blocked_by: tuple[int, ...] = (),
) -> tuple[str, bytes]:
    """The state ref's file of item `number`; the ids name its parent and blockers."""
    text = state_ref_body(
        f"Item {number}.",
        OPERATOR_CALLER if caller else "",
        title=f"Item {number}",
        kind=kind,
        labels=labels,
        parent=None if parent is None else items.format_item_id(parent),
        blocked_by=tuple(items.format_item_id(blocker) for blocker in blocked_by),
    )
    return f"{items.format_item_id(number)}.md", text.encode()


def _world(*files: tuple[str, bytes]) -> dict[str, bytes]:
    return dict(files)


WORLDS = {
    "operator-container-lifts-its-child": (
        _world(
            _file(1, kind="container", caller=True),
            _file(2, parent=1),
            _file(3),
        ),
        [(1, "first", "caller", 3), (2, "first", "caller", 3), (3, "normal", None, 3)],
    ),
    "record-label-on-a-container-reaches-its-child": (
        _world(
            _file(1, kind="container", labels=(FIRST_LABEL,)),
            _file(2, parent=1),
            _file(3),
        ),
        [(1, "first", "head", 3), (2, "first", "head", 3), (3, "normal", None, 3)],
    ),
    "record-blocked-by-blocker-is-lifted": (
        _world(_file(1), _file(2, labels=(FIRST_LABEL,), blocked_by=(1,)), _file(3)),
        [(1, "first", "head", 1), (2, "first", "head", 3), (3, "normal", None, 3)],
    ),
    "label-outranks-an-operator-wish": (
        _world(_file(1, caller=True), _file(2, labels=(FIRST_LABEL,))),
        [(2, "first", "head", 3), (1, "first", "caller", 3)],
    ),
}


def _board(capsys: pytest.CaptureFixture[str]) -> dict[str, list[dict[str, object]]]:
    return json.loads(run_cli(["board", "--json"], capsys).stdout)


@pytest.mark.parametrize(("files", "expected"), WORLDS.values(), ids=WORLDS.keys())
def test_the_state_ref_board_orders_by_level_and_names_each_items_source(
    files: dict[str, bytes],
    expected: list[Row],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: NEXT-78, NEXT-79, NEXT-80, NEXT-81."""
    set_git_identity(monkeypatch)
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)

    rows = _board(capsys)["items"]

    assert [
        (row["number"], row["priority_level"], row["priority_source"], row["priority_category"])
        for row in rows
    ] == expected


def test_the_state_ref_level_keys_stand_before_the_category(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: BOARD-74, BOARD-75."""
    set_git_identity(monkeypatch)
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, _world(_file(1, caller=True))
    )

    row = _board(capsys)["items"][0]

    keys = list(row)
    assert keys[keys.index("priority_level") :][:3] == [
        "priority_level",
        "priority_source",
        "priority_category",
    ]
