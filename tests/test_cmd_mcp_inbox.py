"""`read_inbox` through `cli.main(["mcp", "--direct"])` over the board's test forge: the
session's own repository in full, every other as its count (`docs/specs/mcp.spec.md`)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import board_forge
import pytest
from aco_board_fixtures import board_checkout
from board_fixtures import (
    OPERATOR_WAIT,
    complete_contract,
    with_hand_written_step,
    write_repository_config,
)
from cli_fixtures import real_git
from discovery_fixtures import Fleet, repository_with_card, unreadable_checkout
from github_fixtures import FakeForge
from mcp_lines import call_line, run_mcp, serve_mcp
from option_cards import open_option_entry
from store_fixtures import push_item_tree, state_ref_body

from aco import workboard

pytestmark = [
    pytest.mark.usefixtures("config_file", "isolated_global_git_config"),
    pytest.mark.integration,
]

_ROTATE = {**OPERATOR_WAIT, "operator": "Rotate the key."}
_STEP = {"purpose": "Why.", "paste": "make rotate", "expected": "See that."}
_ACTIONS_STEP = {"purpose": "Why.", "actions": "Do\nthis.", "expected": "See that."}


@pytest.fixture
def two_repositories(root: Path) -> tuple[Path, Path]:
    """`a` holds one waiting line; `b` holds two and one step."""
    repository_with_card(root / "a", 7, "A")
    other = repository_with_card(root / "b", 3, "B")
    other.put_item(5, board_forge.item_body(open_option_entry()), title="B again")
    other.put_item(4, complete_contract("Work.", wait=_ROTATE, step=_STEP), title="Key")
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


def _the_root(root: Path, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(root)


def _outside_every_checkout(_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    monkeypatch.chdir(outside)


def _an_unreadable_checkout(root: Path, _tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(unreadable_checkout(root / "broken", "https://github.com/board-forge/broken"))


def _a_removed_directory(_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    removed = tmp_path / "removed"
    removed.mkdir()
    monkeypatch.chdir(removed)
    removed.rmdir()


@pytest.mark.parametrize(
    "enter_session_directory",
    [
        pytest.param(_the_root, id="in-the-root"),
        pytest.param(_outside_every_checkout, id="outside-every-checkout"),
        pytest.param(_an_unreadable_checkout, id="in-a-checkout-the-scan-could-not-read"),
        pytest.param(_a_removed_directory, id="in-a-working-directory-that-was-removed"),
    ],
)
def test_a_session_without_a_readable_own_repository_lists_every_repository_in_full(
    two_repositories: tuple[Path, Path],
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    enter_session_directory: Callable[[Path, Path, pytest.MonkeyPatch], None],
) -> None:
    """Spec: MCP-160"""
    enter_session_directory(root, tmp_path, monkeypatch)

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


_DAMAGED_CARD = board_forge.item_body(open_option_entry()).replace(
    "```aco\n", "```aco\nbogus = 1\n"
)
_UNREAD_DAMAGED = "body malformed: bogus: unknown top-level key bogus"
_UNREAD_NO_BLOCK = "body malformed: aco: no aco block"


def _unread(number: int, title: str, reason: str) -> dict[str, object]:
    return {"number": number, "title": title, "reason": reason}


def test_an_item_whose_card_stands_in_a_damaged_block_is_named_beside_its_readable_neighbour(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-171, MCP-172. Example: E-MCP-33."""
    for name in ("a", "b"):
        checkout = repository_with_card(root / name, 7, "Read")
        checkout.put_item(9, _DAMAGED_CARD, title="Broken")
    unreadable_checkout(root / "c", "https://github.com/board-forge/c")
    monkeypatch.chdir(root / "a")

    result = _read(monkeypatch)

    own, other = result["structuredContent"]["repositories"]
    assert _numbers(own) == [7]
    assert own["unread_items"] == [_unread(9, "Broken", _UNREAD_DAMAGED)]
    assert other["count"] == {"lines": 1, "steps": 0}
    assert other["unread_items"] == [_unread(9, "Broken", _UNREAD_DAMAGED)]
    [lost] = result["structuredContent"]["unreadable"]
    assert lost["repository"] == "board-forge/c"


@pytest.mark.parametrize(
    ("item_body", "labels", "member", "unread"),
    [
        pytest.param("Prose.", ["idea"], True, [], id="an-idea-without-a-block-holds-no-card"),
        pytest.param(
            "Prose.",
            [],
            True,
            [_unread(3, "Odd", _UNREAD_NO_BLOCK)],
            id="an-unlabelled-item-without-a-block-is-named",
        ),
        pytest.param(
            _DAMAGED_CARD,
            ["idea"],
            True,
            [_unread(3, "Odd", _UNREAD_DAMAGED)],
            id="an-idea-with-a-damaged-block-is-named",
        ),
        pytest.param(_DAMAGED_CARD, [], False, [], id="a-non-members-item-is-not-named"),
        pytest.param(
            _DAMAGED_CARD.replace("bogus = 1\n", 'bogus = 1\nsize = "XXL"\n'),
            [],
            True,
            [_unread(3, "Odd", "body malformed: size: size must be S, M, or L")],
            id="a-body-with-two-defects-gives-the-first-one-s-sentence",
        ),
        pytest.param(
            complete_contract("Work."), [], True, [], id="a-readable-item-leaves-the-list-empty"
        ),
    ],
)
def test_unread_items_names_the_open_member_items_whose_body_does_not_read(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    item_body: str,
    labels: list[str],
    member: bool,
    unread: list[dict[str, object]],
) -> None:
    """Spec: MCP-171, MCP-172, MCP-173"""
    checkout = board_checkout(root / "a")
    checkout.put_item(3, item_body, title="Odd", labels=labels, author_is_member=member)

    result = _read(monkeypatch)

    [entry] = result["structuredContent"]["repositories"]
    assert entry["unread_items"] == unread


@pytest.mark.parametrize(
    ("item_body", "labels", "reason"),
    [
        pytest.param(
            complete_contract("Work.", wait=_ROTATE),
            [workboard.NEEDS_OPERATOR_LABEL],
            "body malformed: step: step is required when wait names operator",
            id="without-a-step-table",
        ),
        pytest.param(
            with_hand_written_step(complete_contract("Work.", wait=_ROTATE), _ACTIONS_STEP),
            [],
            "body malformed: step.paste: step.paste must be a non-empty string",
            id="with-an-actions-table",
        ),
    ],
)
def test_an_operator_wait_without_a_paste_table_is_named_unread_and_is_no_step(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    item_body: str,
    labels: list[str],
    reason: str,
) -> None:
    """Spec: MCP-71, MCP-171, MCP-172"""
    checkout = board_checkout(root / "a")
    checkout.put_item(4, item_body, title="Key", labels=labels)

    result = _read(monkeypatch)

    [entry] = result["structuredContent"]["repositories"]
    assert entry["unread_items"] == [_unread(4, "Key", reason)]
    assert entry["steps"] == []


def test_the_repository_s_configured_idea_label_marks_the_ideas(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-173"""
    checkout = board_checkout(root / "a")
    write_repository_config(checkout.directory, 'idea_label = "seed"\n')
    checkout.put_item(8, "Prose.", title="Default", labels=["idea"])
    checkout.put_item(5, "Prose.", title="Seed", labels=["Seed"])
    checkout.put_item(2, "Prose.", title="Plain")

    result = _read(monkeypatch)

    [entry] = result["structuredContent"]["repositories"]
    assert entry["unread_items"] == [
        _unread(2, "Plain", _UNREAD_NO_BLOCK),
        _unread(8, "Default", _UNREAD_NO_BLOCK),
    ]


def test_an_item_the_state_ref_store_set_aside_is_named(
    fleet: Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-171, MCP-172"""
    checkout = fleet.add("a", FakeForge(), 'storage = "state-ref"\ncanonical_remote = "origin"\n')
    push_item_tree(
        fleet.bare_parent / "a.git",
        checkout,
        {
            "aco-000001.md": complete_contract("Work.").encode(),
            "aco-000002.md": state_ref_body("Fine.").encode(),
        },
    )

    [result] = serve_mcp(monkeypatch, call_line(1), run_context=None)

    [entry] = result["structuredContent"]["repositories"]
    assert entry["unread_items"] == [
        _unread(1, "aco-000001", "body malformed: record: no [record] table")
    ]


@pytest.mark.parametrize("tool", ["read_inbox", "read_startable", "read_attempts"])
def test_an_unreadable_checkout_names_its_repository_or_null_where_origin_cannot_be_read(
    root: Path, monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    """Spec: MCP-174"""
    repository_with_card(root / "a", 7, "A")
    unreadable_checkout(root / "b", "https://github.com/board-forge/b")
    lost = unreadable_checkout(root / "c", "https://github.com/board-forge/c")
    real_git(lost, "remote", "remove", "origin")

    _, [answer] = run_mcp(monkeypatch, call_line(1, tool))

    assert [
        entry["repository"] for entry in answer["result"]["structuredContent"]["unreadable"]
    ] == ["board-forge/b", None]
