"""`attachments` in the line `aco rulings --json` prints (RUL-30): present only on a line
that stores it, right before `options`."""

import json

import pytest
from option_cards import (
    ATTACHMENT_DIGESTS,
    attached_card,
    attached_keys,
    card,
    card_body,
    recorded_keys,
)

from aco import rulings
from aco.expectations import expectation_lines


@pytest.mark.parametrize(
    ("line_text", "last_keys", "printed"),
    [
        pytest.param(
            attached_card(),
            ["reason", "attachments", "options"],
            list(ATTACHMENT_DIGESTS),
            id="attachments-between-reason-and-options",
        ),
        pytest.param(
            attached_card(keys=recorded_keys() + attached_keys(*ATTACHMENT_DIGESTS)),
            ["rollback", "attachments", "options"],
            list(ATTACHMENT_DIGESTS),
            id="attachments-after-a-recordings-pair",
        ),
        pytest.param(card(), ["recommended", "reason", "options"], None, id="no-key-without-them"),
    ],
)
def test_a_line_prints_its_attachments_only_when_it_stores_them(
    line_text: str, last_keys: list[str], printed: list[str] | None
) -> None:
    """Spec: RUL-30."""
    [line] = expectation_lines(card_body(line_text))
    wire = json.loads(json.dumps(rulings.line_json(line)))
    assert list(wire)[-len(last_keys) :] == last_keys
    assert wire.get("attachments") == printed
