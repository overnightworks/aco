"""`aco outcome ITEM kept --shown-line N` (`docs/specs/outcome.spec.md`, OUTCOME-16..OUTCOME-19)
through a real GitHub checkout, injecting only at the forge boundary. The state-ref twin is
`tests/board/test_aco_source_attempt_kept.py`."""

import json
from functools import partial

import pytest
from attempt_tables import (
    ENDING_FLAGS,
    TODAY,
    attempt_beside_lines,
    end_attempt,
    stored_attempt,
)
from cli_fixtures import freeze_cli_now, run_cli
from github_fixtures import serve_forge
from label_witness import LabelWitnessForge
from option_cards import ruled_card

from aco import forge, item_attempt

pytestmark = pytest.mark.integration


RUNNING_ATTEMPT = 'tried = "A top role."\nbefore = "none"\n'
BY_CHAT = ruled_card(('via = "board"', 'via = "chat"'))
SERVED_BODY = attempt_beside_lines(RUNNING_ATTEMPT, BY_CHAT, ruled_card())
LINE_ONE_REFUSAL = "attempt.shown.line 1 names no line of this item ruled on the board"
KEPT_NEEDS_A_LINE = "kept needs --shown-line N, the line of this item he ruled on the board"
SHOWN_BESIDE_ANOTHER = "--shown-line belongs only to the outcome kept"


def _serve(monkeypatch: pytest.MonkeyPatch, raw: str = SERVED_BODY) -> LabelWitnessForge:
    """A forge whose open issue 7 is `raw`, the clock frozen."""
    freeze_cli_now(monkeypatch)
    reference = forge.ItemReference(
        forge.ItemState.OPEN, "Karte", raw, False, author_is_member=True
    )
    return serve_forge(monkeypatch, LabelWitnessForge(issue_references={7: reference}))


_kept = partial(end_attempt, "7", outcome="kept")


@pytest.mark.usefixtures("github_world")
def test_a_kept_attempt_writes_the_shown_line_and_the_label_and_the_body_passes_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-18, OUTCOME-14"""
    client = _serve(monkeypatch)
    result = _kept(capsys, "--shown-line", "2")
    written = client.item_bodies[7]
    assert (result.status, result.stdout, result.stderr) == (
        0,
        f"ENDED #7 kept {TODAY}\n",
        "",
    )
    assert stored_attempt(written)["shown"] == {"line": 2}
    assert client.added_labels == [(7, item_attempt.ATTEMPT_LABEL)]
    assert run_cli(["check", "-"], capsys, stdin=written).status == 0


@pytest.mark.usefixtures("github_world")
def test_the_success_envelope_names_the_item_the_kept_outcome_and_the_day(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-12 -- `--json` prints reason `ended`, item, outcome and ended_on."""
    _serve(monkeypatch)
    result = _kept(capsys, "--shown-line", "2", "--json")
    assert (result.status, json.loads(result.stdout)) == (
        0,
        {"ok": True, "reason": "ended", "item": 7, "outcome": "kept", "ended_on": str(TODAY)},
    )


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("outcome", "flags", "message"),
    [
        pytest.param("kept", [], KEPT_NEEDS_A_LINE, id="kept-without-the-flag"),
        pytest.param(
            "dropped", ["--shown-line", "2"], SHOWN_BESIDE_ANOTHER, id="the-flag-beside-dropped"
        ),
        pytest.param(
            "replaced", ["--shown-line", "2"], SHOWN_BESIDE_ANOTHER, id="the-flag-beside-replaced"
        ),
    ],
)
def test_a_wrong_pairing_of_outcome_and_flag_refuses_before_the_item_is_read(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    outcome: str,
    flags: list[str],
    message: str,
) -> None:
    """Spec: OUTCOME-16, OUTCOME-17, OUTCOME-13"""
    client = _serve(monkeypatch)
    result = run_cli(["outcome", "7", outcome, *ENDING_FLAGS, *flags, "--json"], capsys)
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": "invalid_usage", "message": message}
    assert (client.issue_reference_lookups, client.body_writes) == ([], [])


@pytest.mark.usefixtures("github_world")
def test_a_line_not_ruled_on_the_board_refuses_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-19, BODY-174, OUTCOME-13"""
    client = _serve(monkeypatch)
    result = _kept(capsys, "--shown-line", "1", "--json")
    assert (result.status, result.stderr) == (2, f"ERROR: {LINE_ONE_REFUSAL}\n")
    assert json.loads(result.stdout) == {
        "ok": False,
        "reason": "invalid_usage",
        "message": LINE_ONE_REFUSAL,
    }
    assert (client.body_writes, client.added_labels) == ([], [])


@pytest.mark.usefixtures("github_world")
def test_a_shown_line_that_is_no_integer_is_refused_by_the_parser_before_the_item_is_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-17"""
    client = _serve(monkeypatch)
    result = _kept(capsys, "--shown-line", "two")
    assert result.status == 2
    assert (client.issue_reference_lookups, client.body_writes) == ([], [])
