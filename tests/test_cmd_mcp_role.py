"""The role a session names in `ACO_ROLE` (`specs/mcp.spec.md`, MCP-104 to MCP-109): `ask`
and `step` store it as `asked_by`, `read_inbox` lists it, and a session that names none, or an
invalid one, stores nothing."""

import json
import sys
from collections.abc import Callable
from typing import Any, cast

import board_forge
import pytest
import relay_world
from mcp_lines import (
    CHILD_PROGRAM,
    ask_line,
    call_line,
    child_environment,
    run_mcp,
    step_line,
)

from aco import body
from aco.cmd_mcp import ROLE_ENV

TITLE = "Rotate the deploy key"

pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")


@pytest.fixture(autouse=True)
def _no_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ROLE_ENV, raising=False)


def _as(monkeypatch: pytest.MonkeyPatch, role: str | None) -> Callable[[], None]:
    """The step of a session that changes the role it names, or none, between two calls."""

    def name_the_role() -> None:
        if role is None:
            monkeypatch.delenv(ROLE_ENV, raising=False)
        else:
            monkeypatch.setenv(ROLE_ENV, role)

    return name_the_role


def _results(replies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [reply["result"] for reply in replies]


def _step_table(forge: board_forge.BoardForge, item: int) -> dict[str, object]:
    return cast("dict[str, object]", body.locate_block(forge.stored_body(item)).data["step"])


def test_an_ask_stores_the_role_after_asked_on_and_the_card_hash_is_the_one_without_it(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-104, MCP-106"""
    here.put_item(2, board_forge.item_body(), title="Second")

    _, replies = run_mcp(
        monkeypatch,
        _as(monkeypatch, "chief"),
        ask_line(1, item=1),
        _as(monkeypatch, None),
        ask_line(2, item=2),
        call_line(3),
    )

    [with_role, without_role, inbox] = _results(replies)
    asked, plain = here.stored_entries(1)[-1], here.stored_entries(2)[-1]
    keys = list(asked)
    assert (asked["asked_by"], plain.get("asked_by")) == ("chief", None)
    assert keys[keys.index("asked_on") + 1] == "asked_by"
    hashes = [
        result["structuredContent"]["line"]["card_hash"] for result in (with_role, without_role)
    ]
    assert hashes[0] == hashes[1]
    items = inbox["structuredContent"]["repositories"][0]["items"]
    [item] = [item for item in items if item["number"] == 1]
    assert [line.get("asked_by") for line in item["lines"]] == [None, "chief"]


def test_the_same_card_asked_again_by_another_role_writes_nothing_and_answers_the_standing_line(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-106"""

    _, replies = run_mcp(
        monkeypatch,
        _as(monkeypatch, "chief"),
        ask_line(1),
        _as(monkeypatch, "scribe"),
        ask_line(2),
    )

    [_, again] = _results(replies)
    assert again["structuredContent"]["written"] is False
    assert again["structuredContent"]["line"]["asked_by"] == "chief"
    assert here.stored_entries(1)[-1]["asked_by"] == "chief"
    assert here.body_writes() == [1]


@pytest.mark.parametrize("named", [None, ""], ids=["unset", "empty"])
def test_a_session_naming_no_role_stores_none_and_the_inbox_lists_none(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch, named: str | None
) -> None:
    """Spec: MCP-104, MCP-107, MCP-109"""
    _, replies = run_mcp(
        monkeypatch,
        _as(monkeypatch, named),
        ask_line(1),
        step_line(2),
        call_line(3),
    )

    [*_, inbox] = _results(replies)
    [repository] = inbox["structuredContent"]["repositories"]
    assert "asked_by" not in here.stored_entries(1)[-1]
    assert "asked_by" not in _step_table(here, 1)
    assert [line.get("asked_by") for line in repository["items"][0]["lines"]] == [None, None]
    assert ["asked_by" in step for step in repository["steps"]] == [False]


@pytest.mark.parametrize(
    "role",
    [" chief", "chief ", "two\nlines", "x" * 513],
    ids=["leading-space", "trailing-space", "two-lines", "over-512-characters"],
)
def test_an_invalid_role_is_a_tool_error_naming_the_variable_and_writes_nothing(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    """Spec: MCP-105"""
    _, replies = run_mcp(monkeypatch, _as(monkeypatch, role), ask_line(1), step_line(2))

    refused = _results(replies)
    assert [result["isError"] for result in refused] == [True, True]
    assert [ROLE_ENV in result["content"][0]["text"] for result in refused] == [True, True]
    assert (here.body_writes(), here.stored_item(1).labels) == ([], [])


def test_a_step_stores_the_role_on_an_item_and_on_a_new_item_and_the_inbox_lists_it(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-107, MCP-109"""
    _, replies = run_mcp(
        monkeypatch,
        _as(monkeypatch, "chief"),
        step_line(1),
        step_line(2, item=None, title=TITLE),
        call_line(3),
    )

    [*_, inbox] = _results(replies)
    [repository] = inbox["structuredContent"]["repositories"]
    assert [_step_table(here, item)["asked_by"] for item in (1, 2)] == ["chief", "chief"]
    assert [step["asked_by"] for step in repository["steps"]] == ["chief", "chief"]


@pytest.mark.parametrize(
    ("later", "kept"),
    [(None, None), ("scribe", "scribe")],
    ids=["names-none-drops-the-stored-role", "names-another-replaces-it"],
)
def test_a_step_marked_again_stores_only_the_role_its_caller_names(
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
    later: str | None,
    kept: str | None,
) -> None:
    """Spec: MCP-108"""
    run_mcp(
        monkeypatch,
        _as(monkeypatch, "chief"),
        step_line(1),
        _as(monkeypatch, later),
        step_line(2, purpose="Why it must be done again."),
    )

    table = _step_table(here, 1)
    assert (table.get("asked_by"), table["purpose"]) == (kept, "Why it must be done again.")


def test_a_session_started_with_a_role_stores_it_through_ask_and_step_over_stdio(
    here: board_forge.BoardForge,
) -> None:
    """Spec: MCP-104, MCP-106, MCP-107, MCP-109 -- `aco mcp` as the host starts it."""
    command = [sys.executable, "-c", CHILD_PROGRAM]
    asked = json.loads(ask_line(1))["params"]
    marked = json.loads(step_line(2))["params"]
    listed = json.loads(call_line(3))["params"]

    with relay_world.started(command, child_environment({ROLE_ENV: "chief"})) as session:
        answers = [
            session.ask(request_id, "tools/call", params)["result"]
            for request_id, params in ((1, asked), (2, marked), (3, listed))
        ]
        exit_code, stderr = session.finish()

    inbox = answers[2]["structuredContent"]["repositories"][0]
    assert [answer["isError"] for answer in answers] == [False, False, False]
    assert (exit_code, stderr) == (0, "")
    assert here.stored_entries(1)[-1]["asked_by"] == "chief"
    assert _step_table(here, 1)["asked_by"] == "chief"
    assert [line.get("asked_by") for line in inbox["items"][0]["lines"]] == [None, "chief"]
    assert [step["asked_by"] for step in inbox["steps"]] == ["chief"]
