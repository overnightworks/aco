"""`read_inbox`'s argument, schema and text (`docs/specs/mcp.spec.md`), driven without a
process: a message in, the answer line out."""

import json
from typing import Any

import pytest
from mcp_echoes import rpc_request, serve, tool_call


def _read_inbox_tool() -> dict[str, Any]:
    tools = serve(rpc_request("tools/list"))["result"]["tools"]
    [tool] = [tool for tool in tools if tool["name"] == "read_inbox"]
    return tool


def _asked_for(arguments: object) -> list[object]:
    """What the inbox reader was called with for a call carrying `arguments`."""
    asked: list[object] = []

    def reader(repository: str | None) -> dict[str, object]:
        asked.append(repository)
        return {}

    serve(tool_call(arguments), read_inbox=reader)
    return asked


def test_tools_list_offers_read_inbox_with_one_optional_string_repository() -> None:
    """Spec: MCP-165, MCP-08"""
    tool = _read_inbox_tool()
    schema = tool["inputSchema"]
    ask = serve(rpc_request("tools/list"))["result"]["tools"][1]

    assert tool["annotations"] == {"readOnlyHint": True}
    assert list(schema["properties"]) == ["repository"]
    assert schema["properties"]["repository"]["type"] == "string"
    assert (
        schema["properties"]["repository"]["description"]
        == ask["inputSchema"]["properties"]["repository"]["description"]
    )
    assert "required" not in schema
    assert schema["additionalProperties"] is False


def test_read_inbox_and_the_instructions_say_what_is_listed_in_full_and_what_as_a_count() -> None:
    """Spec: MCP-164"""
    instructions = serve(rpc_request("initialize"))["result"]["instructions"]

    for text in (instructions, _read_inbox_tool()["description"]):
        assert "own repository in full" in text
        assert "a count" in text
        assert "another one in full" in text
        assert "repository" in text


@pytest.mark.parametrize(
    ("arguments", "asked"),
    [
        pytest.param(None, [None], id="absent"),
        pytest.param({}, [None], id="empty"),
        pytest.param({"repository": "owner/b"}, ["owner/b"], id="named"),
    ],
)
def test_read_inbox_hands_the_named_repository_or_none_to_its_reader(
    arguments: object, asked: list[object]
) -> None:
    """Spec: MCP-37, MCP-161"""
    assert _asked_for(arguments) == asked


@pytest.mark.parametrize(
    ("arguments", "sentence"),
    [
        pytest.param({"limit": 1}, "unknown argument: limit", id="unknown-key"),
        pytest.param({"repository": 3}, "repository must be a string", id="no-string"),
        pytest.param(
            {"repository": "owner/b", "limit": 1}, "unknown argument: limit", id="unknown-beside"
        ),
    ],
)
def test_read_inbox_called_with_another_argument_or_a_repository_that_is_no_string_reads_nothing(
    arguments: dict[str, object], sentence: str
) -> None:
    """Spec: MCP-37, MCP-162"""
    asked: list[object] = []

    def reader(repository: str | None) -> dict[str, object]:
        asked.append(repository)
        return {}

    result = serve(tool_call(arguments), read_inbox=reader)["result"]

    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": sentence}]
    assert asked == []


def test_read_inbox_answers_what_its_reader_gives_as_structured_content_and_text() -> None:
    """Spec: MCP-11"""
    answer: dict[str, object] = {"root": "/work", "repositories": [{"repository": "owner/a"}]}

    result = serve(tool_call({"repository": "owner/a"}), read_inbox=lambda _repository: answer)[
        "result"
    ]

    assert result["structuredContent"] == answer
    assert json.loads(result["content"][0]["text"]) == answer
