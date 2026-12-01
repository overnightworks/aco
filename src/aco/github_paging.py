"""A GitHub REST listing read one page per `gh api <path> -i` call and the parse of `gh`'s JSON
output into values.

A page's `Link` header names the next page and its absence ends the walk, so no page past the
last is ever requested; a last page that holds a full `per_page` of rows is read once more without
the response store's condition, because its kept head cannot show a `next` that appeared after it,
and the fresh answer replaces the kept page. Each page is one call of the caller's runner, which
counts it.
"""

import json
import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

from . import forge, github_head

API_ORIGIN = "https://api.github.com/"
_HEADER_FIELD = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+:")
_LINK_ENTRY = r'<([^>]*)>;\s*rel="([^"]*)"'
_LINK_VALUE = re.compile(rf"{_LINK_ENTRY}(?:,\s*{_LINK_ENTRY})*")
_LINK_ENTRY_PATTERN = re.compile(_LINK_ENTRY)
_NEXT = "next"
# gh 2.45 colorizes --jq output when it believes stdout is a TTY.
_ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
# The response store reads a call that carries this header without its condition and keeps its 200.
UNCACHED_HEADER = "Cache-Control: no-cache"


def _next_path(head: list[str]) -> str | None:
    link = github_head.header(head, "link")
    if link is None:
        return None
    if _LINK_VALUE.fullmatch(link) is None:
        raise forge.ForgeMalformedResponseError("GitHub returned a malformed Link header")
    targets = [url for url, relation in _LINK_ENTRY_PATTERN.findall(link) if relation == _NEXT]
    if not targets:
        return None
    if not targets[0].startswith(API_ORIGIN):
        raise forge.ForgeMalformedResponseError("GitHub returned a next link outside its API")
    return targets[0].removeprefix(API_ORIGIN)


def strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


def json_values(raw: str, description: str) -> tuple[object, ...]:
    """Parse compact NDJSON, pretty JSON, or a concatenated JSON sequence."""
    text = strip_ansi(raw).strip()
    decoder = json.JSONDecoder()
    values: list[object] = []
    offset = 0
    length = len(text)
    try:
        while offset < length:
            # `text` is stripped, so this skip always lands on a value to decode.
            while offset < length and text[offset].isspace():
                offset += 1
            value, offset = decoder.raw_decode(text, offset)
            values.append(value)
    except json.JSONDecodeError as error:
        raise forge.ForgeMalformedResponseError(
            f"GitHub returned invalid {description} JSON"
        ) from error
    return tuple(values)


def _per_page(path: str) -> int:
    values = parse_qs(urlsplit(path).query).get("per_page", [])
    if len(values) != 1 or not values[0].isdecimal():
        raise forge.ForgeMalformedResponseError(f"the listing page {path} names no one per_page")
    return int(values[0])


def _read_page(
    run: Callable[[list[str]], str], path: str, jq: str, description: str, *options: str
) -> tuple[tuple[object, ...], str | None]:
    """The rows of the page at `path` and the path of the next page, if any."""
    head, body = github_head.split_answer(run(["api", path, "-i", *options, "--jq", jq]))
    if github_head.status(head) is None:
        raise forge.ForgeMalformedResponseError("GitHub returned an answer without a header")
    if not all(_HEADER_FIELD.match(line) for line in head[1:]):
        raise forge.ForgeMalformedResponseError("GitHub returned a malformed header block")
    return json_values(body, description), _next_path(head)


def read_pages(
    run: Callable[[list[str]], str], path: str, jq: str, description: str
) -> tuple[object, ...]:
    """The values of every page of the listing at `path`, page after page, `jq` selecting
    exactly one value per row; `description` names a row in a malformed answer's refusal.

    Each page is one `run` of `api <path> -i --jq <jq>`; a failed one raises as `run` raises."""
    rows: list[object] = []
    next_path: str | None = path
    while next_path is not None:
        page_path = next_path
        per_page = _per_page(page_path)
        page, next_path = _read_page(run, page_path, jq, description)
        if next_path is None and len(page) == per_page:
            page, next_path = _read_page(run, page_path, jq, description, "-H", UNCACHED_HEADER)
        rows.extend(page)
    return tuple(rows)
