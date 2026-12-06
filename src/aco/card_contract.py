"""The public contract of a card asked at the centre (`docs/specs/card-contract.spec.md`): the
card's JSON schema, its defects outside an item body, its `card_hash`, and the records of
the `ask` arguments and answer, read strictly from decoded JSON. The card grammar stays
the one owner of the card's keys, rules, defects and hash; this module owns only the wire.
Pure: it imports only the standard library, the grammar and the pure modules it imports,
so a library host that imports it loads no forge, store or command code.
"""

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import cast

from . import expectation_grammar as grammar
from .card_rules import (
    ASKED_BY,
    ASKED_BY_MAXIMUM_LENGTH,
    ASKED_BY_MINIMUM_LENGTH,
    DAY_PATTERN,
    asked_by_defect,
    written_day,
)

_CARD = "card"
MINIMUM_ITEM = 1
# GitHub's GraphQL `Int` is 32-bit signed: the narrowest number a forge item can carry.
MAXIMUM_ITEM = 2**31 - 1
OWNER_MAXIMUM_LENGTH = 39
NAME_MAXIMUM_LENGTH = 100
_NUL = "\x00"
# Fields whose values the grammar already restricts to a set of words, NUL character included.
_ENUM_KEYS = frozenset({grammar.DECISION_KIND, grammar.RECOMMENDED, grammar.UNDO})
# One line without tab or line break, and no space at either end.
_UNPADDED_LINE_PATTERN = r"^[^\t\n\r ](?:[^\t\n\r]*[^\t\n\r ])?$"
# JSON Schema patterns carry no flags and engines differ on whether `\d` means ASCII digits.
_DAY_SCHEMA_PATTERN = "^" + DAY_PATTERN.pattern.replace(r"\d", "[0-9]") + "$"
_CARD_NOT_AN_OBJECT = "card must be an object"
_ARGUMENTS_NOT_AN_OBJECT = "ask arguments must be an object"
_ANSWER_NOT_AN_OBJECT = "ask answer must be an object"

type _Check = Callable[[object], tuple[str, ...]]


class CardContractError(ValueError):
    """A card or a record the contract refuses; `defects` holds every sentence."""

    def __init__(self, defects: tuple[str, ...]) -> None:
        super().__init__("; ".join(defects))
        self.defects = defects


def _option_property(key: str) -> dict[str, object]:
    if key == grammar.SAME_AS_TODAY:
        return {"const": True}
    if key == grammar.UNDO:
        return {"type": "string", "enum": [undo.value for undo in grammar.Undo]}
    return {"type": "string"}


def _line_property(key: str) -> dict[str, object]:
    if key == grammar.DECISION_KIND:
        return {"type": "string", "enum": [kind.value for kind in grammar.DecisionKind]}
    if key == grammar.RECOMMENDED:
        return {"type": "string", "enum": list(grammar.OPTION_LETTERS)}
    return {"type": "string"}


def card_schema() -> dict[str, object]:
    """The JSON schema of one card: `text`, the option-line keys and its `options`."""
    options = {
        "type": "array",
        "minItems": grammar.OPTION_COUNT_MINIMUM,
        "maxItems": len(grammar.OPTION_LETTERS),
        "items": {
            "type": "object",
            "properties": {key: _option_property(key) for key in grammar.OPTION_KEYS},
            "required": list(grammar.OPTION_REQUIRED_KEYS),
            "additionalProperties": False,
        },
    }
    return {
        "type": "object",
        "properties": {
            **{key: _line_property(key) for key in grammar.CARD_LINE_KEYS},
            grammar.OPTIONS: options,
        },
        "required": [
            *(
                key
                for key in grammar.CARD_LINE_KEYS
                if key not in grammar.OPTION_LINE_OPTIONAL_KEYS
            ),
            grammar.OPTIONS,
        ],
        "additionalProperties": False,
    }


def ask_arguments_schema() -> dict[str, object]:
    """The JSON schema of the `ask` arguments: what JSON Schema can state of them, `card` as
    `card_schema()`. Whether a date exists, which characters a line may hold beyond line breaks
    and padding, and an `item` written `1.0` (an integer to JSON Schema) stay with
    `AskArguments.from_json`."""
    properties: dict[str, object] = {
        "repository": {"type": "string"},
        "item": {"type": "integer", "minimum": MINIMUM_ITEM, "maximum": MAXIMUM_ITEM},
        ASKED_BY: {
            "type": "string",
            "minLength": ASKED_BY_MINIMUM_LENGTH,
            "maxLength": ASKED_BY_MAXIMUM_LENGTH,
            "pattern": _UNPADDED_LINE_PATTERN,
        },
        grammar.ASKED_ON: {"type": "string", "pattern": _DAY_SCHEMA_PATTERN},
        _CARD: card_schema(),
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def card_defects(card: object) -> tuple[str, ...]:
    """Every defect sentence of one card as an `ask` caller sends it, empty when it has none:
    a card that is no object, each key outside the card keys, then the grammar's defects of
    the open option line the card would be, named under `card`, then a NUL character in a
    string the grammar does not already refuse."""
    if not isinstance(card, Mapping):
        return (_CARD_NOT_AN_OBJECT,)
    shown = cast(Mapping[str, object], card)
    unknown = sorted(key for key in shown if key not in grammar.CARD_KEYS)
    entry = grammar.card_entry({key: shown[key] for key in shown if key in grammar.CARD_KEYS})
    return (
        *(f"unknown key {_CARD}.{key}" for key in unknown),
        *(
            defect.message
            for defect in (
                *grammar.line_text_defects(_CARD, entry),
                *grammar.option_card_defects(_CARD, entry),
            )
        ),
        *card_nul_defects(shown),
    )


def card_nul_defects(card: Mapping[str, object]) -> tuple[str, ...]:
    """One defect per string of `card` (a card key's value or an option's) that holds a NUL
    character, named as the grammar names the field; a field of a fixed set of words stays
    with the grammar's own defect."""
    options = card.get(grammar.OPTIONS)
    tables = (
        [(f"option[{position}]", option) for position, option in enumerate(options)]
        if isinstance(options, list)
        else []
    )
    fields = [
        (f"{_CARD}.{key}", value)
        for key, value in card.items()
        if key not in _ENUM_KEYS | {grammar.OPTIONS}
    ]
    for table, option in tables:
        if isinstance(option, Mapping):
            fields.extend(
                (f"{_CARD}.{table}.{key}", value)
                for key, value in option.items()
                if key not in _ENUM_KEYS
            )
    return tuple(defect for path, value in fields for defect in _nul_defects(path, value))


def card_hash(card: Mapping[str, object]) -> str:
    """The `card_hash` of `card`, as the line it would be hashes in an item body; a card with
    a defect raises `CardContractError`."""
    defects = card_defects(card)
    if defects:
        raise CardContractError(defects)
    return grammar.card_hash(grammar.card_entry(card))


def _reasoned(key: str, reason: str | None) -> tuple[str, ...]:
    return () if reason is None else (f"{key} {reason}",)


def _nul_defects(key: str, value: object) -> tuple[str, ...]:
    return (
        (f"{key} must not contain a NUL character",)
        if isinstance(value, str) and _NUL in value
        else ()
    )


def _is_repository(value: str) -> bool:
    owner, separator, name = value.partition("/")
    return (
        bool(separator)
        and 0 < len(owner) <= OWNER_MAXIMUM_LENGTH
        and 0 < len(name) <= NAME_MAXIMUM_LENGTH
        and "/" not in name
    )


def repository_defects(value: object) -> tuple[str, ...]:
    """The defects of a `repository`: no string, a NUL character, or no `owner/name` within
    GitHub's limits."""
    if not isinstance(value, str):
        return ("repository must be a string",)
    shape = (
        ()
        if _is_repository(value)
        else (
            "repository must be owner/name within GitHub's limits "
            f"(owner {OWNER_MAXIMUM_LENGTH}, name {NAME_MAXIMUM_LENGTH} characters)",
        )
    )
    return (*_nul_defects("repository", value), *shape)


def item_defects(value: object) -> tuple[str, ...]:
    """The defects of an `item`: no integer or below `MINIMUM_ITEM`, or above `MAXIMUM_ITEM`."""
    if type(value) is not int or value < MINIMUM_ITEM:
        return ("item must be a positive integer",)
    return () if value <= MAXIMUM_ITEM else (f"item must be at most {MAXIMUM_ITEM}",)


def _asked_by_defects(value: object) -> tuple[str, ...]:
    return _reasoned(ASKED_BY, asked_by_defect(value))


def _asked_on_defects(value: object) -> tuple[str, ...]:
    reason = None if written_day(value) is not None else "must be a date written YYYY-MM-DD"
    return _reasoned(grammar.ASKED_ON, reason)


def _hash_defects(value: object) -> tuple[str, ...]:
    return _reasoned("card_hash", grammar.content_hash_defect(value))


def _written_defects(value: object) -> tuple[str, ...]:
    return () if isinstance(value, bool) else ("written must be a boolean",)


def _record_defects(
    value: object, not_an_object: str, checks: Mapping[str, _Check]
) -> tuple[str, ...]:
    """The defects of a record read from JSON: `not_an_object` alone, else each unknown key
    sorted, then per key of `checks` in order its absence or its value's defects."""
    if not isinstance(value, Mapping):
        return (not_an_object,)
    shown = cast(Mapping[str, object], value)
    return (
        *(f"unknown key {key}" for key in sorted(set(shown) - set(checks))),
        *(
            defect
            for key, check in checks.items()
            for defect in (check(shown[key]) if key in shown else (f"{key} is required",))
        ),
    )


def _read(value: object, not_an_object: str, checks: Mapping[str, _Check]) -> Mapping[str, object]:
    defects = _record_defects(value, not_an_object, checks)
    if defects:
        raise CardContractError(defects)
    return cast(Mapping[str, object], value)


_ARGUMENT_CHECKS: Mapping[str, _Check] = {
    "repository": repository_defects,
    "item": item_defects,
    ASKED_BY: _asked_by_defects,
    grammar.ASKED_ON: _asked_on_defects,
    _CARD: card_defects,
}
_ANSWER_CHECKS: Mapping[str, _Check] = {
    "card_hash": _hash_defects,
    "written": _written_defects,
}


@dataclass(frozen=True)
class AskArguments:
    """What a head asks the centre: the `repository` and `item` the card goes on, the role
    `asked_by`, the day `asked_on` and the `card`, read-only at its top level."""

    repository: str
    item: int
    asked_by: str
    asked_on: date
    card: Mapping[str, object]

    @classmethod
    def from_json(cls, value: object) -> AskArguments:
        """The arguments one decoded JSON value holds; a refusal names every defect."""
        read = _read(value, _ARGUMENTS_NOT_AN_OBJECT, _ARGUMENT_CHECKS)
        card = cast(Mapping[str, object], read[_CARD])
        return cls(
            repository=cast(str, read["repository"]),
            item=cast(int, read["item"]),
            asked_by=cast(str, read[ASKED_BY]),
            asked_on=date.fromisoformat(cast(str, read[grammar.ASKED_ON])),
            card=MappingProxyType(copy.deepcopy(dict(card))),
        )

    def to_json(self) -> dict[str, object]:
        """The arguments as JSON-ready values, sharing nothing with this record."""
        return {
            "repository": self.repository,
            "item": self.item,
            ASKED_BY: self.asked_by,
            grammar.ASKED_ON: self.asked_on.isoformat(),
            _CARD: copy.deepcopy(dict(self.card)),
        }


@dataclass(frozen=True)
class AskAnswer:
    """What the centre answers an ask: the `card_hash` and whether the card was `written`,
    true when it was new."""

    card_hash: str
    written: bool

    @classmethod
    def from_json(cls, value: object) -> AskAnswer:
        """The answer one decoded JSON value holds; a refusal names every defect."""
        read = _read(value, _ANSWER_NOT_AN_OBJECT, _ANSWER_CHECKS)
        return cls(card_hash=cast(str, read["card_hash"]), written=cast(bool, read["written"]))

    def to_json(self) -> dict[str, object]:
        return {"card_hash": self.card_hash, "written": self.written}
