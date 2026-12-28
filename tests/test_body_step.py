"""The block's `step` table through the body codec (`docs/specs/body-block.spec.md`): a
defective one, or none beside an operator `wait`, makes the body malformed and a rewrite of
the block keeps a valid one key for key."""

from datetime import date

import pytest
from block_rewrites import data_after_codec_rewrite, data_after_item_edit_write
from board_fixtures import (
    MINIMAL_BLOCK_TOML,
    OPERATOR_WAIT,
    TRIGGER_WAIT,
    block_body,
    complete_contract,
    with_hand_written_step,
)
from cli_fixtures import run_cli
from github_fixtures import FakeForge, serve_forge
from option_cards import card, decide, ruled_card

from aco import body, forge

pytestmark = pytest.mark.imports_adapter


_PASTE_TABLE = {"purpose": "Why.", "paste": "cd repo\n./rotate && done", "expected": "See that."}


def _table(**changes: object) -> dict[str, object]:
    return {**_PASTE_TABLE, **changes}


def _hand_written(step: dict[str, object]) -> str:
    return with_hand_written_step(block_body(MINIMAL_BLOCK_TOML), step)


def _with_expectations() -> str:
    """A body whose block holds the step table ahead of one ruled and one open option line."""
    held = complete_contract("Next.", step=_PASTE_TABLE)
    located = body.locate_block(held)
    head = held[located.content_start : located.content_end].rstrip("\n")
    return block_body(head + "\n\n" + "\n".join((ruled_card(), card())))


def test_a_body_with_a_valid_step_table_is_valid() -> None:
    """Spec: BODY-126"""
    parsed = body.parse_body(complete_contract("Next.", step=_PASTE_TABLE))

    assert parsed.read_state is body.BodyReadState.VALID


def test_a_body_without_a_step_table_is_valid() -> None:
    """Spec: BODY-122"""
    parsed = body.parse_body(complete_contract("Next."))

    assert parsed.read_state is body.BodyReadState.VALID


@pytest.mark.parametrize(
    ("step", "fields"),
    [
        pytest.param(_table(purpose=" "), ["step.purpose"], id="blank-purpose"),
        pytest.param(_table(paste=" "), ["step.paste"], id="blank-paste"),
        pytest.param(
            {"purpose": "Why.", "expected": "See that."}, ["step.paste"], id="missing-paste"
        ),
        pytest.param(_table(actions="Do this."), ["step.actions"], id="paste-and-actions"),
        pytest.param(_table(answer="Say."), ["step.answer"], id="paste-and-answer"),
        pytest.param(_table(colour="red"), ["step.colour"], id="paste-and-unknown-key"),
        pytest.param(
            {"purpose": "Why.", "actions": "Do this.", "expected": "See that.", "answer": "Say."},
            ["step.paste", "step.actions", "step.answer"],
            id="actions-and-answer",
        ),
    ],
)
def test_a_body_with_a_defective_step_table_is_refused_naming_the_field(
    step: dict[str, object], fields: list[str]
) -> None:
    """Spec: BODY-124, BODY-127"""
    parsed = body.parse_body(_hand_written(step))

    assert parsed.read_state is body.BodyReadState.MALFORMED
    assert [defect.field for defect in parsed.contract.defects] == fields


@pytest.mark.parametrize("newline", [pytest.param("\n", id="lf"), pytest.param("\r\n", id="crlf")])
def test_rewriting_the_block_keeps_the_step_table_key_for_key(newline: str) -> None:
    """Spec: BODY-125, BODY-128"""
    held = complete_contract("Next.", step=_PASTE_TABLE).replace("\n", newline)

    assert data_after_codec_rewrite(held)["step"] == _PASTE_TABLE


def test_the_step_table_stands_ahead_of_every_expectation_after_a_rewrite() -> None:
    """Spec: BODY-125"""
    held = _with_expectations()
    located = body.locate_block(held)

    rewritten = body.replace_block(held, located, located.data)

    assert rewritten.index("[step]") < rewritten.index("[[expectation]]")


@pytest.mark.usefixtures("github_world")
def test_a_ruling_keeps_the_step_table_key_for_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-128"""
    reference = forge.ItemReference(forge.ItemState.OPEN, "Karte", _with_expectations())
    client = serve_forge(monkeypatch, FakeForge(issue_references={7: reference}))

    ruled = run_cli(["rule", "7", *decide("A", "chat", line=2)], capsys)

    assert ruled.status == 0, ruled.stderr
    assert body.locate_block(client.item_bodies[7]).data["step"] == _PASTE_TABLE


def test_an_item_edit_write_keeps_the_step_table_key_for_key() -> None:
    """Spec: BODY-128"""
    assert data_after_item_edit_write(_with_expectations())["step"] == _PASTE_TABLE


@pytest.mark.usefixtures("clone")
@pytest.mark.parametrize(
    ("step", "status", "stdout", "stderr"),
    [
        pytest.param(_PASTE_TABLE, 0, "body ok\n", "", id="multi-line-paste"),
        pytest.param(
            _table(actions="Open the link."),
            2,
            "",
            "body malformed: step.actions: unknown key step.actions\n",
            id="paste-and-actions",
        ),
    ],
)
def test_check_prints_the_verdict_on_a_step_table(
    capsys: pytest.CaptureFixture[str],
    step: dict[str, object],
    status: int,
    stdout: str,
    stderr: str,
) -> None:
    """Spec: BODY-126, BODY-127. Example: E-BODY-22."""
    result = run_cli(["check", "-"], capsys, stdin=_hand_written(step))

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)


@pytest.mark.usefixtures("clone")
@pytest.mark.parametrize(
    ("held", "status", "stdout", "stderr"),
    [
        pytest.param(
            complete_contract("Next.", wait=OPERATOR_WAIT),
            2,
            "",
            "body malformed: step: step is required when wait names operator\n",
            id="an-operator-wait-without-a-step-table",
        ),
        pytest.param(
            complete_contract("Next.", wait=OPERATOR_WAIT, step=_PASTE_TABLE),
            0,
            "body ok\n",
            "",
            id="an-operator-wait-with-its-step-table",
        ),
        pytest.param(
            complete_contract("Next.", wait=TRIGGER_WAIT, step=_PASTE_TABLE),
            0,
            "body ok\n",
            "",
            id="a-step-table-beside-a-trigger-wait",
        ),
        pytest.param(
            complete_contract(
                "Next.",
                wait={"until": date(2026, 12, 1), "since": date(2026, 11, 1)},
                step=_PASTE_TABLE,
            ),
            0,
            "body ok\n",
            "",
            id="a-step-table-beside-a-date-wait",
        ),
        pytest.param(
            complete_contract("Next.", step=_PASTE_TABLE),
            0,
            "body ok\n",
            "",
            id="a-step-table-beside-no-wait",
        ),
    ],
)
def test_check_asks_for_a_step_table_only_beside_an_operator_wait(
    capsys: pytest.CaptureFixture[str], held: str, status: int, stdout: str, stderr: str
) -> None:
    """Spec: BODY-182, BODY-183. Example: E-BODY-34."""
    result = run_cli(["check", "-"], capsys, stdin=held)

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)
