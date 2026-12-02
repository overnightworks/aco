"""Made-up `[said_twice]` tables of a block, and the body that carries one written key by key."""

from datetime import date

from attempt_tables import written_by_hand

from aco import item_quote

SOURCE = "chat with the head"
# The hash of `WORDS`' text and source as BODY-169 says it, computed by hand: a table of other
# words under it is an edited quote.
HASH = "sha256:40b2a3431229bb95643539b476399c62895d4409087da602b53065f97e022d96"
WORDS: dict[str, object] = {
    "text": "I said this last week already.",
    "source": SOURCE,
    "hash": HASH,
}
# Words whose hash was computed by hand from the sentence of BODY-169 (sha256 of the compact,
# key-sorted UTF-8 JSON of text and source), with a non-ASCII letter that must stay as it is.
HASHED_WORDS: dict[str, str] = {
    "text": "Das sagte ich schon, schön.",
    "source": "chat of 2026-11-30",
    "hash": "sha256:b983a79ea31b15bfcf736cb75710bb3ab3e42593222b6bb3d495c0f1234a8a13",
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


def words_of(text: str, source: str = SOURCE) -> dict[str, object]:
    """The words table of `text` said at `source`, stamped with its hash as aco writes it."""
    return {**item_quote.quote_table(text, source)}


def hand_written(table: dict[str, object]) -> str:
    """The body `written_by_hand` makes of `table` as the block's `[said_twice]`."""
    return written_by_hand("said_twice", table)
