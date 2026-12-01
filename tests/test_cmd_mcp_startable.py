"""`aco mcp`'s `read_startable` tool (`specs/mcp.spec.md`) against `aco board --json`
(`specs/board.spec.md`), both run through the real CLI over real checkouts with bare
remotes under one configured root; the forge is the only fake."""

import json
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from audit_world import entry_toml
from board_fixtures import (
    OPERATOR_WAIT,
    block_dependency,
    board_issue,
    complete_contract,
    container_with_children,
    slice_entries,
)
from cli_fixtures import init_bare_repository, real_git, run_cli, set_git_identity
from discovery_fixtures import discovered_checkout, unreadable_checkout
from github_fixtures import FakeForge
from mcp_lines import call_line, serve_mcp

from aco import forge, github, protocol, workboard
from aco.body import ItemKind

pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")

_READ_STARTABLE = call_line(1, "read_startable")
_FORGE_DOWN = "the forge is down"


@dataclass
class _DownForge(FakeForge):
    def list_open_board_issues(self) -> tuple[workboard.Issue, ...]:
        raise protocol.ClaimError(_FORGE_DOWN)


@dataclass
class _Fleet:
    """The repositories under the configured root, each a real checkout with its own
    bare remote and the fake forge that answers for it."""

    root: Path
    bare_parent: Path
    forges: dict[str, FakeForge] = field(default_factory=dict)

    def add(self, name: str, fake: FakeForge, board_config: str = "") -> Path:
        self.forges[f"example/{name}"] = fake
        return discovered_checkout(
            self.root / name,
            f"https://github.com/example/{name}",
            init_bare_repository(self.bare_parent / f"{name}.git"),
            board_config,
        )

    def refs(self) -> list[str]:
        return [
            real_git(directory, "for-each-ref").stdout
            for directory in (*self.root.iterdir(), *self.bare_parent.iterdir())
            if directory.is_dir()
        ]

    def aco_files(self) -> list[Path]:
        """Every file aco keeps inside the checkouts' git directories."""
        return sorted(path for path in self.root.glob("*/.git/aco/**/*") if path.is_file())


@pytest.fixture
def fleet(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Fleet:
    set_git_identity(monkeypatch)
    bare_parent = tmp_path / "remotes"
    bare_parent.mkdir()
    world = _Fleet(root, bare_parent)

    def forge_of(repository: forge.RepositoryId) -> FakeForge:
        return world.forges[repository.path]

    monkeypatch.setattr(github, "GitHubForge", forge_of)
    return world


def _work() -> FakeForge:
    return FakeForge(
        board_issues=(board_issue(7, "Work", complete_contract("Do the work.")),),
    )


def _busy() -> FakeForge:
    return FakeForge(
        board_issues=(
            board_issue(7, "Work", complete_contract("Do the work.", size="M")),
            board_issue(8, "Urgent work", complete_contract("Do it first."), labels=("p1",)),
            board_issue(
                9,
                "Epic",
                complete_contract("Cut it.", slice=slice_entries("First slice", "Second slice")),
                kind=ItemKind.CONTAINER,
                children_closed=0,
                children_total=0,
            ),
        ),
    )


def _uncut_container(
    number: int,
    title: str,
    wait: dict[str, date] | dict[str, Any] | None = None,
    slice_title: str = "First slice",
    labels: tuple[str, ...] = (),
) -> workboard.Issue:
    entries = slice_entries(slice_title)
    contract = (
        complete_contract("Cut it.", slice=entries)
        if wait is None
        else complete_contract("Cut it.", slice=entries, wait=wait)
    )
    return board_issue(
        number,
        title,
        contract,
        labels=labels,
        kind=ItemKind.CONTAINER,
        children_closed=0,
        children_total=0,
    )


def _held_container_forges() -> dict[str, FakeForge]:
    """One forge per hold: container 10 is free, container 11 is held for the named reason."""
    free = _uncut_container(10, "Free")
    waiting = _uncut_container(
        11, "Held", wait={"until": date(2099, 1, 1), "since": date(2026, 11, 1)}
    )
    operator_wait = _uncut_container(11, "Held", wait=OPERATOR_WAIT)
    idea = _uncut_container(11, "Held", labels=(workboard.DEFAULT_IDEA_LABEL,))
    malformed = board_issue(
        11,
        "Held",
        complete_contract("Cut it.", slice=slice_entries("First slice"), whole="x" * 513),
        kind=ItemKind.CONTAINER,
        children_closed=0,
        children_total=0,
    )
    return {
        "future-until-wait": FakeForge(board_issues=(free, waiting)),
        "operator-wait": FakeForge(board_issues=(free, operator_wait)),
        "idea": FakeForge(board_issues=(free, idea)),
        "malformed-body": FakeForge(board_issues=(free, malformed)),
        "open-blocker": FakeForge(
            board_issues=(free, replace(_uncut_container(11, "Held"), blocked_by_count=1)),
            board_dependencies={11: (block_dependency(99),)},
        ),
        "open-child": FakeForge(
            board_issues=(free, replace(_uncut_container(11, "Held"), children_total=1)),
            children={11: (workboard.ChildItem(14, workboard.ChildState.OPEN, "Open child"),)},
        ),
    }


def _board_ready_now(
    directory: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> list[dict[str, Any]]:
    """What `aco board --json` lists as `ready_now` run in `directory`."""
    monkeypatch.chdir(directory)
    return json.loads(run_cli(["board", "--json"], capsys).stdout)["ready_now"]


def _read_startable(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    [answer] = serve_mcp(monkeypatch, _READ_STARTABLE, run_context=None)
    result = answer["result"]
    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


def _by_repository(structured: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["repository"]: entry for entry in structured["repositories"]}


def test_every_startable_item_is_listed_in_rank_order_and_an_empty_board_answers_empty_lists(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: MCP-95, MCP-96"""
    busy = fleet.add("busy", _busy())
    fleet.add("idle", FakeForge())
    ready_now = _board_ready_now(busy, monkeypatch, capsys)

    structured = _read_startable(monkeypatch)

    answered = _by_repository(structured)
    assert structured["root"] == str(fleet.root)
    assert [item["number"] for item in answered["example/busy"]["startable"]] == [
        item["number"] for item in ready_now
    ]
    assert len(ready_now) > 1
    assert {
        "number": 7,
        "title": "Work",
        "kind": None,
        "size": "M",
        "priority_bucket": "unlabelled",
        "next": "Do the work.",
        "caller": None,
    } in answered["example/busy"]["startable"]
    assert answered["example/idle"] == {
        "repository": "example/idle",
        "startable": [],
        "uncut": [],
        "audits_due": [],
    }
    assert structured["unreadable"] == []


def test_a_container_with_uncut_slices_and_a_due_audit_are_named(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-97"""
    fleet.add("busy", _busy(), entry_toml())

    answered = _by_repository(_read_startable(monkeypatch))["example/busy"]

    assert answered["uncut"] == [
        {"item": 9, "index": 1, "title": "First slice", "rows": 2, "caller": None}
    ]
    assert answered["audits_due"] == ["scenario"]


def test_a_startable_row_and_an_uncut_row_carry_the_kind_of_their_item_or_container(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-147, MCP-148 -- a typed and an untyped item, a child of a typed container,
    a typed and an untyped container."""
    typed_work = board_issue(7, "Typed", complete_contract("Do it.", caller={"kind": "operator"}))
    plain_work = board_issue(8, "Plain", complete_contract("Do it too."))
    typed_epic = replace(
        _uncut_container(9, "Typed epic"),
        body=complete_contract(
            "Cut it.", slice=slice_entries("First slice"), caller={"kind": "operator"}
        ),
    )
    plain_epic = _uncut_container(10, "Plain epic")
    parent, parent_children = container_with_children(
        11, closed=0, open_children=(12,), body=complete_contract("Cut.", caller={"kind": "ruling"})
    )
    inheriting_work = board_issue(12, "Inheriting", complete_contract("Do it as well."))
    fleet.add(
        "typed",
        FakeForge(
            board_issues=(
                typed_work,
                plain_work,
                typed_epic,
                plain_epic,
                replace(parent, author_is_member=True),
                inheriting_work,
            ),
            children={11: parent_children},
        ),
    )

    answered = _by_repository(_read_startable(monkeypatch))["example/typed"]

    assert {row["number"]: row["caller"] for row in answered["startable"]} == {
        7: "operator",
        8: None,
        12: "ruling",
    }
    assert {row["item"]: row["caller"] for row in answered["uncut"]} == {9: "operator", 10: None}


@pytest.mark.parametrize("hold", _held_container_forges())
def test_uncut_lists_only_the_containers_next_would_cut(
    hold: str, fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-97"""
    fleet.add("held", _held_container_forges()[hold])

    answered = _by_repository(_read_startable(monkeypatch))["example/held"]

    assert answered["uncut"] == [
        {"item": 10, "index": 1, "title": "First slice", "rows": 1, "caller": None}
    ]


def test_a_repository_whose_board_is_refused_is_unavailable_with_the_sentence_beside_the_others(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-98"""
    fleet.add("down", _DownForge())
    fleet.add("ready", _work())

    structured = _read_startable(monkeypatch)

    assert [
        (entry["repository"], entry.get("unavailable"), "startable" in entry)
        for entry in structured["repositories"]
    ] == [("example/down", _FORGE_DOWN, False), ("example/ready", None, True)]


def test_a_checkout_discovery_cannot_read_is_listed_as_unreadable(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-95"""
    fleet.add("ready", _work())
    broken = unreadable_checkout(fleet.root / "broken", "https://github.com/example/broken.git")

    structured = _read_startable(monkeypatch)

    assert [entry["directory"] for entry in structured["unreadable"]] == [str(broken)]
    assert [entry["repository"] for entry in structured["repositories"]] == ["example/ready"]


def test_reading_writes_nothing_and_a_repeat_answers_the_same(
    fleet: _Fleet, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-95"""
    busy = _busy()
    fleet.add("busy", busy)
    refs_before = fleet.refs()

    first = _read_startable(monkeypatch)
    second = _read_startable(monkeypatch)

    assert fleet.refs() == refs_before
    assert fleet.aco_files() == []
    assert (busy.body_writes, busy.added_labels, busy.created_issues) == ([], [], [])
    assert second == first
