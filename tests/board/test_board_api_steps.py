"""The steps waiting on the operator each repo carries in `GET /api/board`, over the
real `aco` read and a fake forge (docs/specs/serve.spec.md, ABRD-157 to ABRD-159)."""

from datetime import date
from typing import Any, cast

import pytest
from aco_board_fixtures import BoardClient, serving_two
from board_fixtures import OPERATOR_WAIT, complete_contract
from board_forge import BoardForge

pytestmark = pytest.mark.integration


STEP_TABLE = {
    "purpose": "Release the build.",
    "paste": "make release",
    "expected": "The page shows green.",
}
OLD_STEP_TABLE = {
    "purpose": "Release the build.",
    "actions": "open https://example.test/run\nclick Run",
    "expected": "The page shows green.",
}


def _repo(board: BoardClient) -> dict[str, Any]:
    [repo] = cast(list[dict[str, Any]], board.get_board_json().json()["repos"])
    return repo


@pytest.mark.parametrize(
    ("table", "listed"),
    [
        pytest.param(STEP_TABLE, {"paste_kind": "command"}, id="command"),
        pytest.param(
            {**STEP_TABLE, "paste": "https://example.test/run"},
            {"paste": "https://example.test/run", "paste_kind": "link"},
            id="link",
        ),
        pytest.param(
            {**STEP_TABLE, "paste": "make a; make b"},
            {"paste": "make a; make b", "paste_kind": "command"},
            id="long-command",
        ),
    ],
)
def test_a_step_with_its_table_lists_every_stored_field(
    repository: BoardForge, board: BoardClient, table: dict[str, str], listed: dict[str, object]
) -> None:
    """Spec: ABRD-157, MCP-39, MCP-94"""
    repository.put_item(
        7, complete_contract("Run it.", wait=OPERATOR_WAIT, step=table), title="Release"
    )

    (step,) = _repo(board)["steps"]

    del step["fingerprint"]
    assert step == {
        "number": 7,
        "title": "Release",
        "step": OPERATOR_WAIT["operator"],
        "since": "2026-08-31",
        "url": "https://github.com/board-forge/repository/issues/7",
        **STEP_TABLE,
        **listed,
    }


def test_a_step_lists_a_fingerprint_that_follows_its_text_its_since_and_every_field_of_its_card(
    repository: BoardForge, board: BoardClient
) -> None:
    """Spec: ABRD-163"""
    variants = [
        (OPERATOR_WAIT, STEP_TABLE),
        ({**OPERATOR_WAIT, "operator": "Another."}, STEP_TABLE),
        ({**OPERATOR_WAIT, "since": date(2026, 9, 1)}, STEP_TABLE),
        *((OPERATOR_WAIT, {**STEP_TABLE, key: "Other."}) for key in STEP_TABLE),
    ]
    fingerprints: list[str] = []
    for wait, table in variants:
        repository.put_item(7, complete_contract("Run it.", wait=wait, step=table))
        fingerprints.append(board.listed_step(7)["fingerprint"])

    assert len(set(fingerprints)) == len(variants)


def test_a_step_listed_again_unchanged_keeps_its_fingerprint(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-163."""
    repository.put_item(7, complete_contract("Run it.", wait=OPERATOR_WAIT, step=STEP_TABLE))

    first = board.listed_step(7)["fingerprint"]

    assert board.listed_step(7)["fingerprint"] == first


@pytest.mark.parametrize(
    "table",
    [
        pytest.param(None, id="no-table"),
        pytest.param(OLD_STEP_TABLE, id="actions"),
    ],
)
def test_an_item_without_a_paste_table_lists_no_step(
    repository: BoardForge, board: BoardClient, table: dict[str, str] | None
) -> None:
    """Spec: ABRD-157, MCP-71"""
    fields: dict[str, Any] = {} if table is None else {"step": table}
    repository.put_item(8, complete_contract("Run it.", wait=OPERATOR_WAIT, **fields))

    assert _repo(board)["steps"] == []


def test_steps_come_newest_since_first_then_by_descending_number_in_the_board_read(
    repository: BoardForge, board: BoardClient
) -> None:
    """Spec: MCP-43"""
    for number, day in ((3, date(2026, 9, 2)), (4, date(2026, 9, 1)), (5, date(2026, 9, 2))):
        repository.put_item(
            number,
            complete_contract("Run it.", wait={**OPERATOR_WAIT, "since": day}, step=STEP_TABLE),
        )

    assert [step["number"] for step in _repo(board)["steps"]] == [5, 3, 4]


def test_a_step_of_a_non_member_is_not_listed(repository: BoardForge, board: BoardClient) -> None:
    """ABRD-158."""
    repository.put_item(
        7,
        complete_contract("Run it.", wait=OPERATOR_WAIT, step=STEP_TABLE),
        author_is_member=False,
    )

    assert _repo(board)["steps"] == []


def test_an_item_that_waits_on_nobody_lists_no_step(
    repository: BoardForge, board: BoardClient
) -> None:
    """ABRD-158."""
    repository.put_item(7, complete_contract("Run it."))

    assert _repo(board)["steps"] == []


def test_a_step_identical_in_two_repos_lists_a_fingerprint_for_each(
    two_repositories: tuple[BoardForge, BoardForge],
) -> None:
    """ABRD-163."""
    for repository in two_repositories:
        repository.put_item(7, complete_contract("Run it.", wait=OPERATOR_WAIT, step=STEP_TABLE))

    with serving_two(two_repositories) as board:
        fingerprints = {board.listed_step(7, repo)["fingerprint"] for repo in ("a", "b")}

    assert len(fingerprints) == 2
