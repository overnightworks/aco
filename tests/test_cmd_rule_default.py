"""`aco rule --via default` through the real CLI: it keeps the recommended
option only while that option can be taken back and the line is not a money,
access, data-risk or recording decision (RULE-45, RULE-46)."""

import pytest
from cli_fixtures import run_cli
from option_card_world import assert_refusal_writes_nothing, serve_item
from option_cards import (
    card,
    card_head,
    card_option_a,
    card_option_b,
    decide,
    item_body,
    recorded_card,
    shown_hash,
)

pytestmark = pytest.mark.integration


@pytest.mark.usefixtures("github_world")
class TestRuleDefaultStandsInOnlyForAReversibleChoice:
    @pytest.mark.parametrize(
        ("card_text", "reason"),
        [
            pytest.param(
                card(
                    None, card_option_a(('undo = "reversible"', 'undo = "final"')), card_option_b()
                ),
                "its recommended option A is final",
                id="final",
            ),
            pytest.param(recorded_card(), "it presents a recording", id="recording"),
            *(
                pytest.param(
                    card(card_head(('decision_kind = "product"', f'decision_kind = "{kind}"'))),
                    f"its decision kind is {kind}",
                    id=kind,
                )
                for kind in ("money", "access", "data_risk")
            ),
        ],
    )
    def test_a_default_ruling_refuses_and_writes_nothing(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        card_text: str,
        reason: str,
    ) -> None:
        """Spec: RULE-45, RULE-46 -- one sentence naming the line and the reason."""
        client = serve_item(monkeypatch, item_body(card_text))
        message = f"line 2 cannot be ruled --via default: {reason}; the operator rules it"
        assert_refusal_writes_nothing(
            client,
            capsys,
            decide("A", "default", shown_hash(item_body(card_text), 2)),
            message,
            "invalid_usage",
        )

    @pytest.mark.parametrize(
        ("card_text", "via"),
        [
            pytest.param(card(), "default", id="without-recording-default"),
            pytest.param(recorded_card(), "chat", id="with-recording-chat"),
        ],
    )
    def test_only_a_default_ruling_of_a_recorded_card_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        card_text: str,
        via: str,
    ) -> None:
        """Spec: RULE-46 -- the operator's own ways rule a recorded card; a card without
        a recording keeps its default ruling."""
        client = serve_item(monkeypatch, item_body(card_text))
        arguments = decide("A", via, shown_hash(item_body(card_text), 2))
        result = run_cli(["rule", "7", *arguments], capsys)
        assert (result.status, result.stdout, len(client.body_writes)) == (
            0,
            "RULED #7 line 2 A; 0 line(s) still open\n",
            1,
        )
