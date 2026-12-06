"""`presence.present`: narrows a value a library types as optional."""

import pytest

from aco import presence


def test_a_present_value_is_returned_unchanged() -> None:
    assert presence.present("tip") == "tip"


def test_a_missing_value_fails_loud() -> None:
    with pytest.raises(ValueError, match="missing"):
        presence.present(None)
