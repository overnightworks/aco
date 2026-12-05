"""The block's one typed `caller` table (`docs/specs/body-block.spec.md`): which kinds the codec
reads and how each wrong or partial table is refused."""

import pytest
from block_tables import body_defects, written_by_hand
from board_fixtures import MINIMAL_BLOCK_TOML, block_body

from aco import body, item_caller

pytestmark = pytest.mark.imports_adapter


KIND_SENTENCE = "caller.kind must be operator, person, incident, ruling, or agent"


def _hand_written(table: dict[str, object]) -> str:
    return written_by_hand("caller", table)


@pytest.mark.parametrize("kind", item_caller.CallerKind)
def test_a_caller_table_with_each_kind_is_valid(kind: str) -> None:
    """Spec: BODY-165"""
    parsed = body.parse_body(_hand_written({"kind": kind}))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("raw_body", "expected"),
    [
        pytest.param(_hand_written({}), [("caller.kind", KIND_SENTENCE)], id="no-kind"),
        pytest.param(
            _hand_written({"kind": "boss"}), [("caller.kind", KIND_SENTENCE)], id="a-sixth-kind"
        ),
        pytest.param(
            _hand_written({"kind": "Operator"}),
            [("caller.kind", KIND_SENTENCE)],
            id="kind-in-capitals",
        ),
        pytest.param(
            _hand_written({"kind": 1}), [("caller.kind", KIND_SENTENCE)], id="kind-a-number"
        ),
        pytest.param(
            _hand_written({"kind": ["agent"]}),
            [("caller.kind", KIND_SENTENCE)],
            id="kind-an-array",
        ),
        pytest.param(
            _hand_written({"kind": "agent", "words": 1}),
            [("caller.words", "unknown key caller.words")],
            id="a-second-key",
        ),
        pytest.param(
            block_body(MINIMAL_BLOCK_TOML + 'caller = "operator"\n'),
            [("caller", "caller must be a table")],
            id="caller-no-table",
        ),
    ],
)
def test_a_wrong_caller_is_refused_by_its_key(
    raw_body: str, expected: list[tuple[str, str]]
) -> None:
    """Spec: BODY-166, BODY-167"""
    assert body_defects(raw_body) == expected


def test_the_defects_come_with_the_kind_first_then_the_unknown_keys_sorted() -> None:
    """Spec: BODY-166, BODY-167"""
    fields = [
        field for field, _ in body_defects(_hand_written({"zebra": 1, "kind": "x", "apple": 1}))
    ]

    assert fields == ["caller.kind", "caller.apple", "caller.zebra"]
