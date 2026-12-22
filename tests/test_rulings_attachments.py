"""`attachments` in the rows `aco rulings --json` prints (RUL-30): present only on a line
that stores it, right before `options`."""

import pytest
from option_card_world import rulings_line_json
from option_cards import (
    ATTACHMENT_DIGESTS,
    attached_card,
    attached_keys,
    card,
    recorded_keys,
)

pytestmark = pytest.mark.imports_adapter


@pytest.mark.usefixtures("github_world")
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
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    line_text: str,
    last_keys: list[str],
    printed: list[str] | None,
) -> None:
    """Spec: RUL-30."""
    line = rulings_line_json(monkeypatch, capsys, line_text)
    assert list(line)[-len(last_keys) :] == last_keys
    assert line.get("attachments") == printed
