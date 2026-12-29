"""The role that asked an option line (BODY-141..BODY-143, RUL-28): an optional opaque
one-line state key beside `asked_on`, on an open, returned or ruled line, outside the card
hash, read by `rulings`, and kept when `rule` rewrites the body."""

import pytest
from cli_fixtures import run_cli
from option_card_world import check_defects, rulings_line_json, serve_item
from option_cards import (
    RETURNED_NOTE,
    RETURNED_ON,
    E,
    card,
    card_body,
    card_head,
    decide,
    item_body,
    malformed,
    returned_card,
    ruled_card,
    with_role,
)

pytestmark = pytest.mark.imports_adapter


ROLE_RULE = "must be one unpadded non-empty line of at most 512 characters"
NOT_A_ROLE = [malformed(f"{E}.asked_by", f"{E}.asked_by {ROLE_RULE}")]


ROLE_LINES = {
    "open": card(card_head(with_role())),
    "returned": returned_card(RETURNED_ON + RETURNED_NOTE, with_role()),
    "ruled": ruled_card(with_role()),
}
ACCEPTED: tuple[int, list[str]] = (0, [])


@pytest.mark.usefixtures("github_clone")
@pytest.mark.parametrize(
    ("line", "verdict"),
    [
        *(pytest.param(line, ACCEPTED, id=form) for form, line in ROLE_LINES.items()),
        pytest.param(ruled_card(with_role('"Chef de Projet"')), ACCEPTED, id="ruled-with-spaces"),
        pytest.param(card(card_head(with_role('""'))), (2, NOT_A_ROLE), id="empty"),
        pytest.param(card(card_head(with_role('"  "'))), (2, NOT_A_ROLE), id="blank"),
        pytest.param(card(card_head(with_role("3"))), (2, NOT_A_ROLE), id="integer"),
        pytest.param(
            card(card_head(with_role('"first\\nsecond"'))), (2, NOT_A_ROLE), id="two-lines"
        ),
        pytest.param(card(card_head(with_role('"tab\\tseparated"'))), (2, NOT_A_ROLE), id="tab"),
        pytest.param(card(card_head(with_role('" chief"'))), (2, NOT_A_ROLE), id="leading-space"),
        pytest.param(card(card_head(with_role('"chief "'))), (2, NOT_A_ROLE), id="trailing-space"),
        pytest.param(
            card(card_head(with_role(f'"{"x" * 512}"'))), ACCEPTED, id="longest-allowed-role"
        ),
        pytest.param(
            card(card_head(with_role(f'"{"x" * 513}"'))), (2, NOT_A_ROLE), id="over-512-characters"
        ),
    ],
)
def test_check_accepts_a_one_line_role_and_refuses_any_other_value(
    capsys: pytest.CaptureFixture[str], line: str, verdict: tuple[int, list[str]]
) -> None:
    """Spec: BODY-141, BODY-142 -- a ruled line keeps it, where BODY-87 never fires on it."""
    assert check_defects(capsys, card_body(line)) == verdict


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("line", "role", "after_day"),
    [
        pytest.param(card(card_head(with_role())), "chief", "asked_by", id="stored"),
        pytest.param(card(), None, "ruling", id="not-stored"),
    ],
)
def test_rulings_json_carries_the_stored_role_right_after_the_day(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    line: str,
    role: str | None,
    after_day: str,
) -> None:
    """Spec: RUL-28"""
    listed = rulings_line_json(monkeypatch, capsys, line)
    keys = list(listed)

    assert (listed.get("asked_by"), keys[keys.index("asked_on") + 1]) == (role, after_day)


@pytest.mark.usefixtures("github_world")
def test_a_line_ruled_by_rule_keeps_the_role(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-143 -- the rewrite of `rule` drops no key."""
    client = serve_item(monkeypatch, item_body(card(card_head(with_role()))))

    ruled = run_cli(["rule", "7", *decide("A", "chat")], capsys)

    assert ruled.status == 0, ruled.stderr
    assert 'asked_by = "chief"' in client.item_bodies[7]
