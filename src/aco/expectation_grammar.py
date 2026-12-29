"""The `[[expectation]]` entry grammar of a work-item body's `aco` block: the
accepted values, the card-field rules (the picture rules are `card_picture`'s),
the defects a stored entry can carry, its card hash, and the canonical rendering
of the entries. An entry carrying `withdrawn_on` is a withdrawn line, a question
its head took back before it was ruled; one carrying `option` tables is an
option line; any other is a ruled yes/no line, read-only history that no writer
adds and no entry may hold open. Pure; it never imports `body`, which calls it
while parsing and rendering a block and reports its `FieldDefect` pairs as
`ContractDefect`s.
"""

import argparse
import hashlib
import hmac
import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from enum import StrEnum
from typing import NamedTuple, cast

from .agent_identity import asked_by_defect
from .card_picture import picture_defect
from .card_rules import ASKED_BY, card_rule_defects
from .toml_text import toml_multiline_string, toml_string, toml_string_array


class FieldDefect(NamedTuple):
    """One refusal: the dotted `field` it is about and its `message`."""

    field: str
    message: str


# A ruled yes/no line stays readable: "later" is a legitimate final answer,
# an explicit, dated decision to defer, like "yes" and "no".
BLOCK_EXPECTATION_RULINGS = frozenset({"yes", "no", "later"})
# The three optional card fields an `[[expectation]]` entry may carry, read by the body parser: the
# operator-language question and example a card shows in place of `text`,
# and an inline-SVG picture. Absent entirely, a card falls back to `text` unchanged.
EXPECTATION_QUESTION_MAXIMUM_CHARACTERS = 160
# A chosen figure, not a measured one: a line holds at most five pictures
# (today plus four results), about 3 KB each.
OPTION_LINE_PICTURES_MAXIMUM_BYTES = 16 * 1024
OPTION_LETTERS = "ABCD"
# The `ruling` of an option line decided with the operator's own answer, and
# the key that holds that answer.
OTHER = "other"
# The day the head asked an option line; required until the line is ruled.
ASKED_ON = "asked_on"
# The keys of an open option line sent back to its head, and its optional note.
RETURNED_ON = "returned_on"
RETURNED_NOTE = "returned_note"
# The day a head withdrew a line nobody had ruled; beside `text` the line's only key.
WITHDRAWN_ON = "withdrawn_on"
OPTION_COUNT_MINIMUM = 2
_CONTENT_HASH_PREFIX = "sha256:"
_CONTENT_HASH_PATTERN = re.compile(rf"{_CONTENT_HASH_PREFIX}[0-9a-f]{{64}}")
_NOT_A_CONTENT_HASH = "must be sha256: followed by 64 lowercase hex digits"
_CAPTION_NEEDS_PICTURE = "needs a picture beside it"
_PICTURE = "picture"
SAME_AS_TODAY = "same_as_today"
_CAPTION = "caption"
NOT_A_LOCAL_DATE = "must be a TOML local date"


class DecisionKind(StrEnum):
    """What kind of decision an option line asks for."""

    PRODUCT = "product"
    TECHNICAL = "technical"
    DATA_RISK = "data_risk"
    MONEY = "money"
    ACCESS = "access"
    WORDING = "wording"
    RELEASE = "release"


class Undo(StrEnum):
    """Whether an option, once built, can be taken back."""

    REVERSIBLE = "reversible"
    FINAL = "final"


class RulingVia(StrEnum):
    """Who decided an option line and how the decision reached aco: the
    operator clicked on the board, a head transcribed his word from the
    chat, or he left the card unanswered and its recommendation stands."""

    BOARD = "board"
    CHAT = "chat"
    DEFAULT = "default"


# The card keys of an option line in rendering order after `text` and the
# decided state; all are required except `picture`, `caption`, `recording`,
# `rollback` and `attachments`; `caption` needs a picture beside it, and `recording` and
# `rollback` stand only together. `question` and `picture` are shared
# with the yes/no line, the others belong to the option line alone.
DECISION_KIND = "decision_kind"
RECOMMENDED = "recommended"
UNDO = "undo"
OPTIONS = "options"
RECORDING = "recording"
ROLLBACK = "rollback"
ATTACHMENTS = "attachments"
OPTION_LINE_KEYS = (
    "question",
    "problem",
    _PICTURE,
    _CAPTION,
    DECISION_KIND,
    "area",
    "topic",
    RECOMMENDED,
    "reason",
    RECORDING,
    ROLLBACK,
    ATTACHMENTS,
)
# The keys of a card: the line's own keys, then its options.
CARD_LINE_KEYS = ("text", *OPTION_LINE_KEYS)
CARD_KEYS = (*CARD_LINE_KEYS, OPTIONS)
OPTION_LINE_OPTIONAL_KEYS = frozenset({_PICTURE, _CAPTION, RECORDING, ROLLBACK, ATTACHMENTS})
_OPTION_LINE_ONLY_KEYS = frozenset(OPTION_LINE_KEYS) - {"question", _PICTURE}
_OPTION_LINE_REFUSED_KEYS = ("example",)
# Every key of one `[[expectation.option]]` table, in rendering order; an
# option carries at most one of `picture` and `same_as_today`, and `caption` only
# beside a picture.
OPTION_KEYS = (
    "name",
    "effect",
    _PICTURE,
    SAME_AS_TODAY,
    _CAPTION,
    "notice",
    "cost",
    UNDO,
    "undo_how",
    "contract",
)
OPTION_REQUIRED_KEYS = tuple(
    key for key in OPTION_KEYS if key not in {_PICTURE, SAME_AS_TODAY, _CAPTION}
)


def one_of(values: Sequence[str], word: str = "or") -> str:
    """`a, b, or c` -- the house wording of a list of accepted values."""
    return f"{', '.join(values[:-1])}, {word} {values[-1]}"


def _yes_no_ruling_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """A yes/no line is ruled history: one carrying neither `ruling` nor
    `ruled_on` is an open line no writer adds."""
    if "ruling" not in entry and "ruled_on" not in entry:
        return [FieldDefect(prefix, f"{prefix} is an open yes/no line; write an option card")]
    defects: list[FieldDefect] = []
    if entry.get("ruling") not in BLOCK_EXPECTATION_RULINGS:
        defects.append(
            FieldDefect(f"{prefix}.ruling", f"{prefix}.ruling must be yes, no, or later")
        )
    if type(entry.get("ruled_on")) is not date:
        defects.append(FieldDefect(f"{prefix}.ruled_on", f"{prefix}.ruled_on {NOT_A_LOCAL_DATE}"))
    return defects


def _expectation_question_defect(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "must be a non-empty string"
    if len(value) > EXPECTATION_QUESTION_MAXIMUM_CHARACTERS:
        return f"must be at most {EXPECTATION_QUESTION_MAXIMUM_CHARACTERS} characters"
    return None


def _non_empty_string_defect(value: object) -> str | None:
    return None if isinstance(value, str) and value.strip() else "must be a non-empty string"


def _member_defect(members: tuple[str, ...]) -> Callable[[object], str | None]:
    """The check that a value is one of an enumeration's `members`."""

    def defect(value: object) -> str | None:
        return None if value in members else f"must be {one_of(members)}"

    return defect


def _undo_defect(value: object) -> str | None:
    return None if value in tuple(Undo) else f"must be {Undo.REVERSIBLE} or {Undo.FINAL}"


def _letter_defect(letters: tuple[str, ...]) -> Callable[[object], str | None]:
    """The check that a value names one of the line's present `letters`;
    without a valid option count there are no letters to name, and the
    count's own refusal stands alone."""

    def defect(value: object) -> str | None:
        if not letters or value in letters:
            return None
        return f"must be one of {', '.join(letters)}"

    return defect


# The three optional `[[expectation]]` card fields, each with
# its own refusal-sentence check -- shared, in this fixed order, by the body
# parser's defects (`_block_expectation_optional_field_defects`), so the rule
# is owned once.
EXPECTATION_OPTIONAL_FIELDS: tuple[tuple[str, Callable[[object], str | None]], ...] = (
    ("question", _expectation_question_defect),
    ("example", _non_empty_string_defect),
    (_PICTURE, picture_defect),
)
_EXPECTATION_KNOWN_KEYS = frozenset(
    {"text", "ruling", "ruled_on", *(key for key, _ in EXPECTATION_OPTIONAL_FIELDS)}
)
_OPTION_TABLES = "option"
_OPTION_LINE_DECISION_KEYS = ("ruling", "ruled_on", "card_hash", "via")
# Everything an option line says about its state, in rendering order after `text`.
_OPTION_LINE_STATE_KEYS = (
    ASKED_ON,
    ASKED_BY,
    *_OPTION_LINE_DECISION_KEYS,
    OTHER,
    RETURNED_ON,
    RETURNED_NOTE,
)
# Every key a line of any form writes before its card keys, in rendering order.
_LINE_STATE_KEYS = ("text", WITHDRAWN_ON, *_OPTION_LINE_STATE_KEYS)
_OPTION_LINE_KNOWN_KEYS = frozenset(
    {
        "text",
        _OPTION_TABLES,
        *_OPTION_LINE_STATE_KEYS,
        *OPTION_LINE_KEYS,
        *_OPTION_LINE_REFUSED_KEYS,
    }
)


def is_option_line(entry: Mapping[str, object]) -> bool:
    """Whether `entry` is an option line: exactly when it carries `option`."""
    return _OPTION_TABLES in entry


def is_withdrawn_line(entry: Mapping[str, object]) -> bool:
    """Whether `entry` is a withdrawn line: exactly when it carries `withdrawn_on`."""
    return WITHDRAWN_ON in entry


def is_open_line(entry: Mapping[str, object]) -> bool:
    """Whether `entry` still waits for a ruling: neither ruled nor withdrawn."""
    return "ruling" not in entry and not is_withdrawn_line(entry)


def is_board_ruled_line(data: Mapping[str, object], line: int) -> bool:
    """Whether the block's `[[expectation]]` entry at the 1-based `line`, the index `aco
    rulings` prints, carries `via = "board"`: he ruled it on the board. Only a ruled option
    line carries `via`, so every other line and an index past the end answer no."""
    entries = data.get("expectation", [])
    if not isinstance(entries, list):
        return False
    listed = cast(list[object], entries)
    if not 1 <= line <= len(listed):
        return False
    entry = listed[line - 1]
    return (
        isinstance(entry, Mapping)
        and cast("Mapping[str, object]", entry).get("via") == RulingVia.BOARD
    )


def _field_defect(path: str, reason: str | None) -> list[FieldDefect]:
    return [] if reason is None else [FieldDefect(path, f"{path} {reason}")]


def _unknown_key_defects(prefix: str, keys: list[str]) -> list[FieldDefect]:
    return [FieldDefect(f"{prefix}.{key}", f"unknown key {prefix}.{key}") for key in keys]


def _option_tables(options: object) -> list[tuple[str, dict[str, object]]]:
    """Each option of `options` that is a table, with its own index suffix."""
    if not isinstance(options, list):
        return []
    return [
        (f"option[{position}]", cast(dict[str, object], option))
        for position, option in enumerate(cast(list[object], options))
        if isinstance(option, dict)
    ]


def _present_letters(options: object) -> tuple[str, ...]:
    """The option letters, by position, of a line whose option count is valid."""
    if not isinstance(options, list):
        return ()
    count = len(cast(list[object], options))
    valid = OPTION_COUNT_MINIMUM <= count <= len(OPTION_LETTERS)
    return tuple(OPTION_LETTERS[:count]) if valid else ()


def _partial_decision_defect(prefix: str, entry: dict[str, object]) -> FieldDefect:
    """The one refusal of a partial decided state: some but not all of
    `ruling`, `ruled_on`, `card_hash` and `via`, named by the first key
    missing after `ruling`, or by the first present one when `ruling` is
    missing."""
    after_ruling = _OPTION_LINE_DECISION_KEYS[1:]
    if "ruling" not in entry:
        beside = next(key for key in after_ruling if key in entry)
        return FieldDefect(f"{prefix}.ruling", f"{prefix} carries {beside} without ruling")
    missing = next(key for key in after_ruling if key not in entry)
    if missing == "ruled_on":
        return FieldDefect(f"{prefix}.ruled_on", f"{prefix} carries ruling without ruled_on")
    return FieldDefect(f"{prefix}.{missing}", f"{prefix} is ruled without {missing}")


def content_hash_defect(value: object) -> str | None:
    """Why `value` is no content hash, `sha256:` and 64 lowercase hex digits; `None` when it is
    one. Only its form is checked."""
    if isinstance(value, str) and _CONTENT_HASH_PATTERN.fullmatch(value):
        return None
    return _NOT_A_CONTENT_HASH


def _attachments_defect(value: object) -> str | None:
    """Why `value` is no list of different content hashes, the first cause alone; only the
    form of each is checked."""
    if not isinstance(value, list) or not value:
        return "must be a non-empty array of content hashes"
    entries = cast("list[object]", value)
    # Form first: an entry that is no string may be unhashable.
    if any(content_hash_defect(entry) is not None for entry in entries):
        return f"entries {_NOT_A_CONTENT_HASH}"
    if len(set(entries)) != len(entries):
        return "must not name a content hash twice"
    return None


def _ruling_defect(letters: tuple[str, ...]) -> Callable[[object], str | None]:
    """The check that a `ruling` is one of the line's present `letters` or
    `other`; without a valid option count the count's own refusal stands alone."""

    def defect(value: object) -> str | None:
        if not letters or value == OTHER or value in letters:
            return None
        return f"must be one of {one_of((*letters, OTHER))}"

    return defect


def _other_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """`other` belongs exactly to a line ruled `other` and is then a non-empty string."""
    path = f"{prefix}.{OTHER}"
    if entry.get("ruling") != OTHER:
        reason = f"belongs only to a line ruled {OTHER}" if OTHER in entry else None
        return _field_defect(path, reason)
    if OTHER not in entry:
        return _field_defect(path, f"is required when ruling is {OTHER}")
    return _field_defect(path, _non_empty_string_defect(entry[OTHER]))


def _returned_defects(
    prefix: str, entry: dict[str, object], *, open_line: bool
) -> list[FieldDefect]:
    """`returned_on` and `returned_note` belong to an open line: a date, and
    beside it an optional non-empty note."""
    on_path, note_path = f"{prefix}.{RETURNED_ON}", f"{prefix}.{RETURNED_NOTE}"
    if not open_line:
        return [
            *_field_defect(
                on_path, "belongs only to an open line" if RETURNED_ON in entry else None
            ),
            *_field_defect(
                note_path, "belongs only to an open line" if RETURNED_NOTE in entry else None
            ),
        ]
    on_reason = None
    if RETURNED_ON in entry and type(entry[RETURNED_ON]) is not date:
        on_reason = NOT_A_LOCAL_DATE
    if RETURNED_NOTE not in entry:
        note_reason = None
    elif RETURNED_ON not in entry:
        note_reason = "needs returned_on beside it"
    else:
        note_reason = _non_empty_string_defect(entry[RETURNED_NOTE])
    return [*_field_defect(on_path, on_reason), *_field_defect(note_path, note_reason)]


def _ruled_before_asked(entry: dict[str, object]) -> str | None:
    """A line cannot be ruled before the day it was asked; a ruled line
    without `asked_on` has nothing to compare."""
    asked_on, ruled_on = entry.get(ASKED_ON), entry["ruled_on"]
    if type(asked_on) is not date or type(ruled_on) is not date or ruled_on >= asked_on:
        return None
    return f"{ruled_on.isoformat()} is before asked_on {asked_on.isoformat()}"


def _option_line_decision_defects(
    prefix: str, entry: dict[str, object], letters: tuple[str, ...]
) -> list[FieldDefect]:
    present = tuple(key in entry for key in _OPTION_LINE_DECISION_KEYS)
    if not any(present):
        return [
            *_other_defects(prefix, entry),
            *_returned_defects(prefix, entry, open_line=True),
        ]
    if not all(present):
        return [_partial_decision_defect(prefix, entry)]
    ruled_on_reason = None if type(entry["ruled_on"]) is date else NOT_A_LOCAL_DATE
    return [
        *_field_defect(f"{prefix}.ruling", _ruling_defect(letters)(entry["ruling"])),
        *_field_defect(f"{prefix}.ruled_on", ruled_on_reason or _ruled_before_asked(entry)),
        *_field_defect(f"{prefix}.card_hash", content_hash_defect(entry["card_hash"])),
        *_field_defect(f"{prefix}.via", _member_defect(tuple(RulingVia))(entry["via"])),
        *_other_defects(prefix, entry),
        *_returned_defects(prefix, entry, open_line=False),
    ]


def _option_line_key_defects(
    prefix: str, entry: dict[str, object], letters: tuple[str, ...]
) -> list[FieldDefect]:
    checks: dict[str, Callable[[object], str | None]] = {
        "question": _expectation_question_defect,
        DECISION_KIND: _member_defect(tuple(DecisionKind)),
        RECOMMENDED: _letter_defect(letters),
        RECORDING: content_hash_defect,
        ATTACHMENTS: _attachments_defect,
    }
    defects: list[FieldDefect] = []
    for key in OPTION_LINE_KEYS:
        path = f"{prefix}.{key}"
        if key not in entry:
            if key not in OPTION_LINE_OPTIONAL_KEYS:
                defects.append(FieldDefect(path, f"{path} is required"))
        elif key != _PICTURE:
            defects.extend(
                _field_defect(path, checks.get(key, _non_empty_string_defect)(entry[key]))
            )
    if _CAPTION in entry and _PICTURE not in entry:
        defects.extend(_field_defect(f"{prefix}.{_CAPTION}", _CAPTION_NEEDS_PICTURE))
    for key, partner in ((RECORDING, ROLLBACK), (ROLLBACK, RECORDING)):
        if partner in entry and key not in entry:
            defects.extend(_field_defect(f"{prefix}.{key}", f"is required beside {partner}"))
    defects.extend(
        FieldDefect(f"{prefix}.{key}", f"{prefix}.{key} does not belong on an option line")
        for key in _OPTION_LINE_REFUSED_KEYS
        if key in entry
    )
    return defects


def _option_result_defects(path: str, option: dict[str, object]) -> list[FieldDefect]:
    has_picture, has_same_as_today = _PICTURE in option, SAME_AS_TODAY in option
    if has_same_as_today and option[SAME_AS_TODAY] is not True:
        return _field_defect(f"{path}.{SAME_AS_TODAY}", "must be true")
    if has_same_as_today and has_picture:
        return [
            FieldDefect(
                f"{path}.{SAME_AS_TODAY}",
                f"{path} must carry at most one of picture and same_as_today = true",
            )
        ]
    if _CAPTION in option and not has_picture:
        return _field_defect(f"{path}.{_CAPTION}", _CAPTION_NEEDS_PICTURE)
    return []


def _option_defects(path: str, option: dict[str, object]) -> list[FieldDefect]:
    defects: list[FieldDefect] = []
    for key in OPTION_REQUIRED_KEYS:
        key_path = f"{path}.{key}"
        if key not in option:
            defects.append(FieldDefect(key_path, f"{key_path} is required"))
            continue
        check = _undo_defect if key == UNDO else _non_empty_string_defect
        defects.extend(_field_defect(key_path, check(option[key])))
    defects.extend(_option_result_defects(path, option))
    if _CAPTION in option:
        defects.extend(
            _field_defect(f"{path}.{_CAPTION}", _non_empty_string_defect(option[_CAPTION]))
        )
    return defects


def _options_defects(prefix: str, options: object) -> list[FieldDefect]:
    path = f"{prefix}.{_OPTION_TABLES}"
    if not isinstance(options, list):
        return [FieldDefect(path, f"{path} must be an array of tables")]
    tables = cast(list[object], options)
    defects: list[FieldDefect] = []
    if not _present_letters(tables):
        maximum = len(OPTION_LETTERS)
        defects.append(
            FieldDefect(path, f"{prefix} must carry {OPTION_COUNT_MINIMUM} to {maximum} options")
        )
    for position, option in enumerate(tables):
        option_path = f"{path}[{position}]"
        if isinstance(option, dict):
            defects.extend(_option_defects(option_path, cast(dict[str, object], option)))
        else:
            defects.append(FieldDefect(option_path, f"{option_path} must be a table"))
    return defects


def _option_line_pictures(prefix: str, entry: dict[str, object]) -> Iterator[tuple[str, object]]:
    """Every picture of an option line with its own field path: today's
    first, then each option's result in order."""
    if _PICTURE in entry:
        yield f"{prefix}.{_PICTURE}", entry[_PICTURE]
    for suffix, option in _option_tables(entry[_OPTION_TABLES]):
        if _PICTURE in option:
            yield f"{prefix}.{suffix}.{_PICTURE}", option[_PICTURE]


def _option_line_picture_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    pictures = list(_option_line_pictures(prefix, entry))
    defects = [
        defect
        for path, picture in pictures
        for defect in _field_defect(path, picture_defect(picture))
    ]
    total = sum(len(picture.encode("utf-8")) for _, picture in pictures if isinstance(picture, str))
    if total > OPTION_LINE_PICTURES_MAXIMUM_BYTES:
        defects.append(
            FieldDefect(
                prefix,
                f"{prefix} pictures must total at most {OPTION_LINE_PICTURES_MAXIMUM_BYTES} bytes",
            )
        )
    return defects


def _card_rule_field_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """Line 14's rules for the words of an open or returned card; a ruled card is exempt."""
    if "ruling" in entry:
        return []
    return [
        FieldDefect(*defect)
        for defect in card_rule_defects(prefix, entry, _option_tables(entry[_OPTION_TABLES]))
    ]


def _asked_on_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """`asked_on` is a TOML local date, and required until the line is ruled."""
    path = f"{prefix}.{ASKED_ON}"
    if ASKED_ON not in entry:
        return _field_defect(path, None if "ruling" in entry else "is required")
    return _field_defect(path, None if type(entry[ASKED_ON]) is date else NOT_A_LOCAL_DATE)


def _asked_by_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """`asked_by` is optional, on a ruled line too, and an opaque one-line role name."""
    if ASKED_BY not in entry:
        return []
    return _field_defect(f"{prefix}.{ASKED_BY}", asked_by_defect(entry[ASKED_BY]))


def _option_line_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """An option line's defects after `text`, in the fixed order: decided
    asked day and role, decided state, then the card's (`option_card_defects`)."""
    letters = _present_letters(entry[_OPTION_TABLES])
    return [
        *_asked_on_defects(prefix, entry),
        *_asked_by_defects(prefix, entry),
        *_option_line_decision_defects(prefix, entry, letters),
        *option_card_defects(prefix, entry),
    ]


def option_card_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """The defects of an option line's card in the fixed order: line keys, options,
    pictures, picture budget, unknown keys, card rules."""
    options = entry[_OPTION_TABLES]
    return [
        *_option_line_key_defects(prefix, entry, _present_letters(options)),
        *_options_defects(prefix, options),
        *_option_line_picture_defects(prefix, entry),
        *_unknown_key_defects(prefix, sorted(set(entry) - _OPTION_LINE_KNOWN_KEYS)),
        *(
            defect
            for suffix, option in _option_tables(options)
            for defect in _unknown_key_defects(
                f"{prefix}.{suffix}", sorted(set(option) - set(OPTION_KEYS))
            )
        ),
        *_card_rule_field_defects(prefix, entry),
    ]


def _edited_ruled_card_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """A ruled option line whose stored `card_hash` no longer matches the
    card it carries: someone edited the card after the decision."""
    stored = entry.get("card_hash")
    if stored is None or (isinstance(stored, str) and shows_card(entry, stored)):
        return []
    return [
        FieldDefect(
            f"{prefix}.card_hash",
            f"{prefix} was edited after its ruling; a changed ruling is a new line",
        )
    ]


def _block_expectation_optional_field_defects(
    prefix: str, entry: dict[str, object]
) -> list[FieldDefect]:
    defects: list[FieldDefect] = []
    for key, check in EXPECTATION_OPTIONAL_FIELDS:
        if key not in entry:
            continue
        reason = check(entry[key])
        if reason is not None:
            defects.append(FieldDefect(f"{prefix}.{key}", f"{prefix}.{key} {reason}"))
    return defects


def _yes_no_line_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    keys = set(entry)
    return [
        *_yes_no_ruling_defects(prefix, entry),
        *_block_expectation_optional_field_defects(prefix, entry),
        *(
            FieldDefect(
                f"{prefix}.{key}", f"{prefix}.{key} belongs to an option line; this line has none"
            )
            for key in sorted(keys & _OPTION_LINE_ONLY_KEYS)
        ),
        *_unknown_key_defects(
            prefix, sorted(keys - _EXPECTATION_KNOWN_KEYS - _OPTION_LINE_ONLY_KEYS)
        ),
    ]


def _withdrawn_line_defects(prefix: str, entry: dict[str, object]) -> list[FieldDefect]:
    """A withdrawn line's defects after `text`: its date, then every other
    key in the order the entry writes them."""
    date_reason = None if type(entry[WITHDRAWN_ON]) is date else NOT_A_LOCAL_DATE
    return [
        *_field_defect(f"{prefix}.{WITHDRAWN_ON}", date_reason),
        *(
            FieldDefect(f"{prefix}.{key}", f"{prefix}.{key} does not belong on a withdrawn line")
            for key in entry
            if key not in {"text", WITHDRAWN_ON}
        ),
    ]


def _entry_form_defects(
    table: dict[str, object],
) -> Callable[[str, dict[str, object]], list[FieldDefect]]:
    """The defects of the form `table` takes, a withdrawn line judged first."""
    if is_withdrawn_line(table):
        return _withdrawn_line_defects
    return _option_line_defects if is_option_line(table) else _yes_no_line_defects


def line_text_defects(prefix: str, entry: Mapping[str, object]) -> list[FieldDefect]:
    """The check every line form starts with: its `text` is a non-empty string."""
    return _field_defect(f"{prefix}.text", _non_empty_string_defect(entry.get("text")))


def _block_expectation_entry_defects(index: int, entry: object) -> list[FieldDefect]:
    prefix = f"expectation[{index}]"
    if not isinstance(entry, dict):
        return [FieldDefect(prefix, f"{prefix} must be a table")]
    table = cast(dict[str, object], entry)
    form_defects = _entry_form_defects(table)
    defects = [
        *line_text_defects(prefix, table),
        *form_defects(prefix, table),
    ]
    if defects or not is_option_line(table):
        return defects
    return _edited_ruled_card_defects(prefix, table)


def block_expectation_defects(entries: list[object]) -> list[FieldDefect]:
    return [
        defect
        for index, entry in enumerate(entries)
        for defect in _block_expectation_entry_defects(index, entry)
    ]


def _present_values(table: Mapping[str, object], keys: tuple[str, ...]) -> dict[str, object]:
    """`table`'s values for `keys`, a key absent or `None` left out."""
    return {key: table[key] for key in keys if table.get(key) is not None}


def card_hash(entry: Mapping[str, object]) -> str:
    """The hash of exactly the fields an option line's card shows, over
    parsed values: the present covered keys as compact, key-sorted JSON in
    UTF-8, hashed with SHA-256 and written `sha256:<64 lowercase hex>`
    (BODY-89). A key absent from `entry`, or `None`, is left out, so a
    covered key added later leaves every hash of a line without it unchanged."""
    covered = _present_values(entry, ("text", *OPTION_LINE_KEYS))
    options = cast(list[Mapping[str, object]], entry[_OPTION_TABLES])
    covered["options"] = [_present_values(option, OPTION_KEYS) for option in options]
    return canonical_hash(covered)


def canonical_hash(value: Mapping[str, object]) -> str:
    """The `content_hash` of `value` as compact, key-sorted JSON in UTF-8: the one
    canonical-JSON hash of a card and of a quoted record."""
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return content_hash(canonical.encode("utf-8"))


def card_entry(card: Mapping[str, object]) -> dict[str, object]:
    """The option-line entry a card, as `ask` takes it, shows: its `text`, every key
    but `options` as sent, and its `options` as the `option` tables."""
    keys = {key: value for key, value in card.items() if key not in ("text", OPTIONS)}
    return {"text": card.get("text"), **keys, _OPTION_TABLES: card.get(OPTIONS, [])}


def shows_card(entry: Mapping[str, object], shown_hash: str) -> bool:
    """Whether `shown_hash` is the hash of the card `entry` shows now."""
    return hmac.compare_digest(card_hash(entry).encode("utf-8"), shown_hash.encode("utf-8"))


def content_hash(content: bytes) -> str:
    """`content` hashed with SHA-256 and written `sha256:<64 lowercase hex>`, the
    one format of a card hash and of an item body's hash (ITEM-70)."""
    return f"{_CONTENT_HASH_PREFIX}{hashlib.sha256(content).hexdigest()}"


def hash_hex(digest: str) -> str:
    """The 64 lowercase hex digits of a `content_hash`: the name a stored file of that content
    carries."""
    return digest.removeprefix(_CONTENT_HASH_PREFIX)


def hash_argument(text: str) -> str:
    """An argparse `type` for a hash `content_hash` wrote; any other text is refused."""
    if _CONTENT_HASH_PATTERN.fullmatch(text) is None:
        raise argparse.ArgumentTypeError(_NOT_A_CONTENT_HASH)
    return text


def _rendered_value(key: str, value: object) -> str:
    if key == _PICTURE:
        return f"{key} = {toml_multiline_string(cast(str, value))}"
    if isinstance(value, date):
        return f"{key} = {value.isoformat()}"
    if isinstance(value, list):
        return f"{key} = {toml_string_array(cast(list[object], value))}"
    if value is True:
        return f"{key} = true"
    return f"{key} = {toml_string(value)}"


def _rendered_present(table: Mapping[str, object], keys: tuple[str, ...]) -> list[str]:
    return [_rendered_value(key, table[key]) for key in keys if key in table]


def render_expectations(data: Mapping[str, object]) -> list[str]:
    """Every `[[expectation]]` entry in canonical order (BODY-88): `text`,
    a withdrawn line's `withdrawn_on`, `asked_on`, `asked_by`, the decided state,
    `other`, the open line's `returned_on` and
    `returned_note`, the card keys of its form, then each option table;
    a key is written only when present, and a line's own keys always come
    before its option tables, which TOML would otherwise bind them to."""
    lines: list[str] = []
    for expectation in cast(list[dict[str, object]], data.get("expectation", [])):
        option_line = is_option_line(expectation)
        lines.extend(("", "[[expectation]]"))
        lines.extend(_rendered_present(expectation, _LINE_STATE_KEYS))
        card_keys = OPTION_LINE_KEYS if option_line else ("question", "example", _PICTURE)
        lines.extend(_rendered_present(expectation, card_keys))
        for option in cast(list[dict[str, object]], expectation.get(_OPTION_TABLES, [])):
            lines.extend(("", "[[expectation.option]]", *_rendered_present(option, OPTION_KEYS)))
    return lines
