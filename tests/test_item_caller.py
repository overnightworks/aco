"""The block's one typed `caller` table (`specs/body-block.spec.md`): which kinds the codec
reads and how each wrong or partial table is refused."""

import tomllib

import pytest
from attempt_tables import written_by_hand
from board_fixtures import MINIMAL_BLOCK_TOML, block_body

from aco import body, item_caller

KIND_SENTENCE = "caller.kind must be operator, person, incident, ruling, or agent"


def _defects(raw_body: str) -> list[tuple[str, str]]:
    parsed = body.parse_body(raw_body)
    assert parsed.read_state is not body.BodyReadState.VALID
    return [(defect.field, defect.message) for defect in parsed.contract.defects]


def _hand_written(table: dict[str, object]) -> str:
    return written_by_hand("caller", table)


@pytest.mark.parametrize("kind", item_caller.CALLER_KINDS)
def test_a_caller_table_with_each_kind_is_valid(kind: str) -> None:
    """Spec: BODY-159"""
    parsed = body.parse_body(_hand_written({"kind": kind}))

    assert parsed.read_state is body.BodyReadState.VALID


def test_a_block_without_a_caller_table_is_valid() -> None:
    """Spec: BODY-158"""
    parsed = body.parse_body(block_body(MINIMAL_BLOCK_TOML))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        pytest.param({}, [("caller.kind", KIND_SENTENCE)], id="no-kind"),
        pytest.param({"kind": "boss"}, [("caller.kind", KIND_SENTENCE)], id="a-sixth-kind"),
        pytest.param({"kind": "Operator"}, [("caller.kind", KIND_SENTENCE)], id="kind-in-capitals"),
        pytest.param({"kind": 1}, [("caller.kind", KIND_SENTENCE)], id="kind-a-number"),
        pytest.param({"kind": ["agent"]}, [("caller.kind", KIND_SENTENCE)], id="kind-an-array"),
        pytest.param(
            {"kind": "agent", "words": 1},
            [("caller.words", "unknown key caller.words")],
            id="a-second-key",
        ),
    ],
)
def test_a_wrong_caller_table_is_refused_by_its_key(
    table: dict[str, object], expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-160, BODY-161"""
    assert _defects(_hand_written(table)) == expected


def test_a_caller_that_is_no_table_is_refused() -> None:
    """Spec: BODY-160"""
    raw_body = block_body(MINIMAL_BLOCK_TOML + 'caller = "operator"\n')

    assert _defects(raw_body) == [("caller", "caller must be a table")]


def test_the_defects_come_with_the_kind_first_then_the_unknown_keys_sorted() -> None:
    """Spec: BODY-160, BODY-161"""
    fields = [field for field, _ in _defects(_hand_written({"zebra": 1, "kind": "x", "apple": 1}))]

    assert fields == ["caller.kind", "caller.apple", "caller.zebra"]


def test_the_render_writes_the_table_and_reads_back_value_for_value() -> None:
    """Spec: BODY-162"""
    table = {"kind": "ruling"}
    lines = item_caller.render_caller({"caller": table})

    assert (lines[:2], tomllib.loads("\n".join(lines))["caller"]) == (["", "[caller]"], table)


def test_a_block_without_the_table_renders_no_line() -> None:
    """Spec: BODY-158"""
    assert item_caller.render_caller({}) == []
