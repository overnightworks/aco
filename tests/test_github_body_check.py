import json

import pytest

from aco import forge, github, github_body_check, github_graphql
from aco.github import GitHubForge
from aco.protocol import ClaimError


def _revision(
    text: str | None,
    *,
    editor: str | None = "ada",
    newer: bool = False,
    deleted: bool = False,
    edited_at: str | None = None,
) -> dict[str, object]:
    """One revision node as GitHub answers it; `newer` gives it the later of two times."""
    return {
        "diff": text,
        "editedAt": edited_at or ("2026-11-08T10:05:00Z" if newer else "2026-11-08T10:00:00Z"),
        "deletedAt": "2026-11-08T10:06:00Z" if deleted else None,
        "editor": None if editor is None else {"login": editor},
    }


def _revisions(*nodes: dict[str, object]) -> tuple[github_graphql.BodyRevision, ...]:
    """The nodes parsed as the adapter parses the history read."""
    return github_graphql.EDIT_HISTORY_READ.parse_node({"userContentEdits": {"nodes": list(nodes)}})


def _item_before_write(
    newest: dict[str, object] | None,
    *,
    typename: str = "Issue",
    body: str = "old",
    transferred_at: str | None = None,
) -> dict[str, object]:
    """The read before a write as GitHub answers it: the item's `body`, newest revision and
    last transfer when it is an issue."""
    if typename != "Issue":
        return {"__typename": typename}
    transfers = [] if transferred_at is None else [{"createdAt": transferred_at}]
    return {
        "__typename": typename,
        "body": body,
        "userContentEdits": {"nodes": [] if newest is None else [newest]},
        "timelineItems": {"nodes": transfers},
    }


class _GitHub:
    """A `gh` that answers the PATCH with `patch_answer` and the history read after it with
    `nodes`; either may be an error to raise instead. The read before the PATCH answers
    `before_write`: by default an issue whose body and newest revision are `old`."""

    def __init__(
        self,
        patch_answer: str | ClaimError,
        nodes: object,
        before_write: dict[str, object] | None = None,
    ) -> None:
        self.patch_answer = patch_answer
        self.nodes = nodes
        self.before_write = before_write or _item_before_write(_revision("old"))
        self.patches: list[tuple[list[str], bytes | None]] = []
        self.history_reads = 0

    def run(self, arguments: list[str], *, input_data: bytes | None = None) -> str:
        if "graphql" in arguments:
            if any("timelineItems" in argument for argument in arguments):
                return json.dumps({"n0": self.before_write})
            self.history_reads += 1
            if isinstance(self.nodes, ClaimError):
                raise self.nodes
            return json.dumps({"n0": {"userContentEdits": {"nodes": self.nodes}}})
        self.patches.append((arguments, input_data))
        if isinstance(self.patch_answer, ClaimError):
            raise self.patch_answer
        return self.patch_answer

    def write(self, body: str = "new", *, replacing: str = "old") -> None:
        repository = github.repository_id("octo/demo")
        GitHubForge(repository, run=self.run).update_item_body(79, body, replacing=replacing)


def _written(body: str | None = "new") -> str:
    return json.dumps({"body": body})


def _answered(gh: _GitHub, *, replacing: str = "old") -> str | None:
    """The sentence the write raises, or `None` when it passes."""
    try:
        gh.write(replacing=replacing)
    except forge.ForgeBodyWrittenError as answer:
        return str(answer)
    return None


_UNKNOWN_HISTORY = "GitHub returned a malformed batched edit history"


@pytest.mark.parametrize(
    ("nodes", "replacing", "sentence"),
    [
        pytest.param(
            [_revision("new", newer=True), _revision("old")], "old", None, id="written-cleanly"
        ),
        pytest.param(
            [_revision("new", newer=True), _revision("hand edit", editor="ghost")],
            "old",
            "#79 body written over a change by ghost at 2026-11-08T10:00:00Z aco had not read; "
            "that change is only in the edit history",
            id="written-over-a-change-is-kept",
        ),
        pytest.param(
            [_revision("hand edit", editor="ghost", newer=True), _revision("new")],
            "old",
            "#79 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z",
            id="overwritten-is-lost",
        ),
        pytest.param(
            [_revision("hand edit", editor=None, newer=True), _revision("new")],
            "old",
            "#79 body written, but overwritten in the meantime by an unknown editor "
            "at 2026-11-08T10:05:00Z",
            id="overwritten-by-an-unnamed-editor",
        ),
        pytest.param(
            [_revision("other", newer=True), _revision("hand edit")],
            "old",
            "#79 body written, not verified (the edit history does not show this write)",
            id="response-in-neither-revision",
        ),
        pytest.param(
            [_revision("new")],
            "old",
            "#79 body written, not verified (the edit history holds fewer than two revisions)",
            id="one-revision",
        ),
        pytest.param(
            [],
            "old",
            "#79 body written, not verified (the edit history holds fewer than two revisions)",
            id="no-revision",
        ),
        pytest.param(
            [_revision("new", newer=True), _revision("old", deleted=True)],
            "old",
            "#79 body written, not verified (a revision in the edit history was deleted)",
            id="deleted-revision",
        ),
        pytest.param(
            [_revision("new", newer=True, deleted=True), _revision("old")],
            "old",
            "#79 body written, not verified (a revision in the edit history was deleted)",
            id="deleted-newest-revision",
        ),
    ],
)
def test_the_judgement_says_what_the_newest_two_revisions_show_of_the_write(
    nodes: list[dict[str, object]], replacing: str, sentence: str | None
) -> None:
    """The compare is pure: it says what the history shows of this write, and nothing it
    cannot show."""
    judgement = github_body_check.judge_write(79, "new", replacing, _revisions(*nodes))

    assert (None if judgement is None else str(judgement)) == sentence


@pytest.mark.parametrize(
    ("patch_answer", "nodes", "sentence"),
    [
        pytest.param(
            _written(),
            [_revision("new", newer=True), _revision("old")],
            None,
            id="written-cleanly",
        ),
        pytest.param(
            _written(None),
            [_revision(None, newer=True), _revision("old")],
            None,
            id="null-body-reads-as-empty",
        ),
        pytest.param(
            _written(),
            [_revision("hand edit", editor="ghost", newer=True), _revision("new")],
            "#79 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z",
            id="overwritten",
        ),
        pytest.param(
            _written(),
            [_revision("new", edited_at="yesterday"), _revision("old")],
            f"#79 body written, not verified ({_UNKNOWN_HISTORY})",
            id="bad-edited-at",
        ),
        pytest.param(
            _written(),
            [_revision("new", edited_at="2026-99-99T99:99:99Z"), _revision("old")],
            f"#79 body written, not verified ({_UNKNOWN_HISTORY})",
            id="impossible-edited-at",
        ),
        pytest.param(
            _written(),
            forge.ForgeTransientError("timeout"),
            "#79 body written, not verified (timeout)",
            id="history-read-fails",
        ),
        pytest.param(
            _written(),
            ClaimError("gh is required for issue claims"),
            "#79 body written, not verified (gh is required for issue claims)",
            id="history-read-never-starts",
        ),
    ],
)
def test_the_adapter_answers_each_write_from_one_history_read_after_its_patch(
    patch_answer: str, nodes: object, sentence: str | None
) -> None:
    gh = _GitHub(patch_answer, nodes)

    answer = _answered(gh)

    assert (answer, len(gh.patches), gh.history_reads) == (sentence, 1, 1)


def test_a_history_failure_shows_foreign_text_as_one_bounded_printable_line() -> None:
    gh = _GitHub(_written(), ClaimError("first line\nsecond \x1b[2J" + "x" * 300))

    answer = _answered(gh)

    assert answer is not None
    assert "\n" not in answer
    assert "\x1b" not in answer
    assert answer.startswith("#79 body written, not verified (first line\\nsecond \\x1b[2J")
    assert answer.endswith("…)")
    assert len(answer) < 130


def test_a_failed_patch_is_not_followed_by_a_history_read() -> None:
    gh = _GitHub(forge.ForgePermissionDeniedError("HTTP 403"), [])
    write = gh.write

    with pytest.raises(forge.ForgePermissionDeniedError, match="HTTP 403"):
        write()

    assert gh.history_reads == 0


@pytest.mark.parametrize(
    ("patch_answer", "cause"),
    [
        pytest.param(
            json.dumps({"state": "open"}),
            "GitHub returned a malformed body write answer",
            id="no-body",
        ),
        pytest.param("not json", "GitHub returned invalid body write answer JSON", id="not-json"),
        pytest.param(
            json.dumps({"body": 5}),
            "GitHub returned a malformed body write answer",
            id="body-not-text",
        ),
    ],
)
def test_a_patch_answer_without_a_readable_body_is_not_verified_and_reads_no_history(
    patch_answer: str, cause: str
) -> None:
    gh = _GitHub(patch_answer, [_revision("new", newer=True), _revision("old")])

    answer = _answered(gh)

    assert (answer, gh.history_reads) == (f"#79 body written, not verified ({cause})", 0)


@pytest.mark.parametrize(
    "nodes",
    [
        pytest.param("not a list", id="nodes-not-a-list"),
        pytest.param([5, _revision("old")], id="revision-not-an-object"),
        pytest.param([{**_revision("new"), "diff": 5}, _revision("old")], id="text-not-a-string"),
        pytest.param(
            [{**_revision("new"), "editor": {"login": 5}}, _revision("old")], id="login-not-text"
        ),
        pytest.param([{**_revision("new"), "editedAt": None}, _revision("old")], id="no-time"),
    ],
)
def test_a_malformed_edit_history_is_not_verified(nodes: object) -> None:
    gh = _GitHub(_written(), nodes)

    answer = _answered(gh)

    assert answer == (
        "#79 body written, not verified (GitHub returned a malformed batched edit history)"
    )


@pytest.mark.parametrize(
    ("nodes", "sentence"),
    [
        pytest.param(
            [_revision("hand edit", editor="ghost", newer=True), _revision("new")],
            "#79 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z",
            id="overwritten-is-lost",
        ),
        pytest.param(
            [],
            "#79 body written, not verified (the edit history holds fewer than two revisions)",
            id="no-revision",
        ),
    ],
)
def test_the_judgement_of_a_write_over_an_item_whose_newest_revision_was_deleted(
    nodes: list[dict[str, object]], sentence: str
) -> None:
    """Spec: OUT-10 -- with no earlier body to compare, the write is judged by its own
    revisions alone: one someone overwrote is reported lost, an empty history is not verified."""
    judgement = github_body_check.judge_write(79, "new", None, _revisions(*nodes))

    assert (None if judgement is None else str(judgement)) == sentence


@pytest.mark.parametrize(
    ("nodes", "sentence"),
    [
        pytest.param([_revision("new", newer=True), _revision("old")], None, id="written-cleanly"),
        pytest.param(
            [_revision("new", newer=True), _revision("hand edit", editor="ghost")],
            "#79 body written over a change by ghost at 2026-11-08T10:00:00Z aco had not read; "
            "that change is only in the edit history",
            id="written-over-a-change-is-kept",
        ),
    ],
)
def test_a_pull_request_body_is_written_whatever_its_newest_revision_and_checked_after(
    nodes: list[dict[str, object]], sentence: str | None
) -> None:
    """Spec: OUT-10 -- no read before the write refuses a pull request body, whose live body
    differs from its newest revision; the check after the write is today's."""
    gh = _GitHub(_written(), nodes, _item_before_write(None, typename="PullRequest"))

    answer = _answered(gh)

    assert (answer, len(gh.patches)) == (sentence, 1)


def test_an_issue_changed_since_aco_read_it_with_no_revision_is_not_written() -> None:
    """The refusal names no editor when the item has no revision to take one from."""
    gh = _GitHub(_written(), [], _item_before_write(None, body="changed by hand"))

    with pytest.raises(forge.ForgeBodyChangedError) as refused:
        gh.write()

    assert (str(refused.value), gh.patches) == (
        "#79 body not written: changed by an unknown editor at an unknown time after aco read it; "
        "read it again and repeat the change",
        [],
    )


@pytest.mark.parametrize(
    "before_write",
    [
        pytest.param({"__typename": "Issue", "body": 5}, id="body-not-text"),
        pytest.param({"__typename": "Discussion", "body": "old"}, id="neither-issue-nor-pr"),
        pytest.param(
            {**_item_before_write(None), "timelineItems": {"nodes": "none"}},
            id="transfers-not-a-list",
        ),
        pytest.param(
            {**_item_before_write(None), "timelineItems": {"nodes": [{"createdAt": 5}]}},
            id="transfer-time-not-text",
        ),
        pytest.param(
            {**_item_before_write(None), "timelineItems": {"nodes": [{"createdAt": "soon"}]}},
            id="transfer-time-not-an-instant",
        ),
    ],
)
def test_a_malformed_read_before_the_write_writes_nothing(before_write: dict[str, object]) -> None:
    gh = _GitHub(_written(), [], before_write)

    with pytest.raises(forge.ForgeBodyUnreadError, match="malformed batched item body"):
        gh.write()

    assert gh.patches == []
