"""`aco outcome ITEM kept --shown-line N` (`specs/outcome.spec.md`, OUTCOME-16..OUTCOME-19)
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
from option_cards import YES_NO_LINE, ruled_card

from aco import forge, item_attempt

RUNNING_ATTEMPT = 'tried = "A top role."\nbefore = "none"\n'
BY_CHAT = ruled_card(('via = "board"', 'via = "chat"'))
SERVED_BODY = attempt_beside_lines(RUNNING_ATTEMPT, BY_CHAT, ruled_card())
LINE_ONE_REFUSAL = "attempt.shown.line 1 names no line of this item ruled on the board"
KEPT_NEEDS_A_LINE = "kept needs --shown-line N, the line of this item he ruled on the board"
SHOWN_BESIDE_ANOTHER = "--shown-line belongs only to the outcome kept"


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze_cli_now(monkeypatch)


def _served(raw: str = SERVED_BODY) -> LabelWitnessForge:
    reference = forge.ItemReference(
        forge.ItemState.OPEN, "Karte", raw, False, author_is_member=True
    )
    return LabelWitnessForge(issue_references={7: reference})


_kept = partial(end_attempt, "7", outcome="kept")


@pytest.mark.usefixtures("github_world")
def test_a_kept_attempt_writes_the_shown_line_and_the_label_and_the_body_passes_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-18, OUTCOME-14"""
    client = serve_forge(monkeypatch, _served())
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
def test_a_kept_attempt_prints_the_number_and_the_outcome_as_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-18, OUTCOME-12"""
    serve_forge(monkeypatch, _served())
    result = _kept(capsys, "--shown-line", "2", "--json")
    assert (result.status, json.loads(result.stdout)) == (
        0,
        {
            "ok": True,
            "reason": "ended",
            "item": 7,
            "outcome": "kept",
            "ended_on": str(TODAY),
        },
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
    client = serve_forge(monkeypatch, _served())
    result = run_cli(["outcome", "7", outcome, *ENDING_FLAGS, *flags, "--json"], capsys)
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": "invalid_usage", "message": message}
    assert (client.issue_reference_lookups, client.body_writes) == ([], [])


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("raw", "line", "message"),
    [
        pytest.param(SERVED_BODY, "1", LINE_ONE_REFUSAL, id="a-line-ruled-by-chat"),
        pytest.param(
            SERVED_BODY,
            "3",
            "attempt.shown.line 3 names no line of this item ruled on the board",
            id="a-line-past-the-end",
        ),
        pytest.param(
            attempt_beside_lines(RUNNING_ATTEMPT, YES_NO_LINE),
            "1",
            LINE_ONE_REFUSAL,
            id="a-yes-no-line",
        ),
        pytest.param(
            SERVED_BODY,
            "0",
            "attempt.shown must be a table whose one key line is a positive integer",
            id="a-line-below-one",
        ),
    ],
)
def test_a_line_not_ruled_on_the_board_refuses_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw: str,
    line: str,
    message: str,
) -> None:
    """Spec: OUTCOME-19, BODY-173, BODY-174, BODY-175, BODY-176, OUTCOME-13"""
    client = serve_forge(monkeypatch, _served(raw))
    result = _kept(capsys, "--shown-line", line, "--json")
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": "invalid_usage", "message": message}
    assert (client.body_writes, client.added_labels) == ([], [])
