"""The `record_said_twice` tool's schema, arguments and description (`docs/specs/mcp.spec.md`,
MCP-132 to MCP-146), driven without a process: a message in, the answer line out, the writer
a function the test passes."""

from datetime import date
from typing import Any

import pytest
from mcp_echoes import (
    reaches_nothing,
    rpc_request,
    said_twice_arguments,
    serve,
    tool_call,
    without,
)

_TOOL = "record_said_twice"
_UNSTRIPPED = " \n```\n~~~\n  last words \n"


def _listed() -> dict[str, Any]:
    listing = serve(rpc_request("tools/list"))["result"]
    return next(tool for tool in listing["tools"] if tool["name"] == _TOOL)


def _refusal(arguments: dict[str, object]) -> str:
    result = serve(tool_call(arguments, name=_TOOL), record_said_twice=reaches_nothing)["result"]
    assert result["isError"] is True
    return result["content"][0]["text"]


def test_the_schema_requires_every_key_but_the_day_and_takes_no_other() -> None:
    """Spec: MCP-132, MCP-146"""
    schema = _listed()["inputSchema"]

    assert set(schema["properties"]) == {
        "repository",
        "title",
        "cause",
        "concerns",
        "words",
        "source",
        "said_on",
    }
    assert {key: schema["properties"][key]["type"] for key in schema["properties"]} == {
        key: "string" for key in schema["properties"]
    }
    assert set(schema["required"]) == set(schema["properties"]) - {"said_on"}
    assert schema["additionalProperties"] is False


def test_the_tool_is_a_repeatable_write_that_destroys_nothing() -> None:
    """Spec: MCP-08, MCP-78, MCP-146"""
    assert _listed()["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
    }


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        pytest.param({"hash": "sha256:" + "0" * 64}, "unknown argument: hash", id="hash"),
        pytest.param({"recorded_by": "chief"}, "unknown argument: recorded_by", id="recorded-by"),
        pytest.param({"topic": "x"}, "unknown argument: topic", id="topic"),
        pytest.param({"cause": 3}, "cause must be a string", id="cause-a-number"),
        pytest.param({"words": None}, "words must be a string", id="words-null"),
        pytest.param({"said_on": 20261201}, "said_on must be a string", id="day-a-number"),
        pytest.param(
            {"said_on": "1.12.2026"}, "said_on must be a day written YYYY-MM-DD", id="day-german"
        ),
        pytest.param(
            {"said_on": "2026-13-01"}, "said_on must be a day written YYYY-MM-DD", id="day-month"
        ),
        pytest.param(
            {"said_on": "20261201"}, "said_on must be a day written YYYY-MM-DD", id="day-compact"
        ),
        pytest.param(
            {"title": "a\ud800"}, "title must be text encodable as UTF-8", id="title-surrogate"
        ),
        pytest.param(
            {"concerns": "a\ud800"},
            "concerns must be text encodable as UTF-8",
            id="concerns-surrogate",
        ),
        pytest.param(
            {"words": "x" * 50 + "\ud800"},
            "words must be text encodable as UTF-8",
            id="words-surrogate",
        ),
        pytest.param(
            {"source": "a\ud800"}, "source must be text encodable as UTF-8", id="source-surrogate"
        ),
        pytest.param({"title": " \n "}, "title must not be blank", id="title-blank"),
        pytest.param({"title": "one\ntwo"}, "title must be one line", id="title-two-lines"),
    ],
)
def test_a_defective_argument_is_a_tool_error_naming_it_and_reaches_no_writer(
    changes: dict[str, object], sentence: str
) -> None:
    """Spec: MCP-137"""
    assert sentence in _refusal(said_twice_arguments(**changes))


@pytest.mark.parametrize("key", ["repository", "title", "cause", "concerns", "words", "source"])
def test_a_missing_required_key_is_a_tool_error_naming_it(key: str) -> None:
    """Spec: MCP-137"""
    assert f"{key} is required" in _refusal(without(said_twice_arguments(), key))


def test_every_defect_of_one_call_is_named() -> None:
    """Spec: MCP-137"""
    refusal = _refusal(said_twice_arguments(hash="x", title="a\nb", said_on="soon"))

    assert refusal.split("; ") == [
        "unknown argument: hash",
        "said_on must be a day written YYYY-MM-DD",
        "title must be one line",
    ]


def test_title_concerns_and_source_are_stripped_and_the_words_are_handed_on_as_given() -> None:
    """Spec: MCP-135, MCP-134"""
    arguments = said_twice_arguments(
        title="  Release steps again \n",
        concerns=" example/repo#12 ",
        source="\tchat with the head ",
        words=_UNSTRIPPED,
        said_on="2026-11-20",
    )

    result = serve(tool_call(arguments, name=_TOOL))["result"]

    assert result["structuredContent"]["told"] == {
        "title": "Release steps again",
        "cause": "not_found",
        "concerns": "example/repo#12",
        "words": _UNSTRIPPED,
        "source": "chat with the head",
        "said_on": date(2026, 11, 20).isoformat(),
    }


def test_without_a_day_the_writer_is_told_none() -> None:
    """Spec: MCP-134"""
    result = serve(tool_call(said_twice_arguments(), name=_TOOL))["result"]

    assert result["structuredContent"]["told"]["said_on"] is None


@pytest.mark.parametrize(
    "told",
    [
        pytest.param("fix the cause in the same turn", id="fix-the-cause"),
        pytest.param("point concerns at that fix or its item", id="point-concerns"),
        pytest.param("for not_written, write the missing record", id="write-the-missing-record"),
        pytest.param("Quote the shortest span of his words that shows the repeat", id="shortest"),
        pytest.param(
            "put no secret, credential or private-repository text on a public board",
            id="no-secret",
        ),
        pytest.param("use its private board or a pointer", id="private-board-or-pointer"),
    ],
)
def test_the_description_tells_a_session_how_to_use_the_tool(told: str) -> None:
    """Spec: MCP-144, MCP-145"""
    assert told in _listed()["description"]
