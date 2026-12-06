"""What the writing tools refuse of `repository`, `item` and NUL characters, and the `item`
bounds their input schemas state (`docs/specs/mcp.spec.md`, `docs/specs/card-contract.spec.md`)."""

from typing import Any

import pytest
from mcp_echoes import rpc_request, serve, step_arguments, tool_call

from aco import card_contract

_WRITING_TOOLS = ("ask", "record_answer", "step", "answer_step")
_BASE_ARGUMENTS: dict[str, dict[str, object]] = {
    "ask": {"repository": "owner/repo", "item": 7, "text": "Frage", "options": []},
    "record_answer": {
        "repository": "owner/repo",
        "item": 7,
        "line": 2,
        "card_hash": "abc",
        "option": "A",
    },
    "step": step_arguments(),
    "answer_step": {
        "repository": "owner/repo",
        "item": 7,
        "step": "Set it.",
        "result": "Erfolgreich",
    },
}
_LONG_OWNER = "o" * (card_contract.OWNER_MAXIMUM_LENGTH + 1)
_LONG_NAME = "n" * (card_contract.NAME_MAXIMUM_LENGTH + 1)
_REPOSITORY_SENTENCE = (
    "repository must be owner/name within GitHub's limits (owner 39, name 100 characters)"
)


def _result(tool: str, **changes: object) -> dict[str, Any]:
    arguments = {**_BASE_ARGUMENTS[tool], **changes}
    return serve(tool_call(arguments, name=tool))["result"]


@pytest.mark.parametrize("tool", _WRITING_TOOLS)
@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        pytest.param({"item": 2**31}, "item must be at most 2147483647", id="item-above-bound"),
        pytest.param({"repository": "owner"}, _REPOSITORY_SENTENCE, id="repository-no-slash"),
        pytest.param({"repository": f"{_LONG_OWNER}/repo"}, _REPOSITORY_SENTENCE, id="owner-of-40"),
        pytest.param({"repository": f"owner/{_LONG_NAME}"}, _REPOSITORY_SENTENCE, id="name-of-101"),
        pytest.param(
            {"repository": "owner/re\x00po"},
            "repository must not contain a NUL character",
            id="repository-with-nul",
        ),
    ],
)
def test_a_writing_tool_refuses_a_value_no_host_can_store_with_a_named_defect(
    tool: str, changes: dict[str, object], sentence: str
) -> None:
    """Spec: MCP-167"""
    result = _result(tool, **changes)

    assert result["isError"] is True
    assert result["content"][0]["text"] == sentence


@pytest.mark.parametrize("tool", _WRITING_TOOLS)
def test_a_writing_tool_takes_the_largest_item_and_the_longest_repository(tool: str) -> None:
    """Spec: MCP-167"""
    repository = (
        f"{'o' * card_contract.OWNER_MAXIMUM_LENGTH}/{'n' * card_contract.NAME_MAXIMUM_LENGTH}"
    )

    result = _result(tool, item=card_contract.MAXIMUM_ITEM, repository=repository)

    assert result["isError"] is False


def test_ask_refuses_a_nul_character_in_a_card_field() -> None:
    """Spec: MCP-169"""
    result = _result("ask", text="Fra\x00ge")

    assert result["isError"] is True
    assert result["content"][0]["text"] == "card.text must not contain a NUL character"


@pytest.mark.parametrize("tool", _WRITING_TOOLS)
def test_tools_list_states_the_item_bounds_of_each_writing_tool(tool: str) -> None:
    """Spec: MCP-168"""
    listed = serve(rpc_request("tools/list"))["result"]["tools"]
    [item] = [t["inputSchema"]["properties"]["item"] for t in listed if t["name"] == tool]

    assert (item["minimum"], item["maximum"]) == (
        card_contract.MINIMUM_ITEM,
        card_contract.MAXIMUM_ITEM,
    )
