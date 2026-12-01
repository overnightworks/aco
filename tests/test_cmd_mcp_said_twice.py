"""`aco mcp`'s `record_said_twice` tool (`specs/mcp.spec.md`, MCP-132 to MCP-146) through
`cli.main(["mcp", "--direct"])` over the board's test forge: the record it opens, labels and
closes, the same call again, what each refusal and each failure after the create leaves behind."""

import json
import sys
from collections.abc import Callable
from typing import Any

import board_forge
import pytest
import relay_world
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, write_repository_config
from cli_fixtures import run_cli
from fail_once import fail_once
from mcp_lines import CHILD_PROGRAM, call_line, child_environment, run_mcp, said_twice_line
from said_twice_tables import HASHED_WORDS, hand_written

from aco import body, forge, protocol
from aco.cmd_mcp import ROLE_ENV

_LABEL = "said-twice"
_WRITES = (
    board_forge.ForgeOperation.WRITE_BODY,
    board_forge.ForgeOperation.CREATE_ISSUE,
    board_forge.ForgeOperation.ADD_LABEL,
    board_forge.ForgeOperation.CLOSE_ISSUE,
)
_HASHED = {"words": HASHED_WORDS["text"], "source": HASHED_WORDS["source"]}
_MISMATCH = (
    "#2 already records these words with another {keys}; "
    "correct it with aco item edit 2 --base <body_hash>; "
    "aco item show 2 --json prints the body_hash"
)

pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")


@pytest.fixture(autouse=True)
def _no_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ROLE_ENV, raising=False)


def _results(monkeypatch: pytest.MonkeyPatch, *steps: str | Callable[[], None]) -> list[Any]:
    """The result of every line `aco mcp` answers to `steps`, which must end with exit code 0."""
    exit_code, replies = run_mcp(monkeypatch, *steps)
    assert exit_code == 0
    return [reply["result"] for reply in replies]


def _text(result: dict[str, Any]) -> str:
    return result["content"][0]["text"]


def _writes(checkout: board_forge.BoardForge) -> list[tuple[str, int | None]]:
    return [
        (request.operation.value, request.item)
        for request in checkout.request_log()
        if request.operation in _WRITES
    ]


def _count(checkout: board_forge.BoardForge, operation: board_forge.ForgeOperation) -> int:
    return [request.operation for request in checkout.request_log()].count(operation)


def _record_of(checkout: board_forge.BoardForge, number: int) -> dict[str, Any]:
    return body.locate_block(checkout.stored_body(number)).data


@pytest.mark.parametrize("role", [None, "product-owner"])
def test_a_call_opens_one_task_labelled_and_closed_whose_block_passes_check(
    role: str | None,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: MCP-133, MCP-136, E-MCP-29"""
    if role is not None:
        monkeypatch.setenv(ROLE_ENV, role)

    [recorded] = _results(monkeypatch, said_twice_line(1, **_HASHED))

    created = here.stored_item(2)
    monkeypatch.chdir(here.directory)
    checked = run_cli(["check", "-", "--json"], capsys, stdin=created.body)
    stored = _record_of(here, 2)["said_twice"]
    assert recorded["structuredContent"] == {
        "repository": "board-forge/here",
        "item": 2,
        "created": True,
        "cause": "not_found",
    }
    assert (created.title, created.kind, created.labels) == (
        "He explained the release steps again",
        "task",
        [_LABEL],
    )
    assert here.is_closed(2)
    assert (checked.status, json.loads(checked.stdout)["ok"]) == (0, True)
    assert stored == {
        "cause": "not_found",
        "concerns": "example/repo#12, line 1",
        "said_on": board_forge.RULING_DAY,
        **({} if role is None else {"recorded_by": role}),
        "words": HASHED_WORDS,
    }
    assert _writes(here) == [("create_issue", 2), ("add_label", 2), ("close_issue", 2)]


@pytest.mark.parametrize(
    "said_on",
    [
        pytest.param("2026-09-30", id="a-past-day"),
        pytest.param("2026-10-03", id="today"),
    ],
)
def test_the_day_given_is_the_day_stored(
    said_on: str, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-134"""
    _results(monkeypatch, said_twice_line(1, said_on=said_on))

    assert _record_of(here, 2)["said_twice"]["said_on"].isoformat() == said_on


def test_a_day_after_today_is_a_tool_error_and_nothing_is_read_or_written(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-134"""
    [refused] = _results(monkeypatch, said_twice_line(1, said_on="2026-10-04"))

    assert refused["isError"] is True
    assert _text(refused) == "said_on 2026-10-04 is after today, 2026-10-03"
    assert here.request_log() == ()


def test_title_concerns_and_source_are_stripped_and_the_words_stay_as_given(
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: MCP-135"""
    words = " \n```\n~~~\n  last words \n"
    line = said_twice_line(
        1,
        title="  Release steps again ",
        concerns=" example/repo#12 ",
        source=" chat ",
        words=words,
    )

    [recorded] = _results(monkeypatch, line)

    created = here.stored_item(2)
    monkeypatch.chdir(here.directory)
    checked = run_cli(["check", "-", "--json"], capsys, stdin=created.body)
    stored = _record_of(here, 2)["said_twice"]
    assert recorded["isError"] is False
    assert created.title == "Release steps again"
    assert (stored["concerns"], stored["words"]["source"], stored["words"]["text"]) == (
        "example/repo#12",
        "chat",
        words,
    )
    assert json.loads(checked.stdout)["ok"] is True


def test_the_same_call_again_answers_the_closed_record_and_writes_nothing(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-139, MCP-140, E-MCP-30"""
    after_first: list[list[tuple[str, int | None]]] = []

    first, again = _results(
        monkeypatch,
        said_twice_line(1),
        lambda: after_first.append(_writes(here)),
        said_twice_line(2),
    )

    assert first["structuredContent"]["created"] is True
    assert again["structuredContent"] == {
        "repository": "board-forge/here",
        "item": 2,
        "created": False,
        "cause": "not_found",
    }
    assert _writes(here) == after_first[0]


def _hand_written_record() -> str:
    """A member's body whose `said_twice` table holds the words the call of `_HASHED` quotes."""
    return hand_written(
        {
            "cause": "not_found",
            "concerns": "example/repo#12, line 1",
            "said_on": board_forge.RULING_DAY,
            "words": HASHED_WORDS,
        }
    )


def test_the_same_words_in_a_still_open_record_are_answered_and_labelled_and_closed(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-139, MCP-140"""
    here.put_item(2, _hand_written_record(), title="Kept")
    standing = here.stored_body(2)

    [answered] = _results(monkeypatch, said_twice_line(1, title="Kept", **_HASHED))

    assert answered["structuredContent"] == {
        "repository": "board-forge/here",
        "item": 2,
        "created": False,
        "cause": "not_found",
    }
    assert (here.stored_item(2).labels, here.is_closed(2)) == ([_LABEL], True)
    assert here.stored_body(2) == standing
    assert _count(here, board_forge.ForgeOperation.CREATE_ISSUE) == 0


@pytest.mark.parametrize(
    ("changes", "keys"),
    [
        pytest.param({"cause": "not_followed"}, "cause", id="cause"),
        pytest.param({"concerns": "example/repo#13"}, "concerns", id="concerns"),
        pytest.param({"title": "Another title"}, "title", id="title"),
        pytest.param({"title": "Another title", "cause": "not_written"}, "title, cause", id="two"),
    ],
)
def test_the_same_words_with_another_title_cause_or_concerns_are_refused_naming_the_item(
    changes: dict[str, object],
    keys: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-141, E-MCP-30"""
    after_first: list[list[tuple[str, int | None]]] = []

    _, refused = _results(
        monkeypatch,
        said_twice_line(1),
        lambda: after_first.append(_writes(here)),
        said_twice_line(2, **changes),
    )

    assert refused["isError"] is True
    assert _text(refused) == _MISMATCH.format(keys=keys)
    assert _writes(here) == after_first[0]


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"words": "Said once more."}, id="other-words"),
        pytest.param({"source": "chat of the next day"}, id="other-source"),
    ],
)
def test_other_words_or_another_source_open_a_second_record(
    changes: dict[str, object], here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-139"""
    first, second = _results(monkeypatch, said_twice_line(1), said_twice_line(2, **changes))

    assert [result["structuredContent"]["item"] for result in (first, second)] == [2, 3]
    assert second["structuredContent"]["created"] is True


def test_a_non_members_item_with_the_same_hash_is_passed_over_and_left_as_it_is(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-139"""
    here.put_item(2, _hand_written_record(), author_is_member=False)
    stranger = here.stored_body(2)

    [recorded] = _results(monkeypatch, said_twice_line(1, **_HASHED))

    assert recorded["structuredContent"]["item"] == 3
    assert recorded["structuredContent"]["created"] is True
    assert here.stored_body(2) == stranger


def test_a_members_items_without_a_readable_block_are_passed_over_and_left_as_they_are(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-139"""
    here.put_item(2, "no block in this body")
    here.put_item(3, block_body(MINIMAL_BLOCK_TOML + "said_twice = 1\n"))
    untouched = [here.stored_body(2), here.stored_body(3)]

    [recorded] = _results(monkeypatch, said_twice_line(1))

    assert recorded["structuredContent"]["item"] == 4
    assert [here.stored_body(2), here.stored_body(3)] == untouched


@pytest.mark.parametrize(
    ("operation", "error", "after_real_call", "sentence"),
    [
        pytest.param(
            "add_label", forge.ForgeError("HTTP 403: forbidden"), False, "close", id="label"
        ),
        pytest.param(
            "close_issue", forge.ForgeError("HTTP 403: forbidden"), False, "not closed", id="close"
        ),
        pytest.param(
            "create_issue",
            forge.ForgeIssueTypeNotSetError(created=2, type_name="Task"),
            True,
            "close",
            id="type-not-set",
        ),
        pytest.param(
            "close_issue", forge.ForgeError("connection reset"), True, "not closed", id="close-lost"
        ),
    ],
)
def test_a_failure_after_the_create_is_finished_by_the_same_call_without_a_second_item(
    operation: str,
    error: protocol.ClaimError,
    after_real_call: bool,
    sentence: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-142"""
    fail_once(monkeypatch, operation, error, after_real_call=after_real_call)

    failed, repeated = _results(monkeypatch, said_twice_line(1), said_twice_line(2))

    assert failed["isError"] is True
    assert str(error) in _text(failed)
    assert sentence in _text(failed)
    assert "#2" in _text(failed)
    assert repeated["structuredContent"]["item"] == 2
    assert repeated["structuredContent"]["created"] is False
    assert (here.stored_item(2).labels, here.is_closed(2)) == ([_LABEL], True)
    assert _count(here, board_forge.ForgeOperation.CREATE_ISSUE) == 1


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        pytest.param(
            {"cause": "not_asked"},
            "said_twice.cause must be not_written, not_found, or not_followed",
            id="cause",
        ),
        pytest.param(
            {"concerns": "one\ntwo"},
            "said_twice.concerns must be a non-empty one-line string",
            id="concerns-two-lines",
        ),
        pytest.param(
            {"concerns": " "},
            "said_twice.concerns must be a non-empty one-line string",
            id="concerns-blank",
        ),
        pytest.param(
            {"source": " "},
            "said_twice.words.source must be a non-empty one-line string",
            id="source-blank",
        ),
        pytest.param(
            {"words": " \n "},
            "said_twice.words.text must be a non-empty string",
            id="words-blank",
        ),
    ],
)
def test_a_value_the_grammar_refuses_is_a_tool_error_in_its_words_and_nothing_is_read(
    changes: dict[str, object],
    sentence: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-138"""
    [refused] = _results(monkeypatch, said_twice_line(1, **changes))

    assert refused["isError"] is True
    assert sentence in _text(refused)
    assert here.request_log() == ()


def test_every_defect_the_grammar_finds_is_named_in_one_refusal(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-138"""
    [refused] = _results(monkeypatch, said_twice_line(1, cause="x", source=" ", concerns=" "))

    assert _text(refused).split("; ") == [
        "said_twice.cause must be not_written, not_found, or not_followed",
        "said_twice.concerns must be a non-empty one-line string",
        "said_twice.words.source must be a non-empty one-line string",
    ]
    assert here.request_log() == ()


@pytest.mark.parametrize("role", [" chief", "two\nlines"])
def test_an_invalid_role_is_a_tool_error_naming_the_variable_and_nothing_is_read(
    role: str, here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-104"""
    monkeypatch.setenv(ROLE_ENV, role)

    [refused] = _results(monkeypatch, said_twice_line(1))

    assert refused["isError"] is True
    assert ROLE_ENV in _text(refused)
    assert here.request_log() == ()


def test_a_state_ref_repository_is_refused_naming_the_way_and_nothing_is_read(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-143"""
    write_repository_config(here.directory, 'storage = "state-ref"\n')

    [refused] = _results(monkeypatch, said_twice_line(1))

    assert refused["isError"] is True
    assert "aco item new" in _text(refused)
    assert "aco item close" in _text(refused)
    assert here.request_log() == ()


def test_an_unknown_repository_is_refused_pointing_at_read_inbox(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-143"""
    [refused] = _results(monkeypatch, said_twice_line(1, repository="board-forge/nowhere"))

    assert refused["isError"] is True
    assert "read_inbox" in _text(refused)
    assert here.request_log() == ()


def test_a_closed_record_is_listed_by_the_inbox_neither_as_a_card_nor_as_a_step(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-133"""
    _, inbox = _results(monkeypatch, said_twice_line(1), call_line(2, "read_inbox", {}))

    [repository] = inbox["structuredContent"]["repositories"]
    assert [item["number"] for item in repository["items"]] == [1]
    assert repository["steps"] == []


def test_a_session_started_with_a_role_records_over_stdio_and_the_same_call_again_finds_it(
    here: board_forge.BoardForge,
) -> None:
    """Spec: MCP-133, MCP-136, MCP-139 -- `aco mcp` as the host starts it."""
    command = [sys.executable, "-c", CHILD_PROGRAM]
    call = json.loads(said_twice_line(1))["params"]

    with relay_world.started(command, child_environment({ROLE_ENV: "chief"})) as session:
        first = session.ask(1, "tools/call", call)["result"]
        again = session.ask(2, "tools/call", call)["result"]
        exit_code, stderr = session.finish()

    assert (first["structuredContent"]["created"], again["structuredContent"]["created"]) == (
        True,
        False,
    )
    assert again["structuredContent"]["item"] == first["structuredContent"]["item"]
    assert _record_of(here, 2)["said_twice"]["recorded_by"] == "chief"
    assert (exit_code, stderr) == (0, "")
