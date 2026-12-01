"""The nearest rulings of a question or a card (`specs/mcp.spec.md`, MCP-57..MCP-60,
MCP-111..MCP-125), free of any search: the words a read takes, and the lines ranked
from what the forge found."""

from datetime import date

import pytest
from board_forge import item_body
from option_cards import open_option_entry

from aco import earlier_rulings, expectations, forge

TRACKED = ("owner/a", "owner/b")
ASKED = earlier_rulings.LineKey("owner/a", 1, 1)


def _ruled_entry(**changes: object) -> dict[str, object]:
    ruled = {"ruling": "A", "ruled_on": date(2026, 10, 28), "via": "board"}
    return {**open_option_entry(), **ruled, **changes}


def _item(
    repository: str,
    number: int,
    *entries: dict[str, object],
    member: bool = True,
    title: str = "Titel",
) -> forge.RulingItem:
    return forge.RulingItem(repository, number, title, item_body(*entries), member)


def test_the_owners_come_from_the_labels_that_pass_the_repository_name_pattern() -> None:
    labels = ("b-org/x", "a-org/y", "a-org/z", "no-slash", "-lead/x", "a/b/c")

    assert earlier_rulings.owners_of(labels) == ("a-org", "b-org")


@pytest.mark.parametrize(
    ("question", "words"),
    [
        pytest.param("Back up, NOW 2x", ("back", "now"), id="lowercased-words-of-three-or-more"),
        pytest.param("run run RUN", ("run",), id="distinct"),
        pytest.param("a-b nightly_backup v2.100", ("nightly", "backup", "100"), id="separators"),
    ],
)
def test_the_question_words_are_its_letter_and_digit_words_of_three_characters_or_more(
    question: str, words: tuple[str, ...]
) -> None:
    """Spec: MCP-111"""
    assert earlier_rulings.question_words(question) == words


@pytest.mark.parametrize(
    ("question", "words"),
    [
        pytest.param("run now fast", ("fast",), id="only-four-characters-or-more"),
        pytest.param(
            "alpha beta gamma delta epsilon zetas",
            ("epsilon", "alpha", "gamma", "delta", "zetas"),
            id="five-longest-longer-first-earlier-first-among-equals",
        ),
        pytest.param("abcd efgh abcd", ("abcd", "efgh"), id="distinct"),
    ],
)
def test_the_search_words_are_the_five_longest_words_of_four_characters_or_more(
    question: str, words: tuple[str, ...]
) -> None:
    """Spec: MCP-111"""
    assert earlier_rulings.search_words(question) == words


def test_the_rulings_query_groups_the_words_over_the_one_owners_issue_bodies() -> None:
    """Spec: MCP-112"""
    query = earlier_rulings.rulings_query(("nightly", "backup"), ("owner", "owner"))

    assert query == "ruled_on AND (nightly OR backup) in:body is:issue user:owner"


@pytest.mark.parametrize(
    ("words", "owners", "sentence"),
    [
        pytest.param((), ("owner",), "no word of 4 characters", id="no-word"),
        pytest.param(("backup",), (), "no tracked repository", id="no-owner"),
        pytest.param(("backup",), ("b-org", "a-org"), "a-org, b-org", id="two-owners"),
        pytest.param(("x" * 300,), ("owner",), "past 256 characters", id="over-the-length-limit"),
    ],
)
def test_a_question_the_forge_cannot_search_is_unavailable_with_its_sentence(
    words: tuple[str, ...], owners: tuple[str, ...], sentence: str
) -> None:
    """Spec: MCP-125"""
    with pytest.raises(earlier_rulings.RulingsUnavailableError, match=sentence):
        earlier_rulings.rulings_query(words, owners)


def _line(words: str, **changes: object) -> dict[str, object]:
    """A ruled line whose own words are `words`, beside the fixed words of its options."""
    return _ruled_entry(question=words, text="note", area="Area", topic="Topic", **changes)


def _nearest(
    *items: forge.RulingItem,
    question: str,
    complete: bool = True,
    asked: earlier_rulings.LineKey | None = None,
) -> earlier_rulings.Nearest:
    hits = forge.RulingHits(items, len(items), complete)
    return earlier_rulings.nearest(hits, rank=question, tracked=TRACKED, asked=asked)


def _places(found: earlier_rulings.Nearest) -> list[tuple[str, int, int]]:
    return [(quote.repository, quote.item, quote.index) for quote in found.quotes]


def test_a_word_few_lines_hold_outranks_a_word_most_lines_hold() -> None:
    """Spec: MCP-116"""
    common = [_item("owner/a", number, _line("alpha")) for number in (1, 2, 3)]
    rare = _item("owner/a", 4, _line("beta", ruled_on=date(2026, 10, 1)))

    found = _nearest(*common, rare, question="alpha beta")

    assert _places(found)[0] == ("owner/a", 4, 1)


def test_a_shorter_line_outranks_a_longer_one_that_shares_the_same_word() -> None:
    """Spec: MCP-116"""
    short = _item("owner/a", 1, _line("alpha", ruled_on=date(2026, 10, 1)))
    long = _item("owner/a", 2, _line("alpha one two three four five six seven eight nine"))

    found = _nearest(long, short, question="alpha")

    assert _places(found) == [("owner/a", 1, 1), ("owner/a", 2, 1)]


def test_lines_of_equal_nearness_come_newest_day_first_then_repository_item_descending_line() -> (
    None
):
    """Spec: MCP-118"""
    older = date(2026, 10, 1)
    items = [
        _item("owner/b", 2, _line("alpha"), _line("alpha")),
        _item("owner/a", 7, _line("alpha")),
        _item("owner/a", 9, _line("alpha")),
        _item("owner/b", 3, _line("alpha", ruled_on=older)),
    ]

    found = _nearest(*items, question="alpha")

    assert _places(found) == [
        ("owner/a", 9, 1),
        ("owner/a", 7, 1),
        ("owner/b", 2, 1),
        ("owner/b", 2, 2),
        ("owner/b", 3, 1),
    ]


def test_a_line_sharing_no_word_is_left_out_and_the_rest_beyond_eight_are_counted() -> None:
    """Spec: MCP-118, MCP-119"""
    items = [_item("owner/a", number, _line("alpha")) for number in range(1, 11)]
    items.append(_item("owner/a", 11, _line("gamma")))

    found = _nearest(*items, question="alpha")

    assert (len(found.quotes), found.more) == (8, 2)


def test_the_rank_reads_the_chosen_option_and_the_operators_own_words() -> None:
    """Spec: MCP-117"""
    chosen = _item("owner/a", 1, _line("beta"))
    own_words = _item("owner/a", 2, _line("beta", ruling="other", other="zebra crossing"))

    found = _nearest(chosen, own_words, question="zebra")

    assert _places(found) == [("owner/a", 2, 1)]


def test_the_asked_line_is_left_out_and_another_line_of_its_item_is_not() -> None:
    """Spec: MCP-60"""
    item = _item("owner/a", 1, _line("alpha"), _line("alpha"))

    found = _nearest(item, question="alpha", asked=ASKED)

    assert _places(found) == [("owner/a", 1, 2)]


def test_a_questions_search_and_rank_texts_are_the_question() -> None:
    """Spec: MCP-111"""
    assert earlier_rulings.SearchTexts.of_question("Is it nightly?") == earlier_rulings.SearchTexts(
        "Is it nightly?", "Is it nightly?"
    )


def test_a_cards_search_texts_are_its_question_area_and_topic_and_its_rank_adds_the_problem() -> (
    None
):
    """Spec: MCP-58"""
    [line] = expectations.expectation_lines(item_body(open_option_entry()))
    assert isinstance(line, expectations.OptionLine)

    texts = earlier_rulings.SearchTexts.of_card(line)

    assert texts == earlier_rulings.SearchTexts(
        f"{line.question} {line.area} {line.topic}",
        f"{line.question} {line.area} {line.topic} {line.problem}",
    )


def test_a_result_the_forge_marks_incomplete_leaves_the_nearest_unavailable() -> None:
    """Spec: MCP-124"""
    item = _item("owner/a", 1, _line("alpha"))

    with pytest.raises(earlier_rulings.RulingsUnavailableError):
        _nearest(item, question="alpha", complete=False)


def test_a_body_without_an_expectation_block_has_no_briefed_ruled_lines() -> None:
    assert expectations.ruled_lines_briefed("Nur Text, keine Erwartungen.") == ()
