"""`aco mcp`'s ask answer shows the operator's nearest rulings for the card's words
(`specs/mcp.spec.md`) through `cli.main(["mcp", "--direct"])` over the board's test forge."""

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import board_forge
import pytest
from aco_board_fixtures import board_checkout
from discovery_fixtures import repository_with_card
from mcp_lines import call_line, serve_mcp
from option_cards import ask_card, open_option_entry

from aco import forge

pytestmark = pytest.mark.usefixtures("config_file", "isolated_global_git_config")

_QUESTION = "Soll es bleiben?"
_PROBLEM = "Zebrastreifen fehlt."


def _ruled_entry(**changes: object) -> dict[str, object]:
    ruled = {"ruling": "A", "ruled_on": date(2026, 10, 28), "via": "board"}
    return {**open_option_entry(), **ruled, **changes}


def _line(words: str, **changes: object) -> dict[str, object]:
    """A ruled line of another area whose own words are `words`."""
    return _ruled_entry(question=words, text="note", area="Area", topic="Topic", **changes)


def _ask(request_id: int, **changes: object) -> str:
    card = ask_card(question=_QUESTION, problem=_PROBLEM, **changes)
    return call_line(request_id, "ask", {"repository": "board-forge/here", "item": 1, **card})


def _asked(monkeypatch: pytest.MonkeyPatch, **changes: object) -> dict[str, Any]:
    [answer] = serve_mcp(monkeypatch, _ask(1, **changes))
    return answer["result"]["structuredContent"]


def _places(structured: dict[str, Any]) -> list[tuple[str, int, int]]:
    return [(quote["repository"], quote["item"], quote["line"]) for quote in structured["earlier"]]


def test_a_ruled_line_of_another_area_repository_and_closed_item_is_shown_as_a_read_rulings_quote(
    here: board_forge.BoardForge, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-57, MCP-60. Example: E-MCP-18."""
    elsewhere = repository_with_card(root / "elsewhere", 2, "Elsewhere")
    elsewhere.put_item(3, board_forge.item_body(_ruled_entry(area="Andere")), title="Dort")
    elsewhere.close_item(3)
    board_forge.search_index().include(here, elsewhere)
    read = call_line(2, "read_rulings", {"question": "Soll es bleiben?"})

    [asked, rulings] = serve_mcp(monkeypatch, _ask(1), read)

    [quote] = asked["result"]["structuredContent"]["earlier"]
    [read_quote] = rulings["result"]["structuredContent"]["rulings"]
    assert quote["area"] == "Andere"
    assert set(quote) == set(read_quote)


def test_earlier_equals_what_read_rulings_gives_for_the_cards_question_area_and_topic(
    here: board_forge.BoardForge, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-57, MCP-58."""
    here.put_item(2, board_forge.item_body(_ruled_entry()))
    here.put_item(3, board_forge.item_body(_line("bleiben")))
    board_forge.search_index().include(here)
    card = ask_card(question=_QUESTION, problem=_PROBLEM)
    words = f"{_QUESTION} {card['area']} {card['topic']}"
    read = call_line(2, "read_rulings", {"question": words})

    [asked, rulings] = serve_mcp(monkeypatch, _ask(1), read)

    structured = asked["result"]["structuredContent"]
    read_structured = rulings["result"]["structuredContent"]
    assert (structured["earlier"], structured["earlier_more"]) == (
        read_structured["rulings"],
        read_structured["more"],
    )
    assert len(structured["earlier"]) == 2


def test_the_forge_is_searched_for_the_cards_question_area_and_topic_words_not_its_problem(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-58."""
    index = board_forge.search_index()
    index.include(here)

    _asked(monkeypatch)

    [query] = index.queries()
    assert "seite" in query
    assert "sprung" in query
    assert "zebrastreifen" not in query


def test_a_line_sharing_a_word_of_the_cards_problem_outranks_one_that_does_not(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-58."""
    newer = _line("bleiben", ruled_on=date(2026, 10, 28))
    older = _line("bleiben Zebrastreifen", ruled_on=date(2026, 10, 1))
    here.put_item(2, board_forge.item_body(newer))
    here.put_item(3, board_forge.item_body(older))
    board_forge.search_index().include(here)

    structured = _asked(monkeypatch)

    assert _places(structured) == [("board-forge/here", 3, 1), ("board-forge/here", 2, 1)]


def test_ten_sharing_lines_give_eight_quotes_and_two_more_and_no_searched(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-59."""
    for number in range(2, 12):
        here.put_item(number, board_forge.item_body(_line("bleiben")))
    board_forge.search_index().include(here)

    structured = _asked(monkeypatch)

    assert (len(structured["earlier"]), structured["earlier_more"]) == (8, 2)
    assert "searched" not in structured


def test_a_result_past_the_hundred_hits_is_no_error_and_gives_eight_quotes(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-65."""
    for number in range(2, 103):
        here.put_item(number, board_forge.item_body(_line("bleiben")))
    board_forge.search_index().include(here)

    [answer] = serve_mcp(monkeypatch, _ask(1))

    result = answer["result"]
    assert (result["isError"], len(result["structuredContent"]["earlier"])) == (False, 8)


def test_a_card_whose_words_no_ruled_line_shares_shows_no_earlier_line(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-59. Example: E-MCP-04."""
    here.put_item(4, board_forge.item_body(_line("zebra")), title="Anders")
    board_forge.search_index().include(here)

    structured = _asked(monkeypatch, area="Neu", topic="Anders")

    assert (structured["earlier"], structured["earlier_more"]) == ([], 0)


def _non_members_item(root: Path, outside: Path) -> board_forge.BoardForge:
    elsewhere = repository_with_card(root / "elsewhere", 2, "Elsewhere")
    elsewhere.put_item(3, board_forge.item_body(_line("bleiben")), author_is_member=False)
    return elsewhere


def _untracked_repository(root: Path, outside: Path) -> board_forge.BoardForge:
    stranger = board_checkout(outside / "stranger")
    stranger.put_item(3, board_forge.item_body(_line("bleiben")), title="Fremd")
    return stranger


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(_non_members_item, id="non-members-item"),
        pytest.param(_untracked_repository, id="untracked-repository"),
    ],
)
def test_a_ruled_line_of_a_non_member_or_of_an_untracked_repository_is_left_out(
    arrange: Callable[[Path, Path], board_forge.BoardForge],
    here: board_forge.BoardForge,
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-60."""
    board_forge.search_index().include(arrange(root, tmp_path / "outside"))

    assert _places(_asked(monkeypatch)) == []


def test_the_asked_line_is_left_out_but_another_ruled_line_of_its_item_is_shown(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-60."""
    here = board_checkout(root / "here")
    here.put_item(1, board_forge.item_body(_ruled_entry(), _line("bleiben")), title="Here")
    board_forge.search_index().include(here)
    same_card = call_line(1, "ask", {"repository": "board-forge/here", "item": 1, **ask_card()})

    [answer] = serve_mcp(monkeypatch, same_card)

    structured = answer["result"]["structuredContent"]
    assert (structured["written"], structured["line"]["ruling"]) == (False, "A")
    assert _places(structured) == [("board-forge/here", 1, 2)]


def test_the_same_card_asked_again_shows_the_same_earlier_lines(
    here: board_forge.BoardForge, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-61."""
    elsewhere = repository_with_card(root / "elsewhere", 2, "Elsewhere")
    elsewhere.put_item(3, board_forge.item_body(_line("bleiben")), title="Dort")
    board_forge.search_index().include(elsewhere)

    [asked, again] = serve_mcp(monkeypatch, _ask(1), _ask(2))

    first, second = asked["result"]["structuredContent"], again["result"]["structuredContent"]
    assert (first["written"], second["written"]) == (True, False)
    assert second["earlier"] == first["earlier"] != []


@pytest.mark.parametrize(
    ("arrange", "card_words", "sentence"),
    [
        pytest.param(
            lambda index: index.fail("the forge is down"), {}, "the forge is down", id="forge-error"
        ),
        pytest.param(board_forge.SearchIndex.mark_incomplete, {}, "incomplete", id="incomplete"),
        pytest.param(
            lambda index: None,
            {"question": "Ja?", "area": "Ab", "topic": "Cd"},
            "no word of 4 characters",
            id="no-searchable-word",
        ),
    ],
)
def test_a_search_that_cannot_answer_leaves_the_card_written_and_says_why(
    arrange: Callable[[board_forge.SearchIndex], None],
    card_words: dict[str, str],
    sentence: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-62, MCP-65. Example: E-MCP-19."""
    index = board_forge.search_index()
    index.include(here)
    arrange(index)
    card = ask_card(**{"question": _QUESTION, **card_words})
    asked = call_line(1, "ask", {"repository": "board-forge/here", "item": 1, **card})

    [answer] = serve_mcp(monkeypatch, asked)

    result = answer["result"]
    structured = result["structuredContent"]
    assert (result["isError"], structured["written"], here.body_writes()) == (False, True, [1])
    assert sentence in structured["earlier_unavailable"]
    assert "earlier" not in structured
    assert "earlier_more" not in structured


def test_the_search_runs_after_the_items_lock_is_released(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Spec: MCP-63."""
    board_forge.search_index().include(here)
    lock_held_at_searches: list[bool] = []
    read_hits = board_forge.SearchIndex.read_hits

    def witnessed(self: board_forge.SearchIndex, query: str) -> forge.RulingHits:
        lock_held_at_searches.append(board_forge.item_lock_is_held(tmp_path))
        return read_hits(self, query)

    monkeypatch.setattr(board_forge.SearchIndex, "read_hits", witnessed)

    serve_mcp(monkeypatch, _ask(1))

    assert lock_held_at_searches == [False]
