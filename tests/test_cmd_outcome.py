"""`aco outcome ITEM OUTCOME` (`specs/outcome.spec.md`) through a real GitHub checkout,
injecting only at the forge boundary. The state-ref twins live in
`test_cmd_outcome_state_ref.py`."""

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, hand_written, stored_attempt
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import FROZEN_CLI_NOW, CliRun, freeze_cli_now, run_cli
from github_fixtures import FakeForge, serve_forge

from aco import forge, item_attempt, protocol

TODAY = FROZEN_CLI_NOW.date()
LABEL = item_attempt.ATTEMPT_LABEL
ENDING_FLAGS = [
    "--why",
    "It drifted.",
    "--evidence",
    "commit 89c3f5041",
    "--reopens-when",
    "Never.",
]
ENDED_AT_TODAY = {
    "outcome": "dropped",
    "ended_on": TODAY,
    "why": "It drifted.",
    "evidence": ["commit 89c3f5041"],
    "reopens_when": "Never.",
}


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze_cli_now(monkeypatch)


@dataclass
class _EventsForge(FakeForge):
    """A forge that records, in one list, the order of its body writes and label calls."""

    events: list[str] = field(default_factory=list)

    def update_item_body(self, number: int, body: str, *, replacing: str) -> None:
        super().update_item_body(number, body, replacing=replacing)
        self.events.append("body")

    def add_label(self, number: int, label: str) -> None:
        self.events.append(f"label {label}")
        super().add_label(number, label)


def _served(
    raw: str, *, state: forge.ItemState = forge.ItemState.OPEN, is_landing: bool = False
) -> _EventsForge:
    """A forge whose issue 7 is `raw`."""
    reference = forge.ItemReference(state, "Karte", raw, is_landing, author_is_member=True)
    return _EventsForge(issue_references={7: reference})


def _end(capsys: pytest.CaptureFixture[str], *flags: str, outcome: str = "dropped") -> CliRun:
    return run_cli(["outcome", "7", outcome, *ENDING_FLAGS, *flags], capsys)


@pytest.mark.usefixtures("github_world")
class TestEnded:
    @pytest.mark.parametrize("outcome", item_attempt.OUTCOMES)
    def test_an_open_attempt_takes_each_outcome_and_the_label_follows_the_write(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        outcome: str,
    ) -> None:
        """Spec: OUTCOME-01, OUTCOME-08, OUTCOME-14 -- the ended table is written in one body
        write, then the attempt label is set, and the written body passes `check -`."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        result = _end(capsys, outcome=outcome)
        written = client.item_bodies[7]
        assert (result.status, result.stdout, result.stderr) == (
            0,
            f"ENDED #7 {outcome} {TODAY}\n",
            "",
        )
        assert stored_attempt(client.item_bodies[7]) == {
            **OPEN_TABLE,
            **ENDED_AT_TODAY,
            "outcome": outcome,
        }
        assert (client.events, client.added_labels) == (["body", f"label {LABEL}"], [(7, LABEL)])
        assert run_cli(["check", "-"], capsys, stdin=written).status == 0

    @pytest.mark.parametrize(
        ("flags", "expected"),
        [
            pytest.param([], TODAY, id="omitted-is-today"),
            pytest.param(["--ended-on", str(TODAY)], TODAY, id="today"),
            pytest.param(["--ended-on", "2026-08-01"], date(2026, 8, 1), id="earlier"),
        ],
    )
    def test_the_end_defaults_to_today_and_may_be_earlier(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        flags: list[str],
        expected: date,
    ) -> None:
        """Spec: OUTCOME-03 -- `--ended-on` is today's UTC date when omitted, and no later."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        result = _end(capsys, *flags)
        assert (result.status, result.stdout) == (0, f"ENDED #7 dropped {expected}\n")
        assert stored_attempt(client.item_bodies[7])["ended_on"] == expected

    def test_a_closed_item_still_takes_its_outcome(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: OUTCOME-07 -- a close by hand is repaired by the outcome written after it."""
        client = serve_forge(
            monkeypatch, _served(hand_written(OPEN_TABLE), state=forge.ItemState.CLOSED)
        )
        result = _end(capsys)
        assert (result.status, result.stdout) == (0, f"ENDED #7 dropped {TODAY}\n")
        assert (stored_attempt(client.item_bodies[7])["outcome"], client.added_labels) == (
            "dropped",
            [(7, LABEL)],
        )

    def test_the_success_envelope_names_the_item_the_outcome_and_the_day(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: OUTCOME-12 -- `--json` prints reason `ended`, item, outcome and ended_on."""
        serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        result = run_cli(["outcome", "7", "replaced", *ENDING_FLAGS, "--json"], capsys)
        assert (result.status, json.loads(result.stdout)) == (
            0,
            {
                "ok": True,
                "reason": "ended",
                "item": 7,
                "outcome": "replaced",
                "ended_on": str(TODAY),
            },
        )


def _refusal(reason: str, message: str) -> dict[str, object]:
    return {"ok": False, "reason": reason, "message": message}


TOMORROW = date(2026, 8, 22)
NO_ATTEMPT = block_body(MINIMAL_BLOCK_TOML)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("served", "flags", "reason", "message"),
    [
        pytest.param(
            _served(hand_written(OPEN_TABLE)),
            ["--ended-on", str(TOMORROW)],
            "invalid_usage",
            f"--ended-on {TOMORROW} is after today's UTC date {TODAY}; "
            "an attempt cannot end later than today",
            id="a-later-day",
        ),
        pytest.param(
            _served(NO_ATTEMPT),
            [],
            "not_an_attempt",
            "#7 is no attempt: its block holds no attempt table",
            id="no-attempt-table",
        ),
        pytest.param(
            _served(hand_written(ENDED_TABLE)),
            [],
            "already_ended",
            "#7 already ended as dropped on 2026-11-01",
            id="already-ended",
        ),
        pytest.param(
            _served(hand_written(OPEN_TABLE)),
            ["--reopens-when", "one\ntwo"],
            "invalid_usage",
            "attempt.reopens_when must be a non-empty one-line string",
            id="a-reopening-over-two-lines",
        ),
        pytest.param(
            _served("", state=forge.ItemState.MISSING),
            [],
            "invalid_item",
            "#7 does not exist",
            id="missing-item",
        ),
        pytest.param(
            _served(hand_written(OPEN_TABLE), is_landing=True),
            [],
            "invalid_item",
            "#7 is a pull request, not an issue; outcome needs an issue",
            id="pull-request",
        ),
    ],
)
def test_a_refused_outcome_names_its_reason_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    served: _EventsForge,
    flags: list[str],
    reason: str,
    message: str,
) -> None:
    """Spec: OUTCOME-03, OUTCOME-04, OUTCOME-05, OUTCOME-06, OUTCOME-11, OUTCOME-13 -- the
    refusal's sentence on stderr, its `--json` envelope, exit 2, no body write, no label."""
    client = serve_forge(monkeypatch, served)
    result = run_cli(["outcome", "7", "dropped", *ENDING_FLAGS, *flags, "--json"], capsys)
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == _refusal(reason, message)
    assert (client.body_writes, client.added_labels) == ([], [])


@pytest.mark.usefixtures("github_world")
class TestUsage:
    @pytest.mark.parametrize("outcome", ["kept", "taken-back", ""])
    def test_a_word_outside_the_three_is_refused_naming_them_before_any_read(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        outcome: str,
    ) -> None:
        """Spec: OUTCOME-02 -- `kept` and a misspelling refuse as the parser does."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        result = _end(capsys, outcome=outcome)
        assert result.status == 2
        assert all(name in result.stderr for name in item_attempt.OUTCOMES)
        assert (client.issue_reference_lookups, client.body_writes) == ([], [])

    @pytest.mark.parametrize("missing", ["--why", "--evidence", "--reopens-when"])
    def test_an_ending_missing_a_flag_is_refused_as_usage(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        missing: str,
    ) -> None:
        """Spec: OUTCOME-04 -- each of the three flags is required."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        flags = list(ENDING_FLAGS)
        position = flags.index(missing)
        del flags[position : position + 2]
        result = run_cli(["outcome", "7", "dropped", *flags], capsys)
        assert (result.status, f"{missing}" in result.stderr) == (2, True)
        assert client.body_writes == []

    def test_a_day_that_is_no_date_is_refused_as_usage(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: OUTCOME-03 -- `--ended-on` takes `YYYY-MM-DD` only, the parser's own refusal."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        message = "argument --ended-on: 'soon' is not a date as YYYY-MM-DD"
        result = _end(capsys, "--ended-on", "soon", "--json")
        assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
        assert json.loads(result.stdout) == _refusal("invalid_usage", message)
        assert client.body_writes == []

    def test_an_evidence_flag_repeats_into_one_array(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: OUTCOME-04 -- every `--evidence` is one entry of the written array, in order."""
        client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
        result = _end(capsys, "--evidence", "overnightworks/aco#1080")
        assert result.status == 0
        assert stored_attempt(client.item_bodies[7])["evidence"] == [
            "commit 89c3f5041",
            "overnightworks/aco#1080",
        ]

    def test_help_lists_the_command_and_each_flag_with_a_help_line(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: OUTCOME-15 -- `aco --help` names the command, `aco outcome --help` its flags."""
        top = run_cli(["--help"], capsys)
        own = run_cli(["outcome", "--help"], capsys)
        flags = ("--why", "--evidence", "--reopens-when", "--ended-on", "--json")
        assert ("outcome" in top.stdout, [flag in own.stdout for flag in flags]) == (
            True,
            [True] * len(flags),
        )


@pytest.mark.usefixtures("github_world")
def test_a_label_the_forge_refuses_leaves_the_written_body_and_names_the_repair(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-09 -- the ending stands, exit 2, `partial_write` with `written` and
    `failed`, and the sentence names the command that sets the label by hand."""
    served = _served(hand_written(OPEN_TABLE))
    served.add_label_error = protocol.ClaimError("label refused (simulated)")
    client = serve_forge(monkeypatch, served)
    result = run_cli(["outcome", "7", "dropped", *ENDING_FLAGS, "--json"], capsys)
    sentence = (
        f"#7 is written, but the label {LABEL} was not set: label refused (simulated); "
        f"set it with gh issue edit 7 --add-label {LABEL}"
    )
    assert (result.status, result.stderr) == (2, f"ERROR: {sentence}\n")
    assert json.loads(result.stdout) == {
        "ok": False,
        "reason": "partial_write",
        "written": 7,
        "failed": f"set the label {LABEL} on #7",
        "message": sentence,
    }
    assert stored_attempt(client.item_bodies[7])["outcome"] == "dropped"


@pytest.mark.usefixtures("github_world")
def test_a_write_the_check_answers_refuses_with_its_sentence_and_sets_no_label(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-11 -- the body check's answer is OUT-10's refusal and the label waits."""
    served = _served(hand_written(OPEN_TABLE))
    served.update_item_body_error = forge.ForgeBodyNotVerifiedError(7, "timeout")
    served.update_item_body_lands_before_error = True
    client = serve_forge(monkeypatch, served)
    result = run_cli(["outcome", "7", "dropped", *ENDING_FLAGS, "--json"], capsys)
    sentence = "#7 body written, not verified (timeout)"
    assert (result.status, result.stderr) == (2, f"ERROR: {sentence}\n")
    assert (json.loads(result.stdout)["reason"], client.added_labels) == ("not_verified", [])


@pytest.mark.usefixtures("github_world")
def test_an_unwritable_lock_directory_refuses_unavailable_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Spec: OUTCOME-10, OUTCOME-11 -- the ending is written in the item's turn: a lock that
    cannot be taken refuses `unavailable` with nothing read or written."""
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    client = serve_forge(monkeypatch, _served(hand_written(OPEN_TABLE)))
    result = run_cli(["outcome", "7", "dropped", *ENDING_FLAGS, "--json"], capsys)
    prefix = f"ERROR: cannot lock the item at {blocker / 'aco' / 'item-locks'}"
    assert (result.status, result.stderr.startswith(prefix)) == (2, True)
    assert json.loads(result.stdout)["reason"] == "unavailable"
    assert (client.body_writes, client.issue_reference_lookups, client.added_labels) == (
        [],
        [],
        [],
    )
