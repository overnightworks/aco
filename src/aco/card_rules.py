"""Line 14's rules for the words of an open option card: no issue numbers, paths,
file names, code names or flags outside `contract`; a short `problem` and `rollback`; option
names of two to five words; one-line `area`, `topic` and option names. It also holds
the text predicates every typed table of the block shares. Pure; it
returns `(field, message)` pairs and imports nothing from the expectation
grammar, which wraps them in its own defect type.
"""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from typing import TypeGuard

from .protocol import has_line_control

DAY_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)

FILE_EXTENSIONS = (
    "py",
    "ts",
    "svelte",
    "js",
    "md",
    "toml",
    "json",
    "yml",
    "yaml",
    "html",
    "css",
    "sh",
)
LINE_TEXT_KEYS = ("question", "problem", "caption", "area", "topic", "reason", "rollback")
OPTION_TEXT_KEYS = ("name", "effect", "caption", "notice", "cost", "undo_how")
# The key naming the role that asked: beside `asked_on` on an option line, a key of its own in a
# step table.
ASKED_BY = "asked_by"
ASKED_BY_MINIMUM_LENGTH = 1
ASKED_BY_MAXIMUM_LENGTH = 512
PROBLEM_MAXIMUM_WORDS = 20
STEP_MAXIMUM_WORDS = 15
OPTION_NAME_MINIMUM_WORDS = 2
OPTION_NAME_MAXIMUM_WORDS = 5
_SHORT_STATEMENT_KEYS = frozenset({"problem", "rollback"})
_ONE_LINE_KEYS = frozenset({"area", "topic", "name"})
_OPENING_PUNCTUATION = "„“”\"'»«([{"
_CLOSING_PUNCTUATION = "„“”\"'»«)]},;:!?."
_EXTENSIONS = "|".join(FILE_EXTENSIONS)
_ISSUE_NUMBER = re.compile(r"(?<!\w)#\d+")
_PATH = re.compile(rf"^(?:\./|~/|/[A-Za-z])|://|/[^/]*\.(?:{_EXTENSIONS})$")
_FILE_NAME = re.compile(rf"[^/]*\.(?:{_EXTENSIONS})")
_WORD = re.compile(r"\w+")
_SNAKE_CASE = re.compile(r"[a-zäöüß]++(?:_[a-zäöüß0-9]++)++")
_CAMEL_CASE = re.compile(r"[a-zäöüß]{2,}+[A-ZÄÖÜ][a-zäöüß]")
_FLAG = re.compile(r"(?<!\S)--[A-Za-z]")


def _tokens(text: str) -> Iterator[str]:
    """The whitespace-separated words of `text` without the quotes, brackets and
    sentence punctuation around them."""
    for word in text.split():
        yield word.lstrip(_OPENING_PUNCTUATION).rstrip(_CLOSING_PUNCTUATION)


def _has_token(pattern: re.Pattern[str]) -> Callable[[str], bool]:
    return lambda text: any(pattern.search(token) for token in _tokens(text))


def _has_word(pattern: re.Pattern[str], *, whole: bool) -> Callable[[str], bool]:
    """Whether a word of the text, from its first character on, matches `pattern`."""
    match = pattern.fullmatch if whole else pattern.match
    return lambda text: any(match(word) for word in _WORD.findall(text))


def _has_file_name(text: str) -> bool:
    return any(_FILE_NAME.fullmatch(token) for token in _tokens(text))


# What `text` must not contain, in the order the sentences print.
_JARGON_RULES: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("an issue number", lambda text: _ISSUE_NUMBER.search(text) is not None),
    ("a path", _has_token(_PATH)),
    ("a file name", _has_file_name),
    ("a backtick", lambda text: "`" in text),
    ("a snake case name", _has_word(_SNAKE_CASE, whole=True)),
    ("a camel case name", _has_word(_CAMEL_CASE, whole=False)),
    ("a flag", lambda text: _FLAG.search(text) is not None),
)


def word_count(text: str) -> int:
    """The whitespace-separated words of `text`: the one count every word limit uses."""
    return len(text.split())


def is_one_line(text: str) -> bool:
    """Whether `text` holds no line break at all, a trailing one included."""
    return text == "".join(text.splitlines())


def written_day(value: object) -> date | None:
    """The day `value` writes as `YYYY-MM-DD` in ASCII digits, `None` for any other text."""
    if not isinstance(value, str) or DAY_PATTERN.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def is_non_blank_text(value: object) -> TypeGuard[str]:
    """Whether `value` is a string with something other than whitespace in it."""
    return isinstance(value, str) and bool(value.strip())


def is_one_line_text(value: object) -> bool:
    """Whether `value` is a non-blank string that `has_line_control` accepts."""
    return is_non_blank_text(value) and not has_line_control(value)


def asked_by_defect(value: object) -> str | None:
    """Why `value` is no `asked_by`, the opaque one-line role name of an option line or a
    step table that asked, unpadded and of at most `ASKED_BY_MAXIMUM_LENGTH` characters;
    `None` when it is one."""
    if (
        isinstance(value, str)
        and is_one_line_text(value)
        and value == value.strip()
        and ASKED_BY_MINIMUM_LENGTH <= len(value) <= ASKED_BY_MAXIMUM_LENGTH
    ):
        return None
    return f"must be one unpadded non-empty line of at most {ASKED_BY_MAXIMUM_LENGTH} characters"


def _length_reasons(key: str, text: str) -> Iterator[str]:
    words = word_count(text)
    if key in _SHORT_STATEMENT_KEYS and words > PROBLEM_MAXIMUM_WORDS:
        yield f"must be at most {PROBLEM_MAXIMUM_WORDS} words"
    if key == "name" and not OPTION_NAME_MINIMUM_WORDS <= words <= OPTION_NAME_MAXIMUM_WORDS:
        yield f"must be {OPTION_NAME_MINIMUM_WORDS} to {OPTION_NAME_MAXIMUM_WORDS} words"
    if key in _ONE_LINE_KEYS and (text != text.strip() or not is_one_line(text)):
        yield "must be one line without spaces around it"


def _text_reasons(key: str, text: str) -> Iterator[str]:
    for phrase, found in _JARGON_RULES:
        if found(text):
            yield f"must not contain {phrase}"
    yield from _length_reasons(key, text)


def _checked_texts(
    prefix: str, line: Mapping[str, object], options: Sequence[tuple[str, Mapping[str, object]]]
) -> Iterator[tuple[str, str, str]]:
    """Each checked string of the card as `(path, key, text)`, the line's first."""
    for owner, table, keys in (
        (prefix, line, LINE_TEXT_KEYS),
        *((f"{prefix}.{suffix}", option, OPTION_TEXT_KEYS) for suffix, option in options),
    ):
        for key in keys:
            text = table.get(key)
            if isinstance(text, str) and text.strip():
                yield f"{owner}.{key}", key, text


def card_rule_defects(
    prefix: str, line: Mapping[str, object], options: Sequence[tuple[str, Mapping[str, object]]]
) -> list[tuple[str, str]]:
    """`(field, message)` for every rule an open option card breaks; `options`
    pairs each option table with its path suffix under `prefix`."""
    return [
        (path, f"{path} {reason}")
        for path, key, text in _checked_texts(prefix, line, options)
        for reason in _text_reasons(key, text)
    ]
