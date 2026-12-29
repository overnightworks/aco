"""`aco next` and the attempt of an item: an ended one still open is listed under `close:`, a
running one is never proposed, and a container whose attempt runs is never closable
(NEXT-07, NEXT-18, NEXT-20, NEXT-28, NEXT-43, NEXT-59, NEXT-75, NEXT-76, NEXT-77)."""

import json
from pathlib import Path
from typing import Any

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE
from board_fixtures import (
    HELD_FOR_THE_OPERATOR,
    TRIGGER_WAIT,
    WAIT_TRIGGER,
    board_issue,
    complete_contract,
    container_with_children,
    slice_entries,
)
from cli_fixtures import freeze_cli_now, run_cli
from github_fixtures import FakeForge, serve_forge
from option_cards import returned_option_entry
from store_fixtures import claim_intent, publish_claims_from_a_second_clone

from aco import board_config, forge_records, protocol
from aco.body import ItemKind
from aco.untyped_data import is_records

RUNNING_PHRASE = (
    "an attempt without its outcome: record it with aco outcome once it ended; "
    "while it runs, its work goes on a child or another item"
)


pytestmark = [pytest.mark.usefixtures("github_world"), pytest.mark.integration]


def task(
    number: int,
    title: str,
    block_entries: dict[str, Any] | None = None,
    *,
    labels: tuple[str, ...] = (),
) -> forge_records.Issue:
    return board_issue(
        number,
        title,
        complete_contract("Ship it.", **(block_entries or {})),
        labels=labels,
        kind=ItemKind.TASK,
    )


def serve(
    monkeypatch: pytest.MonkeyPatch,
    *issues: forge_records.Issue,
    children: dict[int, forge_records.ChildList] | None = None,
) -> None:
    """Serves a fake forge with `issues` as its board and `children` by parent number."""
    freeze_cli_now(monkeypatch)
    serve_forge(monkeypatch, FakeForge(board_issues=issues, children=children or {}))


def skipped_reasons(payload: dict[str, object]) -> list[tuple[object, object]]:
    skipped = payload["skipped"]
    assert is_records(skipped)
    return [(entry["number"], entry["reason"]) for entry in skipped]


def test_an_ended_attempt_is_closed_and_a_running_one_is_not_pulled(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-18, NEXT-28, NEXT-75, NEXT-77 (E-NEXT-26)."""
    serve(
        monkeypatch,
        task(70, "Top ranked work"),
        task(73, "Ended", {"attempt": ENDED_TABLE}),
        task(74, "Running", {"attempt": OPEN_TABLE}),
    )

    result = run_cli(["next"], capsys)

    lines = result.stdout.splitlines()
    assert (result.status, lines[0], lines[-4:]) == (
        0,
        "#70 score -10: Top ranked work",
        ["close: #73", "", "SKIPPED", f"#74: {RUNNING_PHRASE}"],
    )


def test_a_running_task_ranked_above_a_free_one_is_never_first(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-77 -- the free Task is first and --json names the running one as skipped."""
    serve(
        monkeypatch,
        task(74, "Running", {"attempt": OPEN_TABLE}, labels=("security",)),
        task(70, "Free"),
    )

    payload = json.loads(run_cli(["next", "--json"], capsys).stdout)

    assert (payload["number"], payload["close"], skipped_reasons(payload)) == (
        70,
        [],
        [(74, RUNNING_PHRASE)],
    )


def _item_row(
    block_entries: dict[str, object],
    claimed: bool,
    expected: tuple[list[int], list[int], list[tuple[int, str]]],
    *,
    id: str,
):
    return pytest.param(block_entries, claimed, expected, id=id)


@pytest.mark.parametrize(
    ("block_entries", "claimed", "expected"),
    [
        _item_row({"attempt": ENDED_TABLE}, True, ([], [], [(73, "claimed")]), id="claimed"),
        _item_row(
            {"attempt": ENDED_TABLE, **HELD_FOR_THE_OPERATOR},
            False,
            ([], [73], []),
            id="waiting-on-the-operator",
        ),
        _item_row(
            {"attempt": ENDED_TABLE, "wait": TRIGGER_WAIT},
            False,
            ([73], [], []),
            id="waiting-on-a-trigger-is-still-closed",
        ),
        _item_row(
            {"attempt": OPEN_TABLE},
            True,
            ([], [], [(73, "claimed")]),
            id="a-claimed-running-attempt-reads-its-claim",
        ),
        _item_row(
            {"attempt": OPEN_TABLE, "wait": TRIGGER_WAIT},
            False,
            ([], [], [(73, RUNNING_PHRASE)]),
            id="a-running-attempt-reads-its-phrase-before-a-trigger-wait",
        ),
        _item_row(
            {"attempt": OPEN_TABLE, **HELD_FOR_THE_OPERATOR},
            False,
            ([], [73], []),
            id="a-running-attempt-waiting-on-the-operator",
        ),
    ],
)
def test_an_item_is_listed_for_its_close_only_when_nothing_else_holds_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    block_entries: dict[str, Any],
    claimed: bool,
    expected: tuple[list[int], list[int], list[tuple[int, str]]],
) -> None:
    """Spec: NEXT-28, NEXT-39, NEXT-59, NEXT-75, NEXT-77"""
    serve(monkeypatch, task(73, "Attempt", block_entries))
    claims = (claim_intent(identity=protocol.IssueIdentity(73), scope=("a.py",)),)
    publish_claims_from_a_second_clone(github_clone, bare_remote, claims if claimed else ())

    payload = json.loads(run_cli(["next", "--json"], capsys).stdout)

    assert (payload["close"], payload["waiting_on_operator"], skipped_reasons(payload)) == expected


def test_an_ended_attempt_alone_names_no_work_and_lists_its_close(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-20, NEXT-75 -- `close:` names the ended attempt, never `none`."""
    serve(monkeypatch, task(73, "Ended", {"attempt": ENDED_TABLE}))

    result = run_cli(["next"], capsys)

    assert (result.status, result.stdout.splitlines()) == (
        3,
        ["No actionable item.", "parallel: none", "scope unknown: none", "close: #73"],
    )


def test_an_idea_with_an_ended_attempt_is_never_listed_for_its_close(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-43, NEXT-75"""
    serve(
        monkeypatch,
        task(73, "Ended idea", {"attempt": ENDED_TABLE}, labels=(board_config.DEFAULT_IDEA_LABEL,)),
    )

    payload = json.loads(run_cli(["next", "--json"], capsys).stdout)

    assert (payload["close"], payload["ideas"], skipped_reasons(payload)) == ([], [73], [])


def test_a_malformed_attempt_names_its_body_defect_not_an_attempt_reason(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-50, NEXT-36 -- a body that does not read has no attempt stage."""
    serve(monkeypatch, task(73, "Malformed", {"attempt": {**OPEN_TABLE, "outcome": "finished"}}))

    payload = json.loads(run_cli(["next", "--json"], capsys).stdout)

    (number, reason), *rest = skipped_reasons(payload)
    assert (number, reason, rest) == (
        73,
        "body malformed: attempt.outcome: "
        "attempt.outcome must be kept, taken_back, dropped, or replaced",
        [],
    )


def _container_row(
    block_entries: dict[str, object],
    expected: tuple[str, list[int], list[tuple[int, str]]],
    *,
    id: str,
):
    return pytest.param(block_entries, expected, id=id)


@pytest.mark.parametrize(
    ("block_entries", "expected"),
    [
        _container_row(
            {"attempt": OPEN_TABLE},
            ("nothing_actionable", [], [(7, RUNNING_PHRASE)]),
            id="a-running-container-is-not-closable",
        ),
        _container_row(
            {"attempt": OPEN_TABLE, "expectation": [returned_option_entry()]},
            (
                "nothing_actionable",
                [],
                [(7, "held by an option line sent back to its head")],
            ),
            id="a-returned-line-reads-before-the-running-attempt",
        ),
        _container_row(
            {"attempt": OPEN_TABLE, "wait": TRIGGER_WAIT},
            ("nothing_actionable", [], [(7, f"waiting: {WAIT_TRIGGER}")]),
            id="a-trigger-wait-reads-before-the-running-attempt",
        ),
        _container_row(
            {"attempt": ENDED_TABLE},
            ("close_container", [7], []),
            id="an-ended-container-is-closable",
        ),
        _container_row(
            {"attempt": OPEN_TABLE, "slice": slice_entries("Scheibe 1")},
            ("cut_slice", [], []),
            id="an-uncut-row-is-cut-beside-the-running-attempt",
        ),
        _container_row(
            {"attempt": ENDED_TABLE, "slice": slice_entries("Scheibe 1")},
            ("cut_slice", [], []),
            id="an-uncut-row-is-cut-beside-the-ended-attempt",
        ),
    ],
)
def test_a_childless_container_is_closable_only_when_its_attempt_ended_and_no_row_waits(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    block_entries: dict[str, Any],
    expected: tuple[str, list[int], list[tuple[int, str]]],
) -> None:
    """Spec: NEXT-05, NEXT-07, NEXT-18, NEXT-59, NEXT-73, NEXT-76"""
    container, children = container_with_children(
        7, closed=1, body=complete_contract("keiner", **block_entries)
    )
    serve(monkeypatch, container, children={7: children})

    payload = json.loads(run_cli(["next", "--json"], capsys).stdout)

    assert (payload["reason"], payload["close"], skipped_reasons(payload)) == expected
