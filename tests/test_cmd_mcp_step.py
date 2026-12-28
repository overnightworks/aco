"""`aco mcp`'s step tool (`docs/specs/mcp.spec.md`) through `cli.main(["mcp", "--direct"])` over the
board's test forge: marking an item, opening one, finding the one a failed call
left, and what each refusal and each failure after a write leaves behind."""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import board_forge
import pytest
from board_fixtures import OPERATOR_STEP, complete_contract, write_repository_config
from cli_fixtures import run_cli
from discovery_fixtures import BoardUnit
from fail_once import fail_once
from mcp_echoes import rpc_request, serve
from mcp_lines import STEP, call_line, result_text, serve_mcp, step_line

from aco import board_address, body, forge, item_step, items, protocol, workboard

TITLE = "Rotate the deploy key"
_LABEL = workboard.NEEDS_OPERATOR_LABEL
_WRITES = (
    board_forge.ForgeOperation.WRITE_BODY,
    board_forge.ForgeOperation.CREATE_ISSUE,
    board_forge.ForgeOperation.ADD_LABEL,
)


pytestmark = [
    pytest.mark.usefixtures("config_file", "isolated_global_git_config"),
    pytest.mark.integration,
]


def _inbox_line(request_id: int) -> str:
    return call_line(request_id, "read_inbox", {})


def _steps_of(inbox: dict[str, Any]) -> list[dict[str, Any]]:
    return inbox["structuredContent"]["repositories"][0]["steps"]


def _witness_lock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, operation: str) -> list[bool]:
    """Whether the item lock is held at each call of `operation` on the forge."""
    real: Callable[..., None] = getattr(board_forge.BoardForge, operation)
    held: list[bool] = []

    def witnessed(self: board_forge.BoardForge, *args: object, **kwargs: object) -> None:
        held.append(board_forge.item_lock_is_held(tmp_path))
        real(self, *args, **kwargs)

    monkeypatch.setattr(board_forge.BoardForge, operation, witnessed)
    return held


def test_a_step_on_an_item_is_one_body_write_then_one_label_both_in_the_items_turn(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: MCP-66, MCP-67, MCP-39, MCP-94, MCP-44, MCP-46"""
    here.put_item(1, complete_contract("S1 Prepare the vault.\nS2 Rotate the key."), title="Key")
    before = body.locate_block(here.stored_body(1)).data
    lock_held_at_body = _witness_lock(monkeypatch, tmp_path, "update_item_body")
    lock_held_at_label = _witness_lock(monkeypatch, tmp_path, "add_label")

    marked, inbox = serve_mcp(monkeypatch, step_line(1), _inbox_line(2))

    assert marked["isError"] is False
    assert json.loads(result_text(marked)) == marked["structuredContent"]
    assert marked["structuredContent"] == {
        "repository": "board-forge/here",
        "item": 1,
        "step": STEP,
        "created": False,
        "link": None,
    }
    stored = body.locate_block(here.stored_body(1)).data
    assert stored["next"] == before["next"]
    assert stored["wait"] == {"operator": STEP, "since": board_forge.RULING_DAY}
    assert here.stored_item(1).labels == [_LABEL]
    assert here.logged(_WRITES) == [("update_item_body", 1), ("add_label", 1)]
    assert (lock_held_at_body, lock_held_at_label) == ([True], [True])
    assert _steps_of(inbox) == [
        {
            "number": 1,
            "title": "Key",
            "step": STEP,
            "since": board_forge.RULING_DAY.isoformat(),
            "url": "https://github.com/board-forge/here/issues/1",
            "purpose": "The old key must not outlive the rotation.",
            "paste": "make rotate",
            "paste_kind": "command",
            "expected": "The vault shows a new key.",
        }
    ]


def test_the_same_call_again_writes_no_body_and_calls_the_label_again(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-69"""
    first, again = serve_mcp(monkeypatch, step_line(1), step_line(2))

    assert again["structuredContent"] == first["structuredContent"]
    assert here.logged(_WRITES) == [("update_item_body", 1), ("add_label", 1), ("add_label", 1)]
    assert here.stored_item(1).labels == [_LABEL]


def test_a_call_with_other_fields_rewrites_the_step_table_and_keeps_the_rest_of_the_block(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-69"""
    other = step_line(2, paste="make rotate-again", purpose="Why.")

    serve_mcp(monkeypatch, step_line(1), other)

    stored = body.locate_block(here.stored_body(1)).data
    assert stored["step"] == {
        "purpose": "Why.",
        "paste": "make rotate-again",
        "expected": "The vault shows a new key.",
    }
    assert stored["wait"] == {"operator": STEP, "since": board_forge.RULING_DAY}
    assert here.logged(_WRITES) == [
        ("update_item_body", 1),
        ("add_label", 1),
        ("update_item_body", 1),
        ("add_label", 1),
    ]


def test_a_step_replaces_a_standing_table_and_keeps_the_day_the_wait_began(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-66, MCP-67"""
    standing = {"purpose": "Why.", "paste": "make old", "expected": "See it."}
    wait = {"operator": "Another step.", "since": date(2026, 8, 1)}
    here.put_item(1, complete_contract("S1 Prepare.", wait=wait, step=standing), title="Key")

    serve_mcp(monkeypatch, step_line(1))

    stored = body.locate_block(here.stored_body(1)).data
    assert stored["step"] == {
        "purpose": "The old key must not outlive the rotation.",
        "paste": "make rotate",
        "expected": "The vault shows a new key.",
    }
    assert stored["wait"] == {"operator": STEP, "since": date(2026, 8, 1)}


def test_a_step_without_a_purpose_is_a_tool_error_naming_it_and_writes_nothing(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    [result] = serve_mcp(monkeypatch, step_line(1, purpose=None))

    assert result["isError"] is True
    assert "purpose" in result_text(result)
    assert here.logged(_WRITES) == []


def test_a_title_opens_a_labelled_task_whose_body_is_complete_and_the_inbox_lists_it(
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """MCP-47."""
    opened, inbox = serve_mcp(monkeypatch, step_line(1, item=None, title=TITLE), _inbox_line(2))

    created = here.stored_item(2)
    monkeypatch.chdir(here.directory)
    checked = run_cli(["check", "-", "--json"], capsys, stdin=created.body)
    data = body.locate_block(created.body).data
    assert opened["structuredContent"] == {
        "repository": "board-forge/here",
        "item": 2,
        "step": STEP,
        "created": True,
        "link": None,
    }
    assert (created.title, created.kind, created.labels) == (TITLE, "task", [_LABEL])
    assert (checked.status, json.loads(checked.stdout)["ok"]) == (0, True)
    assert data["next"] == item_step.NEXT_OF_STEP_ITEM
    assert data["wait"] == {"operator": STEP, "since": board_forge.RULING_DAY}
    assert board_forge.RULING_DAY.isoformat() in str(data["now"])
    assert here.logged(_WRITES) == [("create_issue", 2), ("add_label", 2)]
    assert data["step"] == {
        "purpose": "The old key must not outlive the rotation.",
        "paste": "make rotate",
        "expected": "The vault shows a new key.",
    }
    assert [step["number"] for step in _steps_of(inbox)] == [2]


def test_the_same_title_call_again_opens_no_second_item_and_calls_the_label_again(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, again = serve_mcp(
        monkeypatch, step_line(1, item=None, title=TITLE), step_line(2, item=None, title=TITLE)
    )

    assert first["structuredContent"]["created"] is True
    assert again["structuredContent"] == {**first["structuredContent"], "created": False}
    assert here.logged(_WRITES) == [("create_issue", 2), ("add_label", 2), ("add_label", 2)]


def _waiting_on(step: str) -> str:
    """A complete body whose block waits on the operator for `step`."""
    wait = {"operator": step, "since": board_forge.RULING_DAY}
    return complete_contract(
        "S1 Prepare the vault.\nS2 Rotate the key.", wait=wait, step=OPERATOR_STEP
    )


def _standing(
    number: int, step: str = STEP, *, member: bool = True
) -> dict[int, board_forge.StoredItem]:
    return {number: board_forge.StoredItem(TITLE, _waiting_on(step), author_is_member=member)}


@pytest.mark.parametrize(
    ("standing", "title_given", "expected_item", "created"),
    [
        pytest.param(_standing(2), TITLE, 2, False, id="same-title-and-step-without-the-label"),
        pytest.param(_standing(2), f"  {TITLE}\n", 2, False, id="padded-title"),
        pytest.param(_standing(2, f"  {STEP}\n"), TITLE, 2, False, id="hand-written-padded-wait"),
        pytest.param(
            {**_standing(2), **_standing(4), **_standing(3)}, TITLE, 4, False, id="highest"
        ),
        pytest.param(_standing(2, "Another step."), TITLE, 3, True, id="same-title-another-step"),
        pytest.param(
            {2: board_forge.StoredItem("Another title", _waiting_on(STEP))},
            TITLE,
            3,
            True,
            id="same-step-another-title",
        ),
        pytest.param(_standing(2, member=False), TITLE, 3, True, id="a-non-members-item"),
        pytest.param(
            {2: board_forge.StoredItem(TITLE, complete_contract(STEP))},
            TITLE,
            3,
            True,
            id="the-step-only-in-next",
        ),
        pytest.param(
            {
                2: board_forge.StoredItem(
                    TITLE,
                    complete_contract(
                        "Rotate.", wait={"operator": STEP, "since": board_forge.RULING_DAY}
                    ),
                )
            },
            TITLE,
            3,
            True,
            id="the-step-without-its-table",
        ),
        pytest.param(
            {2: board_forge.StoredItem(TITLE, "no block here")}, TITLE, 3, True, id="unreadable"
        ),
    ],
)
def test_the_lookup_marks_the_item_a_member_wrote_with_that_title_and_step_or_opens_one(
    standing: dict[int, board_forge.StoredItem],
    title_given: str,
    expected_item: int,
    created: bool,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MCP-48."""
    for number, item in standing.items():
        here.put_item(number, item.body, title=item.title, author_is_member=item.author_is_member)
    unmarked = {number: here.stored_item(number) for number in standing if number != expected_item}

    [result] = serve_mcp(monkeypatch, step_line(1, item=None, title=title_given))

    assert result["structuredContent"]["item"] == expected_item
    assert result["structuredContent"]["created"] is created
    assert here.stored_item(expected_item).labels == [_LABEL]
    assert [name for name, _ in here.logged(_WRITES)].count("create_issue") == int(created)
    assert {number: here.stored_item(number) for number in unmarked} == unmarked


def test_a_title_with_another_step_leaves_the_first_item_as_it_was(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    here.put_item(2, _waiting_on("Another step."), title=TITLE)
    before = here.stored_item(2)

    serve_mcp(monkeypatch, step_line(1, item=None, title=TITLE))

    assert here.stored_item(2) == before


@pytest.mark.parametrize(
    ("rewritten_title", "rewritten_step"),
    [
        pytest.param(TITLE, "Another step.", id="step-changed"),
        pytest.param("Another title", STEP, id="title-changed"),
    ],
)
def test_an_item_another_session_changed_after_the_lookup_is_not_overwritten(
    rewritten_title: str,
    rewritten_step: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    here.put_item(2, _waiting_on(STEP), title=TITLE)
    real = board_forge.BoardForge.list_open_board_issues

    def listing_before_the_rewrite(self: board_forge.BoardForge) -> object:
        earlier = real(self)
        here.put_item(2, _waiting_on(rewritten_step), title=rewritten_title)
        return earlier

    monkeypatch.setattr(
        board_forge.BoardForge, "list_open_board_issues", listing_before_the_rewrite
    )

    [result] = serve_mcp(monkeypatch, step_line(1, item=None, title=TITLE))

    assert result["structuredContent"]["item"] == 3
    assert result["structuredContent"]["created"] is True
    assert here.stored_item(2).title == rewritten_title
    assert here.stored_item(2).body == _waiting_on(rewritten_step)


@pytest.mark.parametrize("arrange", ["close", "stranger", "missing", "malformed", "unknown"])
def test_a_refused_target_is_a_tool_error_with_its_sentence_and_writes_nothing(
    arrange: str, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-50."""
    changes: dict[str, object] = {}
    match arrange:
        case "close":
            here.close_item(1)
        case "stranger":
            here.put_item(1, here.stored_body(1), author_is_member=False)
        case "missing":
            changes = {"item": 9}
        case "malformed":
            here.put_item(1, "no block in this body")
        case _:
            changes = {"repository": "board-forge/nowhere"}

    [result] = serve_mcp(monkeypatch, step_line(1, **changes))

    assert result["isError"] is True
    assert result_text(result)
    assert here.logged(_WRITES) == []


@pytest.mark.parametrize(
    ("changes", "item_reference"),
    [
        pytest.param({}, items.item_label(1, body.Storage.STATE_REF), id="item"),
        pytest.param({"item": None, "title": TITLE}, "<item>", id="title"),
    ],
)
def test_a_state_ref_repository_refuses_before_any_lookup_or_write(
    changes: dict[str, object],
    item_reference: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-51"""
    write_repository_config(here.directory, 'storage = "state-ref"\n')

    [result] = serve_mcp(monkeypatch, step_line(1, **changes))

    assert result["isError"] is True
    assert "wait and step table" in result_text(result)
    assert f"aco item edit {item_reference} --base <body_hash>" in result_text(result)
    assert here.request_log() == ()


@pytest.mark.parametrize(
    "check_answer",
    [
        pytest.param(forge.ForgeBodyNotVerifiedError(1, "timeout"), id="not-verified"),
        pytest.param(
            forge.ForgeBodyOverwrittenError(1, "2026-01-01T00:00:00Z", "someone", kept=True),
            id="overwritten-kept",
        ),
        pytest.param(
            forge.ForgeBodyOverwrittenError(1, "2026-01-01T00:00:00Z", "someone", kept=False),
            id="overwritten-lost",
        ),
    ],
)
def test_a_body_check_that_fails_is_the_calls_error_and_a_repeat_sets_the_label(
    check_answer: forge.ForgeBodyOverwrittenError | forge.ForgeBodyNotVerifiedError,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MCP-52."""
    here.answer_next_write(check_answer)

    [failed] = serve_mcp(monkeypatch, step_line(1))

    assert (failed["isError"], result_text(failed)) == (True, str(check_answer))
    assert here.logged(_WRITES) == [("update_item_body", 1)]

    [repeated] = serve_mcp(monkeypatch, step_line(2))

    assert repeated["isError"] is False
    stored = body.locate_block(here.stored_body(1)).data
    assert stored["wait"] == {"operator": STEP, "since": board_forge.RULING_DAY}
    assert here.stored_item(1).labels == [_LABEL]


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(forge.ForgeError("HTTP 403: forbidden"), id="forge-error"),
        pytest.param(
            forge.ForgeMalformedResponseError("HTTP 403: forbidden"), id="answer-without-label"
        ),
        pytest.param(protocol.ClaimError("HTTP 403: forbidden"), id="gh-did-not-start"),
    ],
)
def test_a_failed_label_after_the_body_says_the_step_stands_and_a_repeat_sets_the_label(
    error: protocol.ClaimError, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MCP-53."""
    fail_once(monkeypatch, "add_label", error, after_real_call=False)

    failed, repeated = serve_mcp(monkeypatch, step_line(1), step_line(2))

    assert failed["isError"] is True
    assert "HTTP 403: forbidden" in result_text(failed)
    assert "label" in result_text(failed)
    assert repeated["isError"] is False
    assert here.stored_item(1).labels == [_LABEL]
    assert [operation for operation, _ in here.logged(_WRITES)].count("update_item_body") == 1


@pytest.mark.parametrize(
    ("operation", "error", "after_real_call", "names_the_item"),
    [
        pytest.param("add_label", forge.ForgeError("HTTP 403: forbidden"), False, True, id="label"),
        pytest.param(
            "create_issue",
            forge.ForgeIssueTypeNotSetError(created=2, type_name="Task"),
            True,
            True,
            id="type-not-set",
        ),
        pytest.param(
            "create_issue", forge.ForgeError("connection reset"), True, False, id="answer-lost"
        ),
    ],
)
def test_a_failure_after_the_item_exists_is_finished_by_the_same_call_without_a_second_item(
    operation: str,
    error: protocol.ClaimError,
    after_real_call: bool,
    names_the_item: bool,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MCP-53, MCP-54."""
    fail_once(monkeypatch, operation, error, after_real_call=after_real_call)
    line = step_line(1, item=None, title=TITLE)

    failed, repeated = serve_mcp(monkeypatch, line, line)

    assert failed["isError"] is True
    assert str(error) in result_text(failed)
    assert ("#2" in result_text(failed)) is names_the_item
    assert repeated["structuredContent"]["item"] == 2
    assert here.stored_item(2).labels == [_LABEL]
    assert [operation for operation, _ in here.logged(_WRITES)].count("create_issue") == 1


@pytest.mark.parametrize(
    ("line", "item"),
    [
        pytest.param(step_line(1), 1, id="marked-item"),
        pytest.param(step_line(1, item=None, title=TITLE), 2, id="opened-item"),
    ],
)
def test_a_step_answers_the_link_that_opens_it_on_the_board(
    here: board_forge.BoardForge,
    board_unit: BoardUnit,
    monkeypatch: pytest.MonkeyPatch,
    line: str,
    item: int,
) -> None:
    """Spec: MCP-79, ABRD-187"""
    here.put_item(1, complete_contract("S1 Prepare the vault."), title="Key")

    [marked] = serve_mcp(monkeypatch, line)

    assert marked["structuredContent"]["link"] == (
        f"http://127.0.0.1:{board_unit.port}/#t={board_unit.token}&s=board-forge/here/{item}"
    )


@pytest.mark.parametrize(
    "paste",
    [
        pytest.param(f"http://127.0.0.1:8765/#t={'t' * 43}", id="a-link"),
        pytest.param(f"xdg-open 'http://localhost:8765/#t={'t' * 43}'", id="a-command"),
    ],
)
def test_a_paste_with_a_tokened_address_is_refused_before_any_read(
    paste: str, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-170, OUT-22"""
    [result] = serve_mcp(monkeypatch, step_line(1, paste=paste))

    assert (result["isError"], result_text(result)) == (True, board_address.TOKENED_ADDRESS_REFUSAL)
    assert here.request_log() == ()


@pytest.mark.parametrize("name", ["ask", "step"])
def test_a_tool_that_answers_a_link_says_it_carries_the_token_and_is_for_chat_only(
    name: str,
) -> None:
    """Spec: MCP-170"""
    tools = serve(rpc_request("tools/list"))["result"]["tools"]

    [tool] = [tool for tool in tools if tool["name"] == name]

    assert "in chat only" in tool["description"]
    assert "access token" in tool["description"]
