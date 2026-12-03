"""`read_inbox` through `cli.main(["mcp", "--direct"])` over the board's test forge: the
session's own repository in full, every other as its count (`specs/mcp.spec.md`)."""

from pathlib import Path
from typing import Any

import board_forge
import pytest
from aco_board_fixtures import board_checkout
from board_fixtures import OPERATOR_WAIT, complete_contract
from discovery_fixtures import repository_with_card, unreadable_checkout
from mcp_lines import call_line, run_mcp
from option_cards import open_option_entry

pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")

_ROTATE = {**OPERATOR_WAIT, "operator": "Rotate the key."}


@pytest.fixture
def two_repositories(root: Path) -> tuple[Path, Path]:
    """`a` holds one waiting line; `b` holds two and one step."""
    repository_with_card(root / "a", 7, "A")
    other = repository_with_card(root / "b", 3, "B")
    other.put_item(5, board_forge.item_body(open_option_entry()), title="B again")
    other.put_item(4, complete_contract("Work.", wait=_ROTATE), title="Key")
    return root / "a", root / "b"


def _read(
    monkeypatch: pytest.MonkeyPatch, arguments: dict[str, object] | None = None
) -> dict[str, Any]:
    _, [answer] = run_mcp(monkeypatch, call_line(1, arguments=arguments))
    return answer["result"]


def _summary(result: dict[str, Any]) -> list[tuple[str, object]]:
    """Per repository its label and its count, or its item numbers when listed in full."""
    return [
        (entry["repository"], entry["count"] if "count" in entry else _numbers(entry))
        for entry in result["structuredContent"]["repositories"]
    ]


def _numbers(entry: dict[str, Any]) -> list[int]:
    return sorted(item["number"] for item in entry["items"])


def test_a_session_in_a_checkout_lists_it_in_full_and_every_other_repository_as_its_count(
    two_repositories: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-158, MCP-159"""
    monkeypatch.chdir(two_repositories[0])

    result = _read(monkeypatch)

    assert _summary(result) == [
        ("board-forge/a", [7]),
        ("board-forge/b", {"lines": 2, "steps": 1}),
    ]
    assert result["structuredContent"]["unreadable"] == []


def test_a_directory_below_a_checkout_names_its_repository_as_the_session_s_own(
    two_repositories: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-158"""
    below = two_repositories[1] / "deeper"
    below.mkdir()
    monkeypatch.chdir(below)

    result = _read(monkeypatch)

    assert _summary(result) == [
        ("board-forge/a", {"lines": 1, "steps": 0}),
        ("board-forge/b", [3, 5]),
    ]


def test_a_repository_with_nothing_waiting_is_a_count_of_zero_and_a_failed_read_stays_unavailable(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-159, MCP-17"""
    repository_with_card(root / "a", 1, "A")
    board_checkout(root / "b")
    repository_with_card(root / "c", 2, "C").fail_listing("the forge is down")
    monkeypatch.chdir(root / "a")

    result = _read(monkeypatch)

    assert [
        (entry["repository"], entry.get("count"), entry.get("unavailable"))
        for entry in result["structuredContent"]["repositories"]
    ] == [
        ("board-forge/a", None, None),
        ("board-forge/b", {"lines": 0, "steps": 0}, None),
        ("board-forge/c", None, "the forge is down"),
    ]


def test_a_session_in_the_root_or_outside_every_checkout_lists_every_repository_in_full(
    two_repositories: tuple[Path, Path], root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-160"""
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    expected = [("board-forge/a", [7]), ("board-forge/b", [3, 5])]
    answers = []
    for directory in (root, outside):
        monkeypatch.chdir(directory)
        answers.append(_summary(_read(monkeypatch)))

    assert answers == [expected, expected]


def test_a_session_in_a_checkout_the_scan_could_not_read_lists_every_repository_in_full(
    two_repositories: tuple[Path, Path], root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-160"""
    broken = unreadable_checkout(root / "broken", "https://github.com/board-forge/broken")
    monkeypatch.chdir(broken)

    result = _read(monkeypatch)

    assert _summary(result) == [("board-forge/a", [7]), ("board-forge/b", [3, 5])]


def test_a_session_whose_working_directory_cannot_be_read_lists_every_repository_in_full(
    two_repositories: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-160"""

    def vanished() -> Path:
        raise FileNotFoundError

    monkeypatch.setattr(Path, "cwd", vanished)

    result = _read(monkeypatch)

    assert _summary(result) == [("board-forge/a", [7]), ("board-forge/b", [3, 5])]


def test_a_named_repository_is_listed_in_full_and_the_sessions_own_is_counted(
    two_repositories: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-161"""
    monkeypatch.chdir(two_repositories[0])

    result = _read(monkeypatch, {"repository": "board-forge/b"})

    assert _summary(result) == [
        ("board-forge/a", {"lines": 1, "steps": 0}),
        ("board-forge/b", [3, 5]),
    ]
    [entry] = [
        entry
        for entry in result["structuredContent"]["repositories"]
        if entry["repository"] == "board-forge/b"
    ]
    assert [step["number"] for step in entry["steps"]] == [4]


def test_a_repository_the_scan_did_not_find_or_could_not_read_is_a_tool_error_that_reads_nothing(
    two_repositories: tuple[Path, Path], root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-162"""
    broken = unreadable_checkout(root / "broken", "https://github.com/board-forge/broken")
    reads_before = [
        len(board_forge.BoardForge(directory).request_log()) for directory in two_repositories
    ]

    unknown = _read(monkeypatch, {"repository": "board-forge/x"})
    unreadable = _read(monkeypatch, {"repository": "board-forge/broken"})

    assert (unknown["isError"], unknown["content"][0]["text"]) == (
        True,
        "no repository board-forge/x found; read_inbox lists them",
    )
    assert unreadable["isError"] is True
    assert unreadable["content"][0]["text"].startswith(
        f"repository board-forge/broken is unreadable: {broken}: "
    )
    assert [
        len(board_forge.BoardForge(directory).request_log()) for directory in two_repositories
    ] == reads_before
