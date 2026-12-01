"""`aco outcome ITEM OUTCOME` (`specs/outcome.spec.md`) on a real `storage = "state-ref"`
checkout and a bare `file://` remote. The GitHub twins live in `test_cmd_outcome.py`."""

import json
from datetime import date
from functools import partial
from pathlib import Path

import pytest
from attempt_tables import (
    ENDED_AT_TODAY,
    ENDED_TABLE,
    ENDING_FLAGS,
    OPEN_TABLE,
    TODAY,
    TOMORROW,
    YESTERDAY,
    end_attempt,
    missing_outcome_sentence,
    state_ref_attempt_file,
    stored_attempt,
)
from cli_fixtures import freeze_cli_now, run_cli, set_git_identity
from store_fixtures import seed_state_ref_checkout, stored_item_file

from aco import item_attempt

ITEM_ID = "aco-000001"
OPEN_ATTEMPT = state_ref_attempt_file(OPEN_TABLE)
CLOSED_ATTEMPT = state_ref_attempt_file(OPEN_TABLE, closed=True)


@pytest.fixture(autouse=True)
def frozen_clock_and_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze_cli_now(monkeypatch)
    set_git_identity(monkeypatch)


@pytest.fixture
def seeded(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """The checkout pinned to `storage = "state-ref"` over `bare_remote`, item `ITEM_ID` holding
    the bytes a test names through `indirect` parametrization, an open attempt by default."""
    content = getattr(request, "param", OPEN_ATTEMPT)
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, {f"{ITEM_ID}.md": content}
    )


def _shown_attempt(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    shown = json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)
    return stored_attempt(shown["body"])


_end = partial(end_attempt, ITEM_ID)


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize("outcome", item_attempt.UNSHOWN_OUTCOMES)
def test_an_open_attempt_takes_each_outcome_and_no_label_is_called(
    capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    """Spec: OUTCOME-01, OUTCOME-08, OUTCOME-14 -- the item id in the line, the ended table
    read back by `item show`; the state-ref forge has no label to call, and the body passes
    `check -`."""
    result = _end(capsys, outcome=outcome)
    shown = json.loads(run_cli(["item", "show", ITEM_ID, "--json"], capsys).stdout)["body"]
    assert (result.status, result.stdout, result.stderr) == (
        0,
        f"ENDED {ITEM_ID} {outcome} {TODAY}\n",
        "",
    )
    assert _shown_attempt(capsys) == {**OPEN_TABLE, **ENDED_AT_TODAY, "outcome": outcome}
    assert run_cli(["check", "-"], capsys, stdin=shown).status == 0


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        pytest.param([], TODAY, id="omitted-is-today"),
        pytest.param(["--ended-on", str(YESTERDAY)], YESTERDAY, id="earlier"),
    ],
)
def test_the_end_defaults_to_today_and_may_be_earlier(
    capsys: pytest.CaptureFixture[str], flags: list[str], expected: date
) -> None:
    """Spec: OUTCOME-03 -- `--ended-on` is today's UTC date when omitted, and no later."""
    result = _end(capsys, *flags)
    assert (result.status, result.stdout) == (0, f"ENDED {ITEM_ID} dropped {expected}\n")
    assert _shown_attempt(capsys)["ended_on"] == expected


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize("seeded", [CLOSED_ATTEMPT], indirect=True, ids=["closed"])
def test_a_hand_closed_running_attempt_reads_malformed_and_takes_no_outcome(
    bare_remote: Path, worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUTCOME-07, OUTCOME-11 -- under `state-ref` no closed item runs: `item show` and
    `aco outcome` refuse it as malformed (BODY-160), and nothing is written."""
    before = stored_item_file(bare_remote, worktree, ITEM_ID)
    shown = run_cli(["item", "show", ITEM_ID], capsys)
    result = _end(capsys)
    sentence = f"body malformed: attempt: {missing_outcome_sentence('a closed item')}"
    assert (shown.status, sentence in shown.stderr) == (2, True)
    assert (result.status, sentence in result.stderr) == (2, True)
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == before


@pytest.mark.usefixtures("seeded")
def test_the_success_envelope_names_the_item_the_outcome_and_the_day(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: OUTCOME-12 -- `--json` prints reason `ended`, item, outcome and ended_on."""
    result = _end(capsys, "--json", outcome="replaced")
    assert (result.status, json.loads(result.stdout)) == (
        0,
        {
            "ok": True,
            "reason": "ended",
            "item": 1,
            "outcome": "replaced",
            "ended_on": str(TODAY),
        },
    )


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize(
    ("seeded", "flags", "reason", "message"),
    [
        pytest.param(
            OPEN_ATTEMPT,
            ["--ended-on", str(TOMORROW)],
            "invalid_usage",
            f"--ended-on {TOMORROW} is after today's UTC date {TODAY}; "
            "an attempt cannot end later than today",
            id="a-later-day",
        ),
        pytest.param(
            state_ref_attempt_file(None),
            [],
            "not_an_attempt",
            f"{ITEM_ID} is no attempt: its block holds no attempt table",
            id="no-attempt-table",
        ),
        pytest.param(
            state_ref_attempt_file(ENDED_TABLE),
            [],
            "already_ended",
            f"{ITEM_ID} already ended as dropped on 2026-11-01",
            id="already-ended",
        ),
    ],
    indirect=["seeded"],
)
def test_a_refused_outcome_names_its_reason_and_writes_nothing(
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    reason: str,
    message: str,
) -> None:
    """Spec: OUTCOME-03, OUTCOME-05, OUTCOME-06, OUTCOME-13 -- the refusal's sentence, its
    `--json` envelope, exit 2, the stored bytes unchanged."""
    before = stored_item_file(bare_remote, worktree, ITEM_ID)
    result = _end(capsys, *flags, "--json")
    assert (result.status, result.stderr) == (2, f"ERROR: {message}\n")
    assert json.loads(result.stdout) == {"ok": False, "reason": reason, "message": message}
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == before


@pytest.mark.usefixtures("seeded")
def test_repo_is_refused_as_invalid_usage_under_state_ref(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: OUTCOME-11 -- `--repo` refuses under `state-ref`, as for `rule`."""
    result = run_cli(
        ["--repo", "acme/items", "outcome", ITEM_ID, "dropped", *ENDING_FLAGS, "--json"], capsys
    )
    assert (result.status, result.stderr) == (
        2,
        "ERROR: --repo is meaningless under storage = state-ref\n",
    )
    assert json.loads(result.stdout)["reason"] == "invalid_usage"


@pytest.mark.usefixtures("seeded")
def test_an_unwritable_lock_directory_refuses_unavailable_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Spec: OUTCOME-10, OUTCOME-11 -- a lock the item's turn cannot take refuses
    `unavailable`, the stored bytes unchanged."""
    before = stored_item_file(bare_remote, worktree, ITEM_ID)
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_STATE_HOME", str(blocker))
    result = _end(capsys, "--json")
    assert (result.status, json.loads(result.stdout)["reason"]) == (2, "unavailable")
    assert stored_item_file(bare_remote, worktree, ITEM_ID) == before
