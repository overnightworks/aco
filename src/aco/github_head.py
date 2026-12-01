"""The head of a `gh api -i` answer: its status line and header fields, split from the body."""

import re

_STATUS_LINE = re.compile(r"HTTP/\S+\s+(\d{3})")
_HEAD_END = re.compile(r"\r?\n\r?\n")


def split_answer(decoded: str) -> tuple[list[str], str]:
    """The header lines and the body of an `-i` answer. The head ends at its first blank line,
    or is the whole answer when the body is empty."""
    head, *body = _HEAD_END.split(decoded, maxsplit=1)
    return head.splitlines(), "".join(body)


def without_head(decoded: str) -> str:
    """The output of a failed `gh api -i` call behind its head block: the body and gh's own
    closing message, as a call without `-i` prints them. Output with no status line stays."""
    head, body = split_answer(decoded)
    return decoded if status(head) is None else body


def status(head: list[str]) -> int | None:
    """The status code of a response head's first line, `None` when it has no status line."""
    found = _STATUS_LINE.match(head[0]) if head else None
    return None if found is None else int(found.group(1))


def header(head: list[str], name: str) -> str | None:
    """The first non-empty value of the response header `name`."""
    fields = (line.partition(":") for line in head)
    values = (value.strip() for key, _colon, value in fields if key.lower() == name)
    return next((value for value in values if value), None)
