"""The operator's nearest rulings for a question or a card
(`docs/specs/mcp.spec.md`), free of any process or network call: the words and the
query a forge's search takes, and the ruled lines ranked from what it found."""

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import cast

from . import expectations, forge, protocol

QUERY_LIMIT = 256
"""The whole query, qualifiers included, is held to the forge's 256-character limit."""
_WORD = re.compile(r"[^\W_]+")
QUOTE_LIMIT = 8
_SEARCH_WORD_LIMIT = 5
_SEARCH_WORD_MINIMUM = 4
_RANKED_WORD_MINIMUM = 3
_BM25_K1 = 1.2
_BM25_B = 0.75


class RulingsUnavailableError(protocol.ClaimError):
    """The nearest rulings cannot be answered completely."""


@dataclass(frozen=True)
class LineKey:
    """Where a line stands: the tracked repository, the item and the line's index."""

    repository: str
    item: int
    index: int


def owners_of(labels: Iterable[str]) -> tuple[str, ...]:
    """The distinct owners, sorted, of those `labels` that are `OWNER/REPO`."""
    return tuple(
        sorted(
            {
                label.partition("/")[0]
                for label in labels
                if protocol.REPOSITORY_PATTERN.fullmatch(label)
            }
        )
    )


def _within_limit(query: str) -> str:
    if len(query) > QUERY_LIMIT:
        raise RulingsUnavailableError(f"the search query runs past {QUERY_LIMIT} characters")
    return query


def _chosen(
    line: expectations.OptionLine, ruling: expectations.OptionRuling
) -> expectations.OtherAnswer | expectations.CardOption:
    """The operator's own words or the option the ruling chose."""
    answer = ruling.answer
    if isinstance(answer, expectations.OtherAnswer):
        return answer
    return next(option for option in line.options if option.letter == answer)


def _order(ruled_on: date, repository: str, item: int, index: int) -> tuple[int, str, int, int]:
    """Newest ruling day first, then repository, item descending, line."""
    return (-ruled_on.toordinal(), repository, -item, index)


def _members_items(
    items: Iterable[forge.RulingItem], tracked: Iterable[str]
) -> dict[tuple[str, int], forge.RulingItem]:
    """The items a member wrote in a `tracked` repository, keyed by the tracked
    label of the repository, without regard to case, and the item's number."""
    labels = {label.casefold(): label for label in tracked}
    return {
        (labels[item.repository.casefold()], item.number): item
        for item in items
        if item.author_is_member and item.repository.casefold() in labels
    }


def question_words(question: str) -> tuple[str, ...]:
    """The distinct letter and digit words of `question` of three characters or
    more, lowercased, in the order they first appear."""
    return tuple(
        dict.fromkeys(
            word for word in _WORD.findall(question.lower()) if len(word) >= _RANKED_WORD_MINIMUM
        )
    )


def search_words(question: str) -> tuple[str, ...]:
    """The five longest of `question`'s words of four characters or more: longer
    first, earlier first among equals."""
    long_words = [word for word in question_words(question) if len(word) >= _SEARCH_WORD_MINIMUM]
    return tuple(sorted(long_words, key=len, reverse=True)[:_SEARCH_WORD_LIMIT])


@dataclass(frozen=True)
class SearchTexts:
    """The texts a read of rulings takes: `search`, whose words the forge is
    asked for, and `rank`, whose words order what it found."""

    search: str
    rank: str

    @classmethod
    def of_question(cls, question: str) -> SearchTexts:
        return cls(question, question)

    @classmethod
    def of_card(cls, line: expectations.OptionLine) -> SearchTexts:
        search = " ".join((line.question, line.area, line.topic))
        return cls(search, f"{search} {line.problem}")


def rulings_query(words: Sequence[str], owners: Iterable[str]) -> str:
    """The query for the ruled lines in issue bodies of the one owner that hold
    any of `words`, in the forge's grouped form. Raises `RulingsUnavailableError`
    for no word, no owner, owners that are more than one, or a query over the
    forge's length limit."""
    distinct = sorted(set(owners))
    if not words:
        raise RulingsUnavailableError(
            f"the question holds no word of {_SEARCH_WORD_MINIMUM} characters or more to search for"
        )
    if not distinct:
        raise RulingsUnavailableError("no tracked repository names an owner to search")
    if len(distinct) > 1:
        raise RulingsUnavailableError(
            f"the tracked repositories sit under {len(distinct)} owners "
            f"({', '.join(distinct)}); only one owner is searched"
        )
    return _within_limit(f"ruled_on AND ({' OR '.join(words)}) in:body is:issue user:{distinct[0]}")


@dataclass(frozen=True)
class Quote:
    """One ruled line, quoted: where it stands, its item's title, the day, and
    `entry`, the stored keys of the line as `aco brief` cuts it, with the dates
    as text."""

    repository: str
    item: int
    index: int
    title: str
    ruled_on: date
    entry: dict[str, object]


@dataclass(frozen=True)
class Nearest:
    """The nearest `QUOTE_LIMIT` quotes and how many more lines share a word."""

    quotes: tuple[Quote, ...]
    more: int


def _spoken(line: expectations.RuledLine) -> tuple[str, ...]:
    """The words of `line` that its rank reads."""
    if isinstance(line, expectations.YesNoLine):
        return (line.question or "", line.text)
    chosen = _chosen(line, cast(expectations.OptionRuling, line.decision))
    ruled = (
        (chosen.text,)
        if isinstance(chosen, expectations.OtherAnswer)
        else (chosen.name, chosen.effect)
    )
    return (line.question, line.text, *ruled, line.area, line.topic)


def _entry(line: expectations.RuledLine, briefed: dict[str, object]) -> dict[str, object]:
    """`briefed` with its dates as text and, for an option line, the typing, the
    card's hash and the recording and rollback it presented, as stored."""
    entry = {
        key: value.isoformat() if isinstance(value, date) else value
        for key, value in briefed.items()
    }
    if isinstance(line, expectations.YesNoLine):
        return entry
    typing = {
        "decision_kind": line.decision_kind.value,
        "area": line.area,
        "topic": line.topic,
        "card_hash": line.card_hash,
        "recording": line.recording,
        "rollback": line.rollback,
    }
    return {**entry, **{key: value for key, value in typing.items() if value is not None}}


def _scores(terms: Sequence[str], documents: Sequence[Sequence[str]]) -> list[float]:
    """Okapi BM25 of `terms` over each of `documents`, counted over them all."""
    counts = [Counter(document) for document in documents]
    average = sum(len(document) for document in documents) / len(documents)
    weights: dict[str, float] = {}
    for term in terms:
        holding = sum(1 for count in counts if term in count)
        weights[term] = math.log(1 + (len(documents) - holding + 0.5) / (holding + 0.5))
    return [
        sum(
            weights[term]
            * count[term]
            * (_BM25_K1 + 1)
            / (count[term] + _BM25_K1 * (1 - _BM25_B + _BM25_B * len(document) / average))
            for term in terms
        )
        for count, document in zip(counts, documents, strict=True)
    ]


def nearest(
    result: forge.RulingHits, *, rank: str, tracked: Iterable[str], asked: LineKey | None
) -> Nearest:
    """The ruled lines among the items of `result` that a member wrote in a
    `tracked` repository and that share a word of `rank`, `asked` left out,
    nearest first by BM25 over the lines found, ties newest ruling day first,
    then repository, item descending, line; the first `QUOTE_LIMIT`. Raises
    `RulingsUnavailableError` for an incomplete result."""
    if not result.complete:
        raise RulingsUnavailableError("the forge's search result is incomplete")
    found = [
        (
            Quote(
                repository,
                item.number,
                line.index,
                item.title,
                cast(date, line.ruled_on),
                _entry(line, briefed),
            ),
            _WORD.findall(" ".join(_spoken(line)).lower()),
        )
        for (repository, _), item in _members_items(result.items, tracked).items()
        for line, briefed in expectations.ruled_lines_briefed(item.body)
        if LineKey(repository, item.number, line.index) != asked
    ]
    if not found:
        return Nearest((), 0)
    terms = question_words(rank)
    scores = _scores(terms, [words for _, words in found])
    sharing = [
        (score, quote)
        for score, (quote, words) in zip(scores, found, strict=True)
        if any(term in words for term in terms)
    ]
    sharing.sort(
        key=lambda scored: (
            -scored[0],
            *_order(scored[1].ruled_on, scored[1].repository, scored[1].item, scored[1].index),
        )
    )
    return Nearest(tuple(quote for _, quote in sharing[:QUOTE_LIMIT]), len(sharing[QUOTE_LIMIT:]))


def rulings_json(found: Nearest, url: Callable[[Quote], str | None]) -> list[dict[str, object]]:
    """The `rulings` of the `read_rulings` answer: each quote's source, with the
    link `url` gives, before the keys of its line."""
    return [
        {
            "repository": quote.repository,
            "item": quote.item,
            "line": quote.index,
            "title": quote.title,
            "url": url(quote),
            **quote.entry,
        }
        for quote in found.quotes
    ]
