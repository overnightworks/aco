"""`aco quote ITEM --text TEXT --source SOURCE` (`specs/quote.spec.md`) through a real GitHub
checkout, injecting only at the forge boundary. The state-ref twins live in
`test_cmd_quote_state_ref.py`."""

import json
import re
from pathlib import Path
from typing import cast

import pytest
from attempt_tables import (
    ENDED_TABLE,
    OPEN_TABLE,
    hand_written,
    served_issue,
    stored_attempt,
)
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli
from github_fixtures import serve_forge
from label_witness import LabelWitnessForge
from said_twice_tables import FENCE_TEXT, words_of

from aco import forge, item_attempt, protocol

LABEL = item_attempt.ATTEMPT_LABEL
SOURCE = "chat of today"
TWO_LINES = "two\nlines "
TWO_LINES_HASH = "sha256:009abd4d4e8c80a169526af8c6bdac63a4c05c9a89059e2f45a7fb725cfd70cb"
WEEKLY = "Keep it, and say so weekly."
WEEKLY_HASH = "sha256:178197b980ad15e117763050e78a42cbb0a06278018ed067437a1423cce1adf7"
EXISTING = words_of(FENCE_TEXT)
NO_ATTEMPT = block_body(MINIMAL_BLOCK_TOML)


def _words(table: dict[str, object]) -> list[object]:
    return cast("list[object]", table.get("words", []))


def _refusal(reason: str, message: str) -> dict[str, object]:
    return {"ok": False, "reason": reason, "message": message}


@pytest.mark.usefixtures("github_world")
class TestQuoted:
    @pytest.mark.parametrize(
        "table",
        [
            pytest.param(OPEN_TABLE, id="running-without-words"),
            pytest.param(ENDED_TABLE, id="ended-without-words"),
            pytest.param({**OPEN_TABLE, "words": [EXISTING]}, id="running-after-one-entry"),
            pytest.param({**ENDED_TABLE, "words": [EXISTING]}, id="ended-after-one-entry"),
        ],
    )
    def test_the_quote_is_appended_after_the_entries_and_the_label_follows_the_write(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        table: dict[str, object],
    ) -> None:
        """Spec: QUOTE-01, QUOTE-05, QUOTE-08 -- one body write keeps every key and entry,
        the attempt label is set after it, and the written body passes `check -`."""
        client = serve_forge(monkeypatch, served_issue(hand_written(table)))

        result = run_cli(["quote", "7", "--text", WEEKLY, "--source", SOURCE], capsys)

        written = client.item_bodies[7]
        assert (result.status, result.stdout, result.stderr) == (
            0,
            f"QUOTED #7 {WEEKLY_HASH}\n",
            "",
        )
        assert stored_attempt(written) == {
            **table,
            "words": [
                *_words(table),
                {"text": WEEKLY, "source": SOURCE, "hash": WEEKLY_HASH},
            ],
        }
        assert (client.bodies_at_label, client.added_labels) == ([written], [(7, LABEL)])
        assert run_cli(["check", "-"], capsys, stdin=written).status == 0

    def test_the_text_is_stored_as_given_without_stripping(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: QUOTE-01, BODY-180 -- a trailing space and a line break stay."""
        client = serve_forge(monkeypatch, served_issue(hand_written(ENDED_TABLE)))

        result = run_cli(["quote", "7", "--text", TWO_LINES, "--source", SOURCE], capsys)

        assert (result.status, result.stdout) == (0, f"QUOTED #7 {TWO_LINES_HASH}\n")
        assert stored_attempt(client.item_bodies[7])["words"] == [
            {"text": TWO_LINES, "source": SOURCE, "hash": TWO_LINES_HASH}
        ]

    def test_a_closed_item_takes_a_quote_and_stays_closed(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: QUOTE-04 -- the entry is written, open or closed."""
        client = serve_forge(
            monkeypatch, served_issue(hand_written(ENDED_TABLE), state=forge.ItemState.CLOSED)
        )

        result = run_cli(["quote", "7", "--text", WEEKLY, "--source", SOURCE], capsys)

        assert (result.status, len(_words(stored_attempt(client.item_bodies[7])))) == (0, 1)

    def test_the_success_envelope_names_the_item_and_the_hash(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: QUOTE-07 -- `--json` prints reason `quoted`, item and hash."""
        serve_forge(monkeypatch, served_issue(hand_written(OPEN_TABLE)))

        result = run_cli(["quote", "7", "--text", WEEKLY, "--source", SOURCE, "--json"], capsys)

        assert (result.status, json.loads(result.stdout)) == (
            0,
            {"ok": True, "reason": "quoted", "item": 7, "hash": WEEKLY_HASH},
        )


EDITED_STORED = hand_written({**OPEN_TABLE, "words": [{**words_of("One."), "text": "Another."}]})


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("served", "flags", "reason", "message"),
    [
        pytest.param(
            served_issue(NO_ATTEMPT),
            ["--text", "words"],
            "not_an_attempt",
            "#7 is no attempt: its block holds no attempt table",
            id="no-attempt-table",
        ),
        pytest.param(
            served_issue(hand_written({**OPEN_TABLE, "words": [EXISTING]})),
            ["--text", " "],
            "invalid_usage",
            "attempt.words[1].text must be a non-empty string",
            id="blank-text",
        ),
        pytest.param(
            served_issue(hand_written(OPEN_TABLE)),
            ["--text", "words", "--source", "two\nlines"],
            "invalid_usage",
            "attempt.words[0].source must be a non-empty one-line string",
            id="source-over-two-lines",
        ),
        pytest.param(
            served_issue(EDITED_STORED),
            ["--text", "words"],
            "invalid_item",
            "#7 body malformed: attempt.words[0].hash: attempt.words[0] was edited after it was "
            "recorded; a corrected quote is recorded anew; quote needs a valid aco block",
            id="stored-quote-edited",
        ),
        pytest.param(
            served_issue("", state=forge.ItemState.MISSING),
            ["--text", "words"],
            "invalid_item",
            "#7 does not exist",
            id="missing-item",
        ),
        pytest.param(
            served_issue(hand_written(OPEN_TABLE), is_landing=True),
            ["--text", "words"],
            "invalid_item",
            "#7 is a pull request, not an issue; quote needs an issue",
            id="pull-request",
        ),
    ],
)
def test_a_refused_quote_names_its_reason_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    served: LabelWitnessForge,
    flags: list[str],
    reason: str,
    message: str,
) -> None:
    """Spec: QUOTE-02, QUOTE-03, QUOTE-06, QUOTE-07 -- the refusal's sentence on stderr, its
    `--json` envelope, exit 2, no body write, no label."""
    client = serve_forge(monkeypatch, served)

    result = run_cli(["quote", "7", "--source", SOURCE, *flags, "--json"], capsys)

    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == _refusal(reason, message)
    assert (client.body_writes, client.added_labels) == ([], [])


@pytest.mark.usefixtures("github_world")
class TestUsage:
    @pytest.mark.parametrize("missing", ["--text", "--source"])
    def test_a_quote_missing_a_flag_is_refused_as_usage(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        missing: str,
    ) -> None:
        """Spec: QUOTE-02 -- both flags are required, the parser's own refusal."""
        client = serve_forge(monkeypatch, served_issue(hand_written(OPEN_TABLE)))
        flags = {"--text": "words", "--source": SOURCE}
        given = [part for flag, value in flags.items() if flag != missing for part in (flag, value)]

        result = run_cli(["quote", "7", *given], capsys)

        assert (result.status, missing in result.stderr, client.body_writes) == (2, True, [])

    def test_help_lists_the_command_and_each_flag_with_a_help_line(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: QUOTE-09 -- `aco --help` names the command, `aco quote --help` its flags."""
        top = run_cli(["--help"], capsys)
        own = run_cli(["quote", "--help"], capsys)

        option_lines = own.stdout.partition("\noptions:\n")[2]
        described = [
            re.search(rf"^ +{flag}(?: [A-Z]+)? {{2,}}\S", option_lines, re.MULTILINE) is not None
            for flag in ("--text", "--source", "--json")
        ]
        assert ("quote" in top.stdout, described) == (True, [True] * 3)


@pytest.mark.usefixtures("github_world")
def test_a_label_the_forge_refuses_leaves_the_written_quote_and_names_the_repair(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: QUOTE-05 -- the entry stands, exit 2, `partial_write` naming the command that
    sets the label by hand."""
    served = served_issue(hand_written(OPEN_TABLE))
    served.add_label_error = protocol.ClaimError("label refused (simulated)")
    client = serve_forge(monkeypatch, served)

    result = run_cli(["quote", "7", "--text", WEEKLY, "--source", SOURCE, "--json"], capsys)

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
    assert len(_words(stored_attempt(client.item_bodies[7]))) == 1


@pytest.mark.usefixtures("github_world")
def test_an_unwritable_lock_directory_refuses_unavailable_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Spec: QUOTE-04, QUOTE-06 -- the entry is written in the item's turn: a lock that cannot
    be taken refuses `unavailable` with nothing read or written."""
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    client = serve_forge(monkeypatch, served_issue(hand_written(OPEN_TABLE)))

    result = run_cli(["quote", "7", "--text", WEEKLY, "--source", SOURCE, "--json"], capsys)

    prefix = f"ERROR: cannot lock the item at {blocker / 'aco' / 'item-locks'}"
    assert (result.status, result.stderr.startswith(prefix)) == (2, True)
    assert json.loads(result.stdout)["reason"] == "unavailable"
    assert (client.body_writes, client.issue_reference_lookups, client.added_labels) == (
        [],
        [],
        [],
    )
