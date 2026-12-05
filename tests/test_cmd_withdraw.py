"""`aco withdraw` (`docs/specs/withdraw.spec.md`) through a real GitHub checkout,
injecting only at the forge boundary."""

import json
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from cli_fixtures import FROZEN_CLI_NOW, run_cli, track_board_config
from github_fixtures import FakeForge, serve_forge
from option_cards import (
    SECOND_CARD,
    YES_NO_LINE,
    card,
    card_body,
    decide,
    item_body,
    returned_card,
    ruled_card,
)

from aco import board_read, body, forge, github, store
from aco.expectation_grammar import WITHDRAWN_ON

pytestmark = pytest.mark.integration


WITHDRAWN_LINE = '[[expectation]]\ntext = "Zurück"\nwithdrawn_on = 2026-08-01\n'


def three_lines(third: str = SECOND_CARD, *, newline: str = "\n") -> str:
    """Issue #7: line 1 a ruled yes/no line, line 2 an open option line, line 3 `third`."""
    return card_body(third, before="\n" + YES_NO_LINE + "\n" + card(), newline=newline)


def item_forge(
    raw: str,
    *,
    state: forge.ItemState = forge.ItemState.OPEN,
    is_landing: bool = False,
    fail_update_item_body: bool = False,
    read_error: forge.ForgeError | None = None,
) -> FakeForge:
    """A forge whose issue 7 is `raw`; `read_error` fails its one item read."""
    reference = forge.ItemReference(state, "Karte", raw, is_landing)
    return FakeForge(
        issue_references={7: reference},
        fail_update_item_body=fail_update_item_body,
        scripted_item_reads=[] if read_error is None else [read_error],
    )


def entries(raw: str) -> list[dict[str, object]]:
    return body.block_expectation_dicts(body.locate_block(raw).data)


def tombstone(entry: dict[str, object]) -> dict[str, object]:
    """`entry` as withdrawn on the frozen day: its text and the date, nothing else."""
    return {"text": entry["text"], WITHDRAWN_ON: FROZEN_CLI_NOW.date()}


def surrounding_bytes(raw: str) -> tuple[str, str]:
    located = body.locate_block(raw)
    return raw[: located.content_start], raw[located.content_end :]


@pytest.mark.usefixtures("github_world")
class TestWithdrawn:
    @pytest.mark.parametrize(
        "newline", [pytest.param("\n", id="lf"), pytest.param("\r\n", id="crlf")]
    )
    @pytest.mark.parametrize(
        ("third", "line", "sentence"),
        [
            pytest.param(SECOND_CARD, 2, "WITHDRAWN #7 line 2; 1 line(s) still open\n", id="open"),
            pytest.param(
                returned_card(), 3, "WITHDRAWN #7 line 3; 1 line(s) still open\n", id="returned"
            ),
        ],
    )
    @pytest.mark.usefixtures("frozen_today")
    def test_one_line_becomes_its_text_and_today_and_nothing_else_changes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        third: str,
        line: int,
        sentence: str,
        newline: str,
    ) -> None:
        """Spec: WITHDRAW-01, WITHDRAW-02, Never 2, Never 3 -- one entry rewritten, every
        other entry and every byte outside the block kept, the body still valid."""
        raw = three_lines(third, newline=newline)
        client = serve_forge(monkeypatch, item_forge(raw))
        result = run_cli(["withdraw", "7", "--line", str(line)], capsys)
        written = client.item_bodies[7]
        expected = entries(raw)
        expected[line - 1] = tombstone(expected[line - 1])
        located = body.locate_block(written)
        assert (result.status, result.stdout, result.stderr) == (0, sentence, "")
        assert entries(written) == expected
        assert surrounding_bytes(written) == surrounding_bytes(raw)
        assert ("\r\n" in written) is (newline == "\r\n")
        assert body.replace_block(written, located, located.data) == written
        assert run_cli(["check", "-"], capsys, stdin=written).status == 0

    @pytest.mark.usefixtures("frozen_today")
    def test_json_names_the_line_its_date_and_the_open_count(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: WITHDRAW-03, OUT-01 -- the envelope's keys in order."""
        serve_forge(monkeypatch, item_forge(three_lines()))
        result = run_cli(["withdraw", "7", "--line", "2", "--json"], capsys)
        expected = {
            "ok": True,
            "reason": "withdrawn",
            "item": 7,
            "index": 2,
            "withdrawn_on": FROZEN_CLI_NOW.date().isoformat(),
            "open": 1,
        }
        assert (result.status, result.stdout) == (0, json.dumps(expected) + "\n")

    @pytest.mark.parametrize(
        ("as_json", "printed"),
        [
            pytest.param(False, "WITHDRAWN #7 lines 2, 3; 0 line(s) still open\n", id="text"),
            pytest.param(
                True,
                json.dumps(
                    {
                        "ok": True,
                        "reason": "withdrawn",
                        "item": 7,
                        "lines": [{"index": 2}, {"index": 3}],
                        "withdrawn_on": FROZEN_CLI_NOW.date().isoformat(),
                        "open": 0,
                    }
                )
                + "\n",
                id="json",
            ),
        ],
    )
    @pytest.mark.usefixtures("frozen_today")
    def test_several_lines_land_in_one_write_with_one_date(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        as_json: bool,
        printed: str,
    ) -> None:
        """Spec: WITHDRAW-04, WITHDRAW-05 -- an open and a returned line together."""
        raw = three_lines(returned_card())
        client = serve_forge(monkeypatch, item_forge(raw))
        flags = ["--json"] if as_json else []
        result = run_cli(["withdraw", "7", "--line", "2", "--line", "3", *flags], capsys)
        before = entries(raw)
        assert (result.status, result.stdout) == (0, printed)
        assert (len(client.body_writes), client.body_replacings) == (1, [raw])
        assert entries(client.item_bodies[7]) == [before[0], *map(tombstone, before[1:])]

    def test_a_withdrawn_line_then_refuses_a_ruling(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: RULE-37 -- once withdrawn, nobody answers the line."""
        client = serve_forge(monkeypatch, item_forge(three_lines()))
        run_cli(["withdraw", "7", "--line", "2"], capsys).expect_success()
        serve_forge(monkeypatch, item_forge(client.item_bodies[7]))
        refused = run_cli(["rule", "7", *decide("A", "chat")], capsys)
        assert refused.stderr == "ERROR: line 2 was withdrawn by its head\n"


_RULED_FOR_GOOD = "is already ruled; a ruled line stays as it is"
_WITH_A_TOMBSTONE = card_body(card(), before="\n" + WITHDRAWN_LINE)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("as_json", [pytest.param(False, id="text"), pytest.param(True, id="json")])
@pytest.mark.parametrize(
    ("served", "lines", "message", "reason"),
    [
        pytest.param(
            partial(item_forge, _WITH_A_TOMBSTONE),
            ("3",),
            "line 3 out of range: this item has 2 expectation line(s)",
            "line_out_of_range",
            id="out-of-range-counting-the-tombstone",
        ),
        pytest.param(
            partial(item_forge, _WITH_A_TOMBSTONE),
            ("0",),
            "line 0 out of range: this item has 2 expectation line(s)",
            "line_out_of_range",
            id="out-of-range-zero",
        ),
        pytest.param(
            partial(item_forge, _WITH_A_TOMBSTONE),
            ("1",),
            "line 1 was withdrawn by its head",
            "already_withdrawn",
            id="already-withdrawn",
        ),
        pytest.param(
            partial(item_forge, item_body(ruled_card())),
            ("2",),
            f"line 2 {_RULED_FOR_GOOD}",
            "already_ruled",
            id="ruled-option-line",
        ),
        pytest.param(
            partial(item_forge, item_body(card())),
            ("1",),
            f"line 1 {_RULED_FOR_GOOD}",
            "already_ruled",
            id="ruled-yes-no-line",
        ),
        pytest.param(
            partial(item_forge, item_body(card())),
            ("2", "1"),
            f"line 1 {_RULED_FOR_GOOD}",
            "already_ruled",
            id="second-named-line-ruled",
        ),
        pytest.param(
            partial(item_forge, item_body(card())),
            ("5", "1"),
            "line 5 out of range: this item has 2 expectation line(s)",
            "line_out_of_range",
            id="out-of-range-written-first",
        ),
        pytest.param(
            partial(item_forge, item_body(card())),
            ("1", "5"),
            f"line 1 {_RULED_FOR_GOOD}",
            "already_ruled",
            id="ruled-written-first",
        ),
        pytest.param(
            partial(item_forge, "", state=forge.ItemState.MISSING),
            ("1",),
            "#7 does not exist",
            "invalid_item",
            id="missing-item",
        ),
        pytest.param(
            partial(item_forge, item_body(card()), is_landing=True),
            ("2",),
            "#7 is a pull request, not an issue; withdraw needs an issue",
            "invalid_item",
            id="pull-request",
        ),
        pytest.param(
            partial(item_forge, "## Now\nOld prose.\n"),
            ("1",),
            "#7 body malformed: aco: no aco block; withdraw needs a valid aco block",
            "invalid_item",
            id="malformed-body",
        ),
        pytest.param(
            partial(item_forge, item_body(card()), fail_update_item_body=True),
            ("2",),
            "update item body failed (simulated)",
            "unavailable",
            id="write-failure",
        ),
        pytest.param(
            partial(item_forge, item_body(card()), read_error=forge.ForgeError("item read failed")),
            ("2",),
            "item read failed",
            "unavailable",
            id="read-failure",
        ),
    ],
)
def test_refusal_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    served: Callable[[], FakeForge],
    lines: tuple[str, ...],
    message: str,
    reason: str,
    as_json: bool,
) -> None:
    """Spec: WITHDRAW-04, WITHDRAW-06, WITHDRAW-07, WITHDRAW-08, WITHDRAW-10, WITHDRAW-11,
    WITHDRAW-13, WITHDRAW-14, Never 1 -- the first refusal in written order, and no write."""
    client = serve_forge(monkeypatch, served())
    named = [flag for index in lines for flag in ("--line", index)]
    result = run_cli(["withdraw", "7", *named, *(["--json"] if as_json else [])], capsys)
    envelope = {"ok": False, "reason": reason, "message": message}
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert result.stdout == (json.dumps(envelope) + "\n" if as_json else "")
    assert client.item_bodies == {}


@pytest.mark.usefixtures("github_world")
def test_a_line_named_twice_refuses_before_any_forge_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: WITHDRAW-09 -- `invalid_usage`, the item never read."""
    client = serve_forge(monkeypatch, item_forge(three_lines()))
    result = run_cli(["withdraw", "7", "--line", "2", "--line", "2", "--json"], capsys)
    message = "line 2 is named twice"
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": "invalid_usage", "message": message}
    assert client.issue_reference_lookups == []


@pytest.mark.parametrize(
    ("directory_fixture", "pin", "repo_flag", "boundaries", "message", "reason"),
    [
        pytest.param(
            "clone",
            'storage = "state-ref"\n',
            ["--repo", "acme/items"],
            ((github, "GitHubForge"), (store, "fetch_state")),
            "--repo is meaningless under storage = state-ref",
            "invalid_usage",
            id="state-ref-repo",
        ),
        pytest.param(
            "tmp_path",
            None,
            [],
            (
                (github, "discover_repository"),
                (github, "GitHubForge"),
                (board_read, "item_or_refuse"),
            ),
            "this command reads the repository's configuration from .aco/board.toml and needs "
            "a checkout (a shallow one is enough): fatal: not a git repository "
            "(or any of the parent directories): .git",
            "unavailable",
            id="checkout",
        ),
    ],
)
def test_context_refuses_before_the_forge(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    directory_fixture: str,
    pin: str | None,
    repo_flag: list[str],
    boundaries: tuple[tuple[object, str], ...],
    message: str,
    reason: str,
) -> None:
    """Spec: WITHDRAW-12, PIN-04 -- `--repo` names no state-ref store; Never 7, CHECK-10 --
    without a checkout, the refusal comes before the forge and the item."""
    directory: Path = request.getfixturevalue(directory_fixture)
    monkeypatch.chdir(directory)
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("GIT_DISCOVERY_ACROSS_FILESYSTEM", "1")
    if pin is not None:
        track_board_config(directory, pin)

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("the context refusal must precede this boundary")

    for owner, name in boundaries:
        monkeypatch.setattr(owner, name, forbidden)
    result = run_cli([*repo_flag, "withdraw", "258", "--line", "1", "--json"], capsys)
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": reason, "message": message}


@pytest.mark.parametrize(
    ("arguments", "sentence"),
    [
        pytest.param(
            ["withdraw", "7"],
            "aco withdraw: error: one of the arguments --line --step is required",
            id="neither-line-nor-step",
        ),
        pytest.param(
            ["withdraw", "7", "--line", "2", "--step"],
            "aco withdraw: error: argument --step: not allowed with argument --line",
            id="line-and-step",
        ),
        pytest.param(
            ["withdraw", "7", "--line", "2", "--via", "chat"],
            "aco: error: unrecognized arguments: --via chat",
            id="via",
        ),
        pytest.param(
            ["withdraw", "7", "--line", "2", "--card-hash", "sha256:0"],
            "aco: error: unrecognized arguments: --card-hash sha256:0",
            id="card-hash",
        ),
    ],
)
def test_the_parser_refuses_before_the_command(
    capsys: pytest.CaptureFixture[str], arguments: list[str], sentence: str
) -> None:
    """Spec: WITHDRAW-23, the reason table's parser row, Never 4 -- one of `--line` and `--step`
    is required and they exclude each other; `--via` and `--card-hash` are no flags of this
    command."""
    result = run_cli(arguments, capsys)
    assert (result.status, result.stderr.splitlines()[-1]) == (2, sentence)


@pytest.mark.parametrize("flag", ["--line", "--step", "--reason", "--json"])
def test_help_names_each_flag_with_a_help_line(
    capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    """Spec: WITHDRAW-23, the intro -- `--line`, `--step`, `--reason` and `--json`, each with its
    own help line."""
    lines = [line.strip() for line in run_cli(["withdraw", "--help"], capsys).stdout.splitlines()]
    entry = next(index for index, line in enumerate(lines) if line.split()[:1] == [flag])
    invocation_and_help = re.split(r"\s{2,}", lines[entry], maxsplit=1)
    help_text = invocation_and_help[1] if len(invocation_and_help) > 1 else lines[entry + 1]

    assert help_text != ""
    assert not help_text.startswith("-")


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("as_json", [pytest.param(False, id="text"), pytest.param(True, id="json")])
def test_an_unwritable_lock_directory_refuses_unavailable_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    as_json: bool,
) -> None:
    """Spec: WITHDRAW-16 -- a lock the item cannot take names its path and writes nothing."""
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    client = serve_forge(monkeypatch, item_forge(three_lines()))
    result = run_cli(["withdraw", "7", "--line", "2", *(["--json"] if as_json else [])], capsys)
    refusal = json.loads(result.stdout) if as_json else {"reason": "unavailable"}
    prefix = f"ERROR: cannot lock the item at {blocker / 'aco' / 'item-locks'}"
    assert (result.status, result.stderr.startswith(prefix), refusal["reason"]) == (
        2,
        True,
        "unavailable",
    )
    assert (client.item_bodies, client.issue_reference_lookups) == ({}, [])


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("as_json", [pytest.param(False, id="text"), pytest.param(True, id="json")])
@pytest.mark.parametrize(
    ("answer", "reason", "sentence"),
    [
        pytest.param(
            forge.ForgeBodyOverwrittenError(7, "2026-11-08T10:05:00Z", "ghost", kept=False),
            {"reason": "overwritten", "kept": False},
            "#7 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z",
            id="overwritten",
        ),
        pytest.param(
            forge.ForgeBodyOverwrittenError(7, "2026-11-08T10:05:00Z", "ghost", kept=True),
            {"reason": "overwritten", "kept": True},
            "#7 body written over a change by ghost at 2026-11-08T10:05:00Z aco had not read; "
            "that change is only in the edit history",
            id="kept",
        ),
        pytest.param(
            forge.ForgeBodyNotVerifiedError(7, "timeout"),
            {"reason": "not_verified"},
            "#7 body written, not verified (timeout)",
            id="not-verified",
        ),
    ],
)
def test_a_withdrawal_whose_write_the_check_answers_prints_the_check_sentence(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: forge.ForgeBodyWrittenError,
    reason: dict[str, object],
    sentence: str,
    as_json: bool,
) -> None:
    """Spec: WITHDRAW-17, OUT-10, OUT-11 -- the check's own sentence, exit 2, `overwritten` (with
    `kept`) or `not_verified`; the withdrawal is written."""
    initial = item_body(card())
    served = item_forge(initial)
    served.update_item_body_error = answer
    served.update_item_body_lands_before_error = True
    client = serve_forge(monkeypatch, served)

    result = run_cli(["withdraw", "7", "--line", "2", *(["--json"] if as_json else [])], capsys)

    envelope = {"ok": False, **reason, "message": sentence}
    assert (result.status, result.stderr) == (2, f"ERROR: {sentence}\n")
    assert result.stdout == (json.dumps(envelope) + "\n" if as_json else "")
    assert client.item_bodies[7] != initial


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    ("answer", "reason", "sentence"),
    [
        pytest.param(
            forge.ForgeBodyChangedError(7, "2026-11-08T10:05:00Z", "ghost", recorded=True),
            {"reason": "changed", "recorded": True},
            "#7 body not written: changed by ghost at 2026-11-08T10:05:00Z after aco read it; "
            "read it again and repeat the change",
            id="changed",
        ),
        pytest.param(
            forge.ForgeBodyUnreadError(7, "timeout"),
            {"reason": "not_written"},
            "#7 body not written: its edit history could not be read (timeout)",
            id="not-written",
        ),
    ],
)
def test_a_withdrawal_the_check_stops_before_the_write_prints_the_check_sentence(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: forge.ForgeBodyNotWrittenError,
    reason: dict[str, object],
    sentence: str,
) -> None:
    """Spec: OUT-16, OUT-17 -- the check's own sentence, exit 2, `changed` (with `recorded`)
    or `not_written`; the body stays as it was."""
    served = item_forge(item_body(card()))
    served.update_item_body_error = answer
    client = serve_forge(monkeypatch, served)

    result = run_cli(["withdraw", "7", "--line", "2", "--json"], capsys)

    envelope = {"ok": False, **reason, "message": sentence}
    assert (result.status, result.stdout, result.stderr) == (
        2,
        json.dumps(envelope) + "\n",
        f"ERROR: {sentence}\n",
    )
    assert client.item_bodies == {}
