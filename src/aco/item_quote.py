"""The words table of a record that quotes the operator: his `text` verbatim, its `source` and
its content `hash`, which must be the hash of the `text` and `source` the table carries now, so
an edit of a quote in place is a defect. The text is never stripped or normalised: a rewrite
writes it as it was read."""

from collections.abc import Mapping
from typing import cast

from .card_rules import is_non_blank_text, is_one_line, is_one_line_text
from .expectation_grammar import canonical_hash, content_hash_defect
from .toml_text import toml_multiline_string, toml_string

TEXT_KEY = "text"
SOURCE_KEY = "source"
HASH_KEY = "hash"
_KNOWN_KEYS = frozenset((TEXT_KEY, SOURCE_KEY, HASH_KEY))


# Each key beside the check its value passes and the sentence that refuses it.
_VALUE_RULES = (
    (TEXT_KEY, is_non_blank_text, "must be a non-empty string"),
    (SOURCE_KEY, is_one_line_text, "must be a non-empty one-line string"),
)


def _hash_of(text: str, source: str) -> str:
    return canonical_hash({TEXT_KEY: text, SOURCE_KEY: source})


def words_defects(value: object, path: str) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the words table `value` found at `path`: a
    non-table, then `text`, `source`, `hash` and the other keys sorted. A `hash` of the right
    form is compared with the hash of `text` and `source` only when both are valid."""
    if not isinstance(value, dict):
        return [(path, f"{path} must be a table")]
    table = cast("dict[str, object]", value)
    defects = [
        (f"{path}.{name}", f"{path}.{name} {reason}")
        for name, is_valid, reason in _VALUE_RULES
        if not is_valid(table.get(name))
    ]
    hash_field = f"{path}.{HASH_KEY}"
    hash_reason = content_hash_defect(table.get(HASH_KEY))
    if hash_reason is not None:
        defects.append((hash_field, f"{hash_field} {hash_reason}"))
    elif not defects and table[HASH_KEY] != _hash_of(
        cast(str, table[TEXT_KEY]), cast(str, table[SOURCE_KEY])
    ):
        edited = f"{path} was edited after it was recorded; a corrected quote is recorded anew"
        defects.append((hash_field, edited))
    defects.extend(
        (f"{path}.{name}", f"unknown key {path}.{name}")
        for name in sorted(set(table) - _KNOWN_KEYS)
    )
    return defects


def quote_defects(parent: Mapping[str, object], key: str, path: str) -> list[tuple[str, str]]:
    """The `(field, message)` refusals of the words table `parent[key]` found at `path`."""
    return words_defects(parent.get(key), path)


def quote_table(text: str, source: str) -> dict[str, str]:
    """The words table of `text` as said at `source`, stamped with the `hash` of the two as
    compact, key-sorted JSON (BODY-169); `text` is stored as given."""
    return {TEXT_KEY: text, SOURCE_KEY: source, HASH_KEY: _hash_of(text, source)}


def _rendered_text(text: str) -> str:
    return toml_string(text) if is_one_line(text) else toml_multiline_string(text)


def render_quote(table: Mapping[str, object], path: str, *, in_array: bool = False) -> list[str]:
    """The block lines of a words table `words_defects` has found valid, under the header
    `[path]`, or `[[path]]` for an entry of an array of them."""
    return [
        "",
        f"[[{path}]]" if in_array else f"[{path}]",
        f"{TEXT_KEY} = {_rendered_text(cast(str, table[TEXT_KEY]))}",
        f"{SOURCE_KEY} = {toml_string(table[SOURCE_KEY])}",
        f"{HASH_KEY} = {toml_string(table[HASH_KEY])}",
    ]
