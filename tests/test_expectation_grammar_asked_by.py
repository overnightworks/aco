"""The role that asked an option line (BODY-141..BODY-143, RUL-28): an optional opaque
one-line state key beside `asked_on`, on an open, returned or ruled line, outside the card
hash, read by `rulings`, and kept when `rule` rewrites the body."""

import tomllib

import pytest
from cli_fixtures import run_cli
from option_cards import (
    GOLDEN_CARD_HASH,
    RETURNED_NOTE,
    RETURNED_ON,
    E,
    card,
    card_body,
    check_defects,
    decide,
    item_body,
    malformed,
    returned_card,
    ruled_card,
    rulings_line_json,
    serve_item,
)

from aco.expectation_grammar import card_hash

ASKED_ON = "asked_on = 2026-08-20\n"
NOT_A_ROLE = [malformed(f"{E}.asked_by", f"{E}.asked_by must be a non-empty one-line string")]


def with_role(line: str, value: str = '"chief"') -> str:
    assert ASKED_ON in line
    return line.replace(ASKED_ON, f"{ASKED_ON}asked_by = {value}\n", 1)


ROLE_LINES = {
    "open": with_role(card()),
    "returned": with_role(returned_card(RETURNED_ON + RETURNED_NOTE)),
    "ruled": with_role(ruled_card()),
}


@pytest.mark.usefixtures("github_clone")
@pytest.mark.parametrize(
    ("line", "verdict"),
    [
        *(pytest.param(line, (0, []), id=form) for form, line in ROLE_LINES.items()),
        pytest.param(with_role(ruled_card(), '"Chef de Projet"'), (0, []), id="ruled-with-spaces"),
        pytest.param(with_role(card(), '""'), (2, NOT_A_ROLE), id="empty"),
        pytest.param(with_role(card(), '"  "'), (2, NOT_A_ROLE), id="blank"),
        pytest.param(with_role(card(), "3"), (2, NOT_A_ROLE), id="integer"),
        pytest.param(with_role(card(), '"first\\nsecond"'), (2, NOT_A_ROLE), id="two-lines"),
        pytest.param(with_role(card(), '"tab\\tseparated"'), (2, NOT_A_ROLE), id="tab"),
    ],
)
def test_check_accepts_a_one_line_role_and_refuses_any_other_value(
    capsys: pytest.CaptureFixture[str], line: str, verdict: tuple[int, list[str]]
) -> None:
    """Spec: BODY-141, BODY-142 -- a ruled line keeps it, where BODY-87 never fires on it."""
    assert check_defects(capsys, card_body(line)) == verdict


@pytest.mark.parametrize("line", ROLE_LINES.values(), ids=ROLE_LINES.keys())
def test_a_line_carrying_the_role_keeps_the_golden_card_hash(line: str) -> None:
    """Spec: BODY-141"""
    entry = tomllib.loads(line)["expectation"][0]

    assert card_hash(entry) == GOLDEN_CARD_HASH


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("line", "role", "after_day"),
    [
        pytest.param(with_role(card()), "chief", "asked_by", id="stored"),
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
    client = serve_item(monkeypatch, item_body(with_role(card())))

    ruled = run_cli(["rule", "7", *decide("A", "chat")], capsys)

    assert ruled.status == 0, ruled.stderr
    assert 'asked_by = "chief"' in client.item_bodies[7]
