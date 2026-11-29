"""`rollback` is judged like `problem` (BODY-95..BODY-97): the jargon rules of line 14 and
the 20-word limit, on an open or returned line and not on a ruled one."""

import tomllib

import pytest
from option_cards import (
    GOLDEN_CARD_HASH,
    RULED_KEYS,
    E,
    card,
    card_body,
    card_head,
    check_defects,
    malformed,
    recorded_keys,
)

from aco.expectation_grammar import card_hash

FIELD = f"{E}.rollback"
UNJUDGED = "zurück wie in #13"


def recorded_with_rollback(text: str, *, decided: str = "") -> str:
    head = card_head(("question = ", decided + "question = "))
    return card(head + recorded_keys(rollback=text))


@pytest.mark.usefixtures("clone")
class TestRollbackJudgedLikeProblem:
    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            pytest.param(" ".join(["Wort"] * 20), None, id="twenty-words"),
            pytest.param(
                " ".join(["Wort"] * 21), "must be at most 20 words", id="twenty-one-words"
            ),
            pytest.param(UNJUDGED, "must not contain an issue number", id="issue-number"),
            pytest.param("zurück nach /etc", "must not contain a path", id="path"),
        ],
    )
    def test_a_rollback_breaking_a_rule_is_refused_as_a_problem_is(
        self, capsys: pytest.CaptureFixture[str], text: str, reason: str | None
    ) -> None:
        """Spec: BODY-95, BODY-96, BODY-97 -- the sentence of the rule, under `rollback`."""
        expected = [] if reason is None else [malformed(FIELD, f"{FIELD} {reason}")]
        line = recorded_with_rollback(text)
        assert check_defects(capsys, card_body(line)) == (2 if expected else 0, expected)

    def test_a_ruled_line_keeps_its_rollback_unjudged(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: BODY-100 -- a ruled card keeps the words it was ruled with."""
        entry = tomllib.loads(recorded_with_rollback(UNJUDGED))["expectation"][0]
        decided = RULED_KEYS.replace(GOLDEN_CARD_HASH, card_hash(entry))
        line = recorded_with_rollback(UNJUDGED, decided=decided)
        assert check_defects(capsys, card_body(line)) == (0, [])
