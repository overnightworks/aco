"""Spec: BODY-32 -- a `ruled_on` that is not a TOML local date is refused
with the sentence the spec prints."""

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, printed_defects


@pytest.mark.parametrize(
    "block_tail, printed",
    [
        pytest.param(
            '[[expectation]]\ntext = "T"\nruling = "yes"\nruled_on = "2026-10-01"\n',
            "body malformed: expectation[0].ruled_on: "
            "expectation[0].ruled_on must be a TOML local date",
            id="BODY-32",
        ),
    ],
)
def test_a_string_ruled_on_is_refused_as_not_a_local_date(block_tail: str, printed: str) -> None:
    """Spec: BODY-32"""
    raw = block_body(MINIMAL_BLOCK_TOML + block_tail)
    assert printed_defects(raw) == [printed]
