"""An option line names the files shown with its card (BODY-177..BODY-181): `attachments`
is a non-empty array of different content hashes, covered by the card hash in its order."""

import pytest
from board_fixtures import printed_defects
from option_cards import (
    ATTACHED_CARD_HASH,
    ATTACHMENT_DIGESTS,
    E,
    attached_card,
    attached_keys,
    card_body,
    malformed,
    recorded_keys,
    ruled_attached_card,
    shown_hash,
)

FIRST_DIGEST, SECOND_DIGEST = ATTACHMENT_DIGESTS
NOT_A_LIST = "must be a non-empty array of content hashes"
NOT_A_HASH = "entries must be sha256: followed by 64 lowercase hex digits"


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(attached_card(), id="open"),
        pytest.param(ruled_attached_card(), id="ruled"),
        pytest.param(
            attached_card(("question = ", "returned_on = 2026-10-28\nquestion = ")),
            id="returned",
        ),
        pytest.param(
            attached_card(keys=recorded_keys() + attached_keys(*ATTACHMENT_DIGESTS)),
            id="beside-a-recording",
        ),
    ],
)
def test_a_card_with_attachments_has_no_defect(line: str) -> None:
    """Spec: BODY-177."""
    assert printed_defects(card_body(line)) == []


@pytest.mark.parametrize(
    ("keys", "reason"),
    [
        pytest.param(f'attachments = "{FIRST_DIGEST}"\n', NOT_A_LIST, id="no-array"),
        pytest.param("attachments = []\n", NOT_A_LIST, id="empty-array"),
        pytest.param(attached_keys("sha256:abc"), NOT_A_HASH, id="a-bad-entry"),
        pytest.param(f'attachments = [["{FIRST_DIGEST}"]]\n', NOT_A_HASH, id="a-nested-array"),
        pytest.param(
            attached_keys(FIRST_DIGEST, SECOND_DIGEST, FIRST_DIGEST),
            "must not name a content hash twice",
            id="a-repeat",
        ),
    ],
)
def test_malformed_attachments_are_refused_with_their_one_cause(keys: str, reason: str) -> None:
    """Spec: BODY-178, BODY-179, BODY-180. Example: E-BODY-33."""
    assert printed_defects(card_body(attached_card(keys=keys))) == [
        malformed(f"{E}.attachments", f"{E}.attachments {reason}")
    ]


def test_a_ruled_card_whose_attachments_change_order_is_a_changed_ruling() -> None:
    """Spec: BODY-181, BODY-87 -- another order is another hash."""
    line = ruled_attached_card(keys=attached_keys(SECOND_DIGEST, FIRST_DIGEST))
    assert printed_defects(card_body(line)) == [
        malformed(
            f"{E}.card_hash", f"{E} was edited after its ruling; a changed ruling is a new line"
        )
    ]


def test_the_hash_of_an_attached_card_is_the_one_derived_outside_aco() -> None:
    """Spec: BODY-89, BODY-181."""
    assert shown_hash(card_body(attached_card()), 1) == ATTACHED_CARD_HASH
