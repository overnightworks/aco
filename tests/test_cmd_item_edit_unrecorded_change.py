"""`aco item edit` over GitHub refuses to write an issue body over a change GitHub made without
recording a revision, and restores the newest revision on request (`docs/specs/output.spec.md`
OUT-15, OUT-16, `docs/specs/item.spec.md`). Only the `gh` transport is a fake: one item with
its body, edit history and last transfer."""

import json
from collections.abc import Callable

import pytest
from attempt_tables import OPEN_TABLE, hand_written
from board_fixtures import MINIMAL_BLOCK_TOML, REPOSITORY, block_body
from cli_fixtures import run_cli
from github_fixtures import serve_forge
from issue_on_github import ItemOnGitHub, Revision
from item_base import edit_item

from aco import forge, github, item_attempt, protocol

ITEM = 72
CLEAN = block_body(MINIMAL_BLOCK_TOML)
REWRITTEN = block_body(MINIMAL_BLOCK_TOML, before="Prose naming overnightworks/aco#4.\n\n")
EDIT = ["item", "edit", str(ITEM), "--caller", "operator"]
AFTER_THE_NEWEST_REVISION = "2026-12-05T10:00:00Z"
RESTORE = ["item", "edit", str(ITEM), "--restore-revision"]
EDITED = f"EDITED #{ITEM} caller=operator\n"


def _served(monkeypatch: pytest.MonkeyPatch, item: ItemOnGitHub) -> ItemOnGitHub:
    serve_forge(monkeypatch, github.GitHubForge(github.repository_id(REPOSITORY), run=item.run))
    return item


pytestmark = pytest.mark.usefixtures("github_world")


@pytest.mark.parametrize(
    "arranged",
    [
        pytest.param(lambda: ItemOnGitHub(CLEAN), id="an-issue-with-no-revision"),
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, [Revision(CLEAN)]),
            id="a-live-body-equal-to-the-newest-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(
                CLEAN, [Revision(REWRITTEN)], transferred_at=AFTER_THE_NEWEST_REVISION
            ),
            id="an-issue-transferred-after-its-newest-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, [Revision(REWRITTEN, deleted=True)]),
            id="a-deleted-newest-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, [Revision(CLEAN)], graphql_line_ending="\r\n"),
            id="a-body-GraphQL-gives-with-other-line-endings",
        ),
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, graphql_line_ending="\r\n"),
            id="an-issue-with-no-revision-GraphQL-gives-with-other-line-endings",
        ),
    ],
)
def test_a_body_the_check_lets_through_is_written_once_and_ends_exit_zero(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arranged: Callable[[], ItemOnGitHub],
) -> None:
    """Spec: OUT-19 -- the written cases end `EDITED`, with no `kept` answer."""
    item = _served(monkeypatch, arranged())

    result = run_cli(EDIT, capsys)

    assert (result.status, result.stdout, result.stderr, len(item.patches)) == (0, EDITED, "", 1)


def test_a_body_equal_to_the_newest_revision_is_written_over_a_rewritten_live_body(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUT-19 -- the repair: a live body GitHub rewrote, replaced by the body of its newest
    revision, is written and ends exit 0."""
    item = _served(monkeypatch, ItemOnGitHub(REWRITTEN, [Revision(CLEAN)]))

    result = edit_item(str(ITEM), capsys, stdin=CLEAN)

    assert (result.status, result.stdout, item.patches) == (0, f"EDITED #{ITEM}\n", [CLEAN])


RECORDED = (
    f"#{ITEM} body not written: changed by ghost at 2026-12-05T09:00:00Z after aco read it; "
    "read it again and repeat the change"
)
UNRECORDED = (
    f"#{ITEM} body not written: it differs from its newest revision by ghost at "
    "2026-12-05T09:00:00Z without a revision of its own; "
    f"restore that revision first: aco item edit {ITEM} --restore-revision"
)
UNREAD = f"#{ITEM} body not written: its edit history could not be read (timeout)"


@pytest.mark.parametrize(
    ("arranged", "reason", "sentence"),
    [
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, [Revision(REWRITTEN)], pre_write_body=REWRITTEN),
            {"reason": "changed", "recorded": True},
            RECORDED,
            id="a-body-changed-since-aco-read-it",
        ),
        pytest.param(
            lambda: ItemOnGitHub(REWRITTEN, [Revision(CLEAN)]),
            {"reason": "changed", "recorded": False},
            UNRECORDED,
            id="a-live-body-differing-from-its-newest-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(CLEAN, pre_write_failure=forge.ForgeTransientError("timeout")),
            {"reason": "not_written"},
            UNREAD,
            id="an-edit-history-that-cannot-be-read",
        ),
    ],
)
@pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
def test_a_body_the_check_refuses_prints_its_sentence_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arranged: Callable[[], ItemOnGitHub],
    reason: dict[str, object],
    sentence: str,
    as_json: bool,
) -> None:
    """Spec: OUT-15, OUT-16, OUT-17, OUT-18, ITEM-100 -- the check's sentence, exit 2,
    `changed` with `recorded` (or `not_written`) and `message` last; no PATCH is sent."""
    item = _served(monkeypatch, arranged())

    result = run_cli([*EDIT, *(["--json"] * as_json)], capsys)

    envelope = {"ok": False, **reason, "message": sentence}
    assert (result.status, result.stderr, item.patches) == (2, f"ERROR: {sentence}\n", [])
    assert result.stdout == (json.dumps(envelope) + "\n" if as_json else "")


@pytest.mark.parametrize(
    "arranged",
    [
        pytest.param([Revision(CLEAN)], id="an-issue-with-a-revision"),
        pytest.param([], id="an-issue-with-no-revision"),
        pytest.param([Revision(REWRITTEN, deleted=True)], id="a-deleted-newest-revision"),
    ],
)
def test_a_change_saved_between_the_check_and_the_patch_is_kept_and_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], arranged: list[Revision]
) -> None:
    """Spec: OUT-10 -- the write stands, and the sentence names the editor of the change it
    went over."""
    racing = Revision("hand edit", editor="ada", edited_at="2026-12-05T12:00:00Z")
    item = _served(monkeypatch, ItemOnGitHub(CLEAN, list(arranged), racing=racing))

    result = run_cli(EDIT, capsys)

    assert (result.status, len(item.patches)) == (2, 1)
    assert result.stderr == (
        f"ERROR: #{ITEM} body written over a change by ada at 2026-12-05T12:00:00Z "
        "aco had not read; that change is only in the edit history\n"
    )


@pytest.mark.parametrize(
    ("live", "transferred_at"),
    [
        pytest.param(REWRITTEN, None, id="a-rewritten-live-body"),
        pytest.param(REWRITTEN, "2026-12-05T08:00:00Z", id="a-transfer-before-the-newest-revision"),
    ],
)
def test_restore_revision_writes_the_newest_revision_as_the_whole_body(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    live: str,
    transferred_at: str | None,
) -> None:
    """Spec: ITEM-95 -- `--restore-revision` prints `EDITED #<n>`, exit 0, and the body equals
    the newest revision."""
    item = _served(
        monkeypatch, ItemOnGitHub(live, [Revision(CLEAN)], transferred_at=transferred_at)
    )

    result = run_cli(RESTORE, capsys)

    assert (result.status, result.stdout, item.body) == (0, f"EDITED #{ITEM}\n", CLEAN)


@pytest.mark.parametrize(
    ("arranged", "sentence"),
    [
        pytest.param(
            lambda: ItemOnGitHub(REWRITTEN),
            f"#{ITEM} has no edit revision to restore",
            id="no-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(REWRITTEN, [Revision(CLEAN, deleted=True)]),
            f"#{ITEM} has no edit revision to restore",
            id="a-deleted-newest-revision",
        ),
        pytest.param(
            lambda: ItemOnGitHub(
                REWRITTEN, [Revision(CLEAN)], transferred_at=AFTER_THE_NEWEST_REVISION
            ),
            f"#{ITEM} was transferred after its newest revision; "
            "restoring it would re-point its references",
            id="transferred-after-its-newest-revision",
        ),
    ],
)
@pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
def test_restore_revision_refuses_what_it_cannot_restore_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arranged: Callable[[], ItemOnGitHub],
    sentence: str,
    as_json: bool,
) -> None:
    """Spec: ITEM-96, ITEM-97 -- exit 2, `reason: "precondition_failed"`, nothing written."""
    item = _served(monkeypatch, arranged())

    result = run_cli([*RESTORE, *(["--json"] * as_json)], capsys)

    envelope = {"ok": False, "reason": "precondition_failed", "message": sentence}
    assert (result.status, result.stderr, item.patches) == (2, f"ERROR: {sentence}\n", [])
    assert result.stdout == (json.dumps(envelope) + "\n" if as_json else "")


def test_restore_revision_of_an_edit_history_that_cannot_be_read_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: OUT-17 -- the forge's check before the write answers: `not_written`, exit 2,
    nothing written."""
    item = _served(
        monkeypatch,
        ItemOnGitHub(
            REWRITTEN, [Revision(CLEAN)], pre_write_failure=forge.ForgeTransientError("timeout")
        ),
    )

    result = run_cli([*RESTORE, "--json"], capsys)

    envelope = {"ok": False, "reason": "not_written", "message": UNREAD}
    assert (result.status, result.stdout, item.patches) == (2, json.dumps(envelope) + "\n", [])


def test_restore_revision_names_the_label_it_could_not_set_after_writing_the_body(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-85 -- a restored body with an `[attempt]` table whose label fails stands,
    exit 2, `partial_write`."""
    label = item_attempt.ATTEMPT_LABEL
    attempt = hand_written(OPEN_TABLE)
    item = _served(
        monkeypatch,
        ItemOnGitHub(
            REWRITTEN,
            [Revision(attempt)],
            label_failure=protocol.ClaimError("label refused (simulated)"),
        ),
    )

    result = run_cli([*RESTORE, "--json"], capsys)

    sentence = (
        f"#{ITEM} is written, but the label {label} was not set: label refused (simulated); "
        f"set it with gh issue edit {ITEM} --add-label {label}"
    )
    envelope = {
        "ok": False,
        "reason": "partial_write",
        "written": ITEM,
        "failed": f"set the label {label} on #{ITEM}",
        "message": sentence,
    }
    assert (result.status, result.stdout, item.body) == (2, json.dumps(envelope) + "\n", attempt)


def test_restore_revision_of_a_body_already_equal_to_it_prints_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-98 -- `UNCHANGED #<n>`, exit 0, nothing written."""
    item = _served(monkeypatch, ItemOnGitHub(CLEAN, [Revision(CLEAN)]))

    result = run_cli(RESTORE, capsys)

    assert (result.status, result.stdout, item.patches) == (0, f"UNCHANGED #{ITEM}\n", [])


@pytest.mark.parametrize(
    "flag",
    [
        pytest.param(["--caller", "operator"], id="caller"),
        pytest.param(["--size", "S"], id="size"),
        pytest.param(["--kind", "task"], id="kind"),
    ],
)
def test_restore_revision_takes_no_other_field_flag(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], flag: list[str]
) -> None:
    """Spec: ITEM-95 -- another field flag beside it is refused before anything is written."""
    item = _served(monkeypatch, ItemOnGitHub(REWRITTEN, [Revision(CLEAN)]))

    result = run_cli([*RESTORE, *flag], capsys)

    assert (result.status, item.patches) == (2, [])
    assert f"not allowed with argument {RESTORE[-1]}" in result.stderr


def test_restore_revision_reads_no_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-49 -- a body piped to it is refused before anything is written."""
    item = _served(monkeypatch, ItemOnGitHub(REWRITTEN, [Revision(CLEAN)]))

    result = run_cli(RESTORE, capsys, stdin=CLEAN)

    assert (result.status, item.patches) == (2, [])
    assert (
        result.stderr == "ERROR: item edit --restore-revision reads no stdin; drop the redirect\n"
    )


def test_a_repeated_restore_of_the_revision_it_wrote_prints_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-95, ITEM-98 -- the second run finds the body already equal to the newest
    revision and writes nothing."""
    item = _served(monkeypatch, ItemOnGitHub(REWRITTEN, [Revision(CLEAN)]))

    first = run_cli(RESTORE, capsys)
    second = run_cli(RESTORE, capsys)

    assert (first.stdout, second.stdout, len(item.patches)) == (
        f"EDITED #{ITEM}\n",
        f"UNCHANGED #{ITEM}\n",
        1,
    )
