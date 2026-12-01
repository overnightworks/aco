"""Made-up `[said_twice]` tables of a block, and the body that carries one written key by key."""

from datetime import date

from attempt_tables import written_by_hand

HASH = "sha256:" + "0123456789abcdef" * 4
WORDS: dict[str, object] = {
    "text": "I said this last week already.",
    "source": "chat with the head",
    "hash": HASH,
}
RECORD: dict[str, object] = {
    "cause": "not_found",
    "concerns": "example/repo#12, line 1",
    "said_on": date(2026, 11, 20),
    "recorded_by": "chief",
    "words": WORDS,
}
# A line of three backticks, a tilde line, a trailing space and a line break: what must not
# end the block's fence, and what a rewrite must not strip.
FENCE_TEXT = "first\n```\n~~~\nlast \n"


def hand_written(table: dict[str, object]) -> str:
    """The body `written_by_hand` makes of `table` as the block's `[said_twice]`."""
    return written_by_hand("said_twice", table)
