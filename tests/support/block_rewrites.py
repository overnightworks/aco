"""The block data a body holds after one write of its block, by the codec's rewrite and by
`aco item edit`'s writer, so a table test states only which table it expects back, and what a
write to the record alone leaves of the rest."""

import re

from github_fixtures import FakeForge

from aco import body, cmd_item_edit, forge
from aco.decide import FreshItem

_ITEM_NUMBER = 7


def data_after_codec_rewrite(held: str) -> dict[str, object]:
    """The block data of `held` after the codec rewrote its block with another `next`."""
    located = body.locate_block(held)
    rewritten = body.replace_block(held, located, {**located.data, "next": "Other."})
    return body.locate_block(rewritten).data


def data_after_item_edit_write(held: str) -> dict[str, object]:
    """The block data a GitHub item stores after `aco item edit`'s writer changed its `next`."""
    located = body.locate_block(held)
    client = FakeForge()
    fresh = FreshItem(
        _ITEM_NUMBER, "", held, body.Storage.GITHUB, forge.ItemState.OPEN, located, True
    )

    cmd_item_edit.write_block_data(client, fresh, {**located.data, "next": "Weiter."})

    return body.locate_block(client.item_bodies[_ITEM_NUMBER]).data


def body_outside_record(held: str) -> tuple[str, str, str]:
    """What a write to `held`'s `[record]` alone leaves: the text before the block's interior,
    the interior with the `[record]` table cut out, and the text after it."""
    located = body.locate_block(held)
    interior = held[located.content_start : located.content_end]
    record_table = rf"^\[{body.RECORD_KEY}\]\n(?:[^\[\n].*\n)*"
    without_record = re.sub(record_table, "", interior, flags=re.MULTILINE)
    return held[: located.content_start], without_record, held[located.content_end :]
