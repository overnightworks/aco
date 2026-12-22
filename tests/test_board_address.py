"""The board's address and the refusal of a text that would publish its token
(`docs/specs/serve.spec.md` ABRD-187, `docs/specs/output.spec.md` OUT-22)."""

import re

import pytest

from aco import board_address, protocol

_TOKEN = "t" * 43
REFUSAL = (
    "the text holds the local board's address with its access token; "
    "use the item's own GitHub link, and give the board link only in chat"
)


@pytest.mark.parametrize(
    ("selection", "expected"),
    [
        pytest.param(None, f"http://127.0.0.1:8765/#t={_TOKEN}", id="board"),
        pytest.param(
            board_address.CardLink("acme/widgets", 12, 3),
            f"http://127.0.0.1:8765/#t={_TOKEN}&c=acme/widgets/12/3",
            id="card",
        ),
        pytest.param(
            board_address.StepLink("acme/widgets", 12),
            f"http://127.0.0.1:8765/#t={_TOKEN}&s=acme/widgets/12",
            id="step",
        ),
    ],
)
def test_the_url_carries_the_token_and_the_selection_in_the_fragment(
    selection: board_address.CardLink | board_address.StepLink | None, expected: str
) -> None:
    """ABRD-187."""
    assert board_address.board_url(8765, _TOKEN, selection) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(f"http://127.0.0.1:8765/#t={_TOKEN}", id="board"),
        pytest.param(f"http://127.0.0.1:8765/#t={_TOKEN}&c=acme/widgets/12/3", id="card"),
        pytest.param(f"http://127.0.0.1:8765/#t={_TOKEN}&s=acme/widgets/12", id="step"),
        pytest.param(f"http://localhost:9000/#t={_TOKEN}", id="localhost"),
        pytest.param(f"http://127.0.0.1#t={_TOKEN}", id="no-port-no-slash"),
        pytest.param(f"Run `xdg-open 'http://127.0.0.1:8765/#t={_TOKEN}'` now.", id="in-prose"),
        pytest.param(f"http://127.0.0.1:8765/#t={'A-_9' * 16}", id="longer-token"),
    ],
)
def test_a_tokened_board_address_is_refused_without_repeating_it(text: str) -> None:
    """OUT-22."""
    with pytest.raises(protocol.ClaimError, match=f"^{re.escape(REFUSAL)}$"):
        board_address.refuse_tokened_address(text)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("http://127.0.0.1:8765/#t=<board token>", id="placeholder"),
        pytest.param("http://127.0.0.1:8765/", id="port-only"),
        pytest.param(f"http://127.0.0.1:8765/#t={'t' * 42}", id="short-token"),
        pytest.param(f"http://10.0.0.1:8765/#t={_TOKEN}", id="other-host"),
        pytest.param(f"https://example.test/#t={_TOKEN}", id="other-scheme-and-host"),
        pytest.param(f"the token {_TOKEN} alone", id="bare-token"),
    ],
)
def test_a_text_without_a_tokened_board_address_passes(text: str) -> None:
    """OUT-22."""
    assert not board_address.holds_tokened_address(text)
