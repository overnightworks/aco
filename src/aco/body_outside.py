"""The block's table headers that stand on a line outside every fence. The block never
reads such a line, so a body holding one is refused instead of losing the table. The
array headers are data here; the caller names the other tables, each matched as `[name]` and
as `[[name]]`. Below `body`, this module returns plain findings and knows no defect type."""

import re
from collections.abc import Iterable
from typing import NamedTuple

from .body_fence import walk_fences

# A dotted name is one header: `expectation.option` reads `[[expectation . option]]` too.
_ARRAY_TABLES = ("expectation", "expectation.option", "slice")


class OutsideHeader(NamedTuple):
    """A table header as written, on its 1-based line."""

    header: str
    line: int


def _header(name: str, opening: str, closing: str) -> str:
    dotted = r"[ \t]*\.[ \t]*".join(re.escape(part) for part in name.split("."))
    return rf"{opening}[ \t]*{dotted}[ \t]*{closing}"


def _header_pattern(tables: Iterable[str]) -> re.Pattern[str]:
    """0 to 3 spaces of indent (four make an indented code block), blanks (spaces or
    tabs) inside the brackets and around the dot, trailing blanks and a trailing `#`
    comment."""
    names = tuple(tables)
    headers = (
        *(_header(name, r"\[\[", r"\]\]") for name in (*_ARRAY_TABLES, *names)),
        *(_header(name, r"\[", r"\]") for name in names),
    )
    return re.compile(rf"^ {{0,3}}(?P<header>{'|'.join(headers)})[ \t]*(?:#.*)?$")


def outside_headers(body: str, tables: Iterable[str]) -> tuple[OutsideHeader, ...]:
    """Every block table header of `body` that stands outside every fence, in body
    order; `tables` names the header of each single table, which the caller owns."""
    pattern = _header_pattern(tables)
    matches = ((index, pattern.match(text)) for index, text in walk_fences(body).outside_lines)
    return tuple(
        OutsideHeader(match.group("header"), index + 1)
        for index, match in matches
        if match is not None
    )


def outside_header_defects(
    body: str, tables: Iterable[str], block: str
) -> tuple[tuple[str, str], ...]:
    """One `(field, message)` finding per header of `outside_headers`, in body order: the
    `block` never reads it, so the board would not show it."""
    return tuple(
        (block, f"{found.header} on line {found.line} is outside the {block} block")
        for found in outside_headers(body, tables)
    )
