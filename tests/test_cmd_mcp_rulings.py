"""`aco mcp`'s `read_rulings` tool (`docs/specs/mcp.spec.md`) through `cli.main(["mcp",
"--direct"])` over the board's test forge and its search index."""

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, cast

import board_forge
import pytest
from cli_fixtures import real_git
from discovery_fixtures import non_members_item, repository_with_card, untracked_repository
from fixed_answers import FixedAnswer
from mcp_lines import call_line, serve_mcp
from option_cards import (
    RECORDING_DIGEST,
    ROLLBACK_TEXT,
    open_option_entry,
    returned_option_entry,
    ruled_line,
    ruled_option_entry,
)

pytestmark = [
    pytest.mark.usefixtures("config_file", "isolated_global_git_config"),
    pytest.mark.integration,
]

_QUESTION = "How often should the nightly Backup run, and where?"
_LONG_QUESTION = " ".join(letter * 50 for letter in "abcde")
_OPTION_KEYS = {
    "repository",
    "item",
    "line",
    "title",
    "url",
    "ruled_on",
    "via",
    "decision_kind",
    "area",
    "topic",
    "question",
    "text",
    "ruling",
    "option",
    "card_hash",
}
_YES_NO_KEYS = {"repository", "item", "line", "title", "url", "text", "ruling", "ruled_on"}


def _backup_entry(
    question: str = "Should the backup run nightly?", **changes: object
) -> dict[str, object]:
    """A ruled option line about backups, whose words the questions below share."""
    shared = {"question": question, "text": "The backup runs on a schedule."}
    return ruled_option_entry(**{**shared, **changes})


def _yes_no_entry(**changes: object) -> dict[str, object]:
    return {
        "text": "Keep one nightly backup",
        "ruling": "yes",
        "ruled_on": date(2026, 9, 3),
        **changes,
    }


def _read(monkeypatch: pytest.MonkeyPatch, question: object = _QUESTION) -> dict[str, Any]:
    [result] = serve_mcp(monkeypatch, call_line(1, "read_rulings", {"question": question}))
    return result


def _found(result: dict[str, Any]) -> list[tuple[str, int, int]]:
    return [
        (quote["repository"], quote["item"], quote["line"])
        for quote in result["structuredContent"]["rulings"]
    ]


def test_a_ruled_option_line_is_quoted_with_its_source_in_the_briefs_cut(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-110, MCP-112, MCP-119, MCP-120, MCP-121, MCP-122. Example: E-MCP-27."""
    here.put_item(2, board_forge.item_body(_backup_entry()), title="Backup rhythm")
    here.close_item(2)
    index = board_forge.search_index()
    index.include(here)

    result = _read(monkeypatch)

    structured = result["structuredContent"]
    [query] = index.queries()
    assert query == (
        "ruled_on AND (nightly OR should OR backup OR often OR where) "
        "in:body is:issue user:board-forge"
    )
    assert (result["isError"], structured["more"], structured["searched"]) == (
        False,
        0,
        {"words": ["nightly", "should", "backup", "often", "where"], "total": 2},
    )
    [quote] = structured["rulings"]
    stored = here.stored_entries(2)[0]
    chosen = cast(list[dict[str, str]], stored["option"])[0]
    assert set(quote) == _OPTION_KEYS
    assert (quote["repository"], quote["item"], quote["line"], quote["title"]) == (
        "board-forge/here",
        2,
        1,
        "Backup rhythm",
    )
    assert quote["url"] == "https://github.com/board-forge/here/issues/2"
    assert quote["option"] == [{"name": chosen["name"], "contract": chosen["contract"]}]
    assert (quote["ruled_on"], quote["via"], quote["card_hash"]) == (
        "2026-10-28",
        "board",
        stored["card_hash"],
    )
    assert (quote["decision_kind"], quote["area"], quote["topic"], quote["ruling"]) == (
        stored["decision_kind"],
        stored["area"],
        stored["topic"],
        "A",
    )
    assert (quote["question"], quote["text"]) == (stored["question"], stored["text"])


def test_a_line_that_presented_a_recording_is_quoted_with_its_recording_and_rollback_whole(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-121, MCP-122."""
    presented = _backup_entry(recording=RECORDING_DIGEST, rollback=ROLLBACK_TEXT)
    here.put_item(2, board_forge.item_body(presented))
    board_forge.search_index().include(here)

    [quote] = _read(monkeypatch)["structuredContent"]["rulings"]

    assert (quote["recording"], quote["rollback"]) == (RECORDING_DIGEST, ROLLBACK_TEXT)


def test_a_line_ruled_in_the_operators_own_words_is_quoted_with_those_words(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-121."""
    own_words = "Weekly is enough, run it on the second server."
    here.put_item(2, board_forge.item_body(_backup_entry(ruling="other", other=own_words)))
    board_forge.search_index().include(here)

    [quote] = _read(monkeypatch)["structuredContent"]["rulings"]

    assert (quote["ruling"], quote["other"]) == ("other", own_words)
    assert "option" not in quote


def test_a_yes_no_line_is_quoted_as_stored_without_the_keys_it_does_not_store(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-123."""
    here.put_item(2, board_forge.item_body(_yes_no_entry()), title="Rhythm")
    board_forge.search_index().include(here)

    [quote] = _read(monkeypatch)["structuredContent"]["rulings"]

    assert set(quote) == _YES_NO_KEYS
    assert (quote["text"], quote["ruling"], quote["ruled_on"]) == (
        "Keep one nightly backup",
        "yes",
        "2026-09-03",
    )


def test_the_line_sharing_more_of_the_question_comes_first_and_one_sharing_nothing_is_left_out(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-116, MCP-118."""
    nothing = _backup_entry("Which colour does our logo get?", text="A design choice.")
    nothing["area"], nothing["topic"] = "Logo", "Colour"
    one_word = _backup_entry("Should the backup go to a vault?", text="Where it is stored.")
    one_word["area"], one_word["topic"] = "Vault", "Storage"
    here.put_item(2, board_forge.item_body(nothing, one_word))
    here.put_item(
        3, board_forge.item_body(_backup_entry("How often should the nightly backup run?"))
    )
    board_forge.search_index().include(here)

    result = _read(monkeypatch)

    assert _found(result) == [("board-forge/here", 3, 1), ("board-forge/here", 2, 2)]


def test_lines_of_equal_nearness_come_newest_ruling_first_then_repository_item_descending(
    here: board_forge.BoardForge, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-118."""
    elsewhere = repository_with_card(root / "elsewhere", 5, "Elsewhere")
    elsewhere.put_item(6, board_forge.item_body(_backup_entry()))
    here.put_item(2, board_forge.item_body(_backup_entry()))
    here.put_item(3, board_forge.item_body(_backup_entry()))
    here.put_item(4, board_forge.item_body(_backup_entry(ruled_on=date(2026, 10, 1))))
    board_forge.search_index().include(here, elsewhere)

    result = _read(monkeypatch)

    assert _found(result) == [
        ("board-forge/elsewhere", 6, 1),
        ("board-forge/here", 3, 1),
        ("board-forge/here", 2, 1),
        ("board-forge/here", 4, 1),
    ]


def test_more_than_eight_lines_give_eight_quotes_and_the_count_of_the_rest(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-114, MCP-119."""
    for number in range(2, 12):
        here.put_item(number, board_forge.item_body(_backup_entry()))
    board_forge.search_index().include(here)

    structured = _read(monkeypatch)["structuredContent"]

    assert (len(structured["rulings"]), structured["more"], structured["searched"]["total"]) == (
        8,
        2,
        11,
    )


def test_a_result_past_the_hundred_hits_is_no_error_and_its_total_is_the_forges_count(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-114."""
    for number in range(2, 122):
        here.put_item(number, board_forge.item_body(_backup_entry()))
    board_forge.search_index().include(here)

    result = _read(monkeypatch)

    structured = result["structuredContent"]
    assert (result["isError"], len(structured["rulings"]), structured["searched"]["total"]) == (
        False,
        8,
        121,
    )


def _a_line_in_another_word_form() -> str:
    return board_forge.item_body(ruled_line("Sicherung"))


def _a_body_that_no_longer_parses() -> str:
    return board_forge.item_body(ruled_line("Backup")).replace("[[expectation]]", "[[expectation")


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(_a_line_in_another_word_form, id="word-form-as-written"),
        pytest.param(_a_body_that_no_longer_parses, id="unparsable-body"),
    ],
)
def test_a_line_in_another_word_form_or_in_a_body_that_no_longer_parses_is_not_found(
    arrange: Callable[[], str],
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-64."""
    here.put_item(2, arrange())
    here.put_item(3, board_forge.item_body(ruled_line("Backup")))
    board_forge.search_index().include(here)

    result = _read(monkeypatch, "Backup")

    assert _found(result) == [("board-forge/here", 3, 1)]


def _open_line(here: board_forge.BoardForge, _root: Path) -> board_forge.BoardForge:
    entry = open_option_entry() | {"question": "Should the backup run nightly?"}
    here.put_item(2, board_forge.item_body(entry))
    return here


def _returned_line(here: board_forge.BoardForge, _root: Path) -> board_forge.BoardForge:
    entry = returned_option_entry() | {"question": "Should the backup run nightly?"}
    here.put_item(2, board_forge.item_body(entry))
    return here


def _withdrawn_line(here: board_forge.BoardForge, _root: Path) -> board_forge.BoardForge:
    entry = {"text": "Run the backup nightly", "withdrawn_on": date(2026, 10, 1)}
    here.put_item(2, board_forge.item_body(entry))
    return here


def _non_members_item(here: board_forge.BoardForge, root: Path) -> board_forge.BoardForge:
    return non_members_item(root / "elsewhere", _backup_entry())


def _untracked_repository(here: board_forge.BoardForge, root: Path) -> board_forge.BoardForge:
    return untracked_repository(root.parent / "stranger", _backup_entry())


@pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(_open_line, id="open-line"),
        pytest.param(_returned_line, id="returned-line"),
        pytest.param(_withdrawn_line, id="withdrawn-line"),
        pytest.param(_non_members_item, id="non-members-item"),
        pytest.param(_untracked_repository, id="untracked-repository"),
    ],
)
def test_a_line_that_is_not_ruled_or_not_found_in_a_tracked_member_item_is_left_out(
    arrange: Callable[[board_forge.BoardForge, Path], board_forge.BoardForge],
    here: board_forge.BoardForge,
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-115."""
    board_forge.search_index().include(arrange(here, root))

    structured = _read(monkeypatch)["structuredContent"]

    assert (structured["rulings"], structured["more"]) == ([], 0)


def _fail_the_forge(index: board_forge.SearchIndex) -> None:
    index.fail("the forge is down")


@pytest.mark.parametrize(
    ("arrange", "question", "sentence"),
    [
        pytest.param(
            _fail_the_forge,
            _QUESTION,
            "the forge is down",
            id="forge-error",
        ),
        pytest.param(
            board_forge.SearchIndex.mark_incomplete, _QUESTION, "incomplete", id="incomplete"
        ),
        pytest.param(FixedAnswer(None), "Is it ok?", "no word of 4 characters", id="no-long-word"),
        pytest.param(
            FixedAnswer(None), _LONG_QUESTION, "runs past 256 characters", id="query-too-long"
        ),
    ],
)
def test_a_search_that_cannot_answer_is_a_tool_error_with_its_sentence(
    arrange: Callable[[board_forge.SearchIndex], None],
    question: str,
    sentence: str,
    here: board_forge.BoardForge,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec: MCP-124, MCP-125. Example: E-MCP-28."""
    index = board_forge.search_index()
    index.include(here)
    arrange(index)

    result = _read(monkeypatch, question)

    assert (result["isError"], sentence in result["content"][0]["text"]) == (True, True)


def test_a_question_that_is_no_string_is_a_tool_error_and_nothing_is_searched(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-110."""
    index = board_forge.search_index()
    index.include(here)

    result = _read(monkeypatch, 7)

    assert (result["isError"], index.queries()) == (True, ())


def test_a_call_changes_no_body_label_or_ref_of_the_repository(
    here: board_forge.BoardForge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: MCP-126."""
    here.put_item(2, board_forge.item_body(_backup_entry()))
    board_forge.search_index().include(here)
    before = (here.stored_body(2), real_git(here.directory, "for-each-ref").stdout)

    _read(monkeypatch)

    after = (here.stored_body(2), real_git(here.directory, "for-each-ref").stdout)
    assert after == before
    assert here.body_writes() == []
