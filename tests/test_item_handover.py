"""The block's one typed `handover` (`docs/specs/body-block.spec.md`): reading, refusing,
writing."""

from datetime import date

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, complete_contract
from cli_fixtures import run_cli
from fixed_answers import FixedAnswer

from aco import body, item_handover, protocol

pytestmark = pytest.mark.imports_adapter


TAKEN_ON = date(2026, 11, 15)
RECORD = item_handover.ItemHandover("Ada", "Grace", "The operator restarted every head.", TAKEN_ON)
RECORD_LINE = (
    'handover = { from = "Ada", to = "Grace", '
    'reason = "The operator restarted every head.", on = 2026-11-15 }'
)


def test_a_block_reads_its_one_handover() -> None:
    located = body.locate_block(block_body(MINIMAL_BLOCK_TOML + RECORD_LINE + "\n"))

    assert item_handover.parse_handover(located.data) == RECORD


def test_a_block_without_a_handover_reads_none() -> None:
    located = body.locate_block(block_body(MINIMAL_BLOCK_TOML))

    assert item_handover.parse_handover(located.data) is None


def _handover_with(key: str, value: str) -> str:
    fields = {"from": '"Ada"', "to": '"Grace"', "reason": '"R"', key: value}
    return (
        "handover = { " + ", ".join(f"{k} = {v}" for k, v in fields.items()) + ", on = 2026-11-15 }"
    )


@pytest.mark.parametrize(
    ("handover_line", "printed"),
    [
        pytest.param(
            'handover = "Grace"',
            "body malformed: handover: handover must be a table",
            id="not-a-table",
        ),
        pytest.param(
            'handover = { to = "Grace", reason = "R", on = 2026-11-15 }',
            "body malformed: handover.from: handover.from must be a non-empty one-line string",
            id="missing-from",
        ),
        *(
            pytest.param(
                _handover_with(key, value),
                f"body malformed: handover.{key}: "
                f"handover.{key} must be a non-empty one-line string",
                id=f"{key}-{shape}",
            )
            for key in ("from", "to", "reason")
            for shape, value in (("blank", '" "'), ("not-a-string", "7"), ("multi-line", '"a\\nb"'))
        ),
        pytest.param(
            'handover = { from = "Ada", to = "Grace", reason = "R", on = "today" }',
            "body malformed: handover.on: handover.on must be a TOML local date",
            id="on-not-a-date",
        ),
        pytest.param(
            'handover = { from = "Ada", to = "Grace", reason = "R" }',
            "body malformed: handover.on: handover.on must be a TOML local date",
            id="on-missing",
        ),
        pytest.param(
            'handover = { from = "Ada", to = "Grace", reason = "R", on = 2026-11-15, by = 1 }',
            "body malformed: handover.by: unknown key handover.by",
            id="unknown-key",
        ),
    ],
)
@pytest.mark.usefixtures("clone")
def test_a_block_refuses_a_malformed_handover(
    capsys: pytest.CaptureFixture[str], handover_line: str, printed: str
) -> None:
    """Spec: BODY-114, BODY-115, BODY-116, BODY-117"""
    result = run_cli(
        ["check", "-"], capsys, stdin=block_body(MINIMAL_BLOCK_TOML + handover_line + "\n")
    )

    assert (result.status, result.stdout, result.stderr) == (2, "", printed + "\n")


def test_a_block_with_a_handover_renders_it_back_unchanged() -> None:
    text = block_body(MINIMAL_BLOCK_TOML + "\n" + RECORD_LINE)
    located = body.locate_block(text)

    assert body.replace_block(text, located, located.data) == text


def test_a_written_handover_is_a_valid_block() -> None:
    table = item_handover.handover_table(RECORD)

    written = complete_contract("Build it.", handover=table)

    assert body.parse_body(written).read_state is body.BodyReadState.VALID
    assert item_handover.parse_handover(body.locate_block(written).data) == RECORD


def _issue_label(number: int) -> str:
    return f"#{number}"


@pytest.mark.parametrize(
    ("identity", "label", "route"),
    [
        pytest.param(
            protocol.IssueIdentity(72),
            _issue_label,
            "aco handover 72 --from 'Claude af54' --reason <text>",
            id="a-github-item-claim-names-its-number",
        ),
        pytest.param(
            protocol.IssueIdentity(72),
            FixedAnswer("aco-abc123"),
            "aco handover aco-abc123 --from 'Claude af54' --reason <text>",
            id="a-state-ref-item-claim-names-its-id",
        ),
        pytest.param(
            protocol.LaneIdentity(),
            str,
            "aco handover --branch 'dependabot/deps' --from 'Claude af54' --reason <text>",
            id="a-lane-claim-names-its-branch",
        ),
    ],
)
def test_the_route_names_the_handover_command_of_an_item_claim(
    identity: protocol.ClaimIdentity, label: protocol.ItemLabel, route: str
) -> None:
    assert item_handover.handover_route(identity, "dependabot/deps", "Claude af54", label) == route
