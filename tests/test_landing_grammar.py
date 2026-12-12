"""The pull request classification grammar, slice titles and landing rows."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY

from aco import forge_records, landing_grammar, protocol, trunk_history
from aco.body import Storage
from aco.landing_grammar import ClassificationDefect, NoItemClassification, NoItemKind


def test_landing_rows_credits_the_earliest_merged_pull_request_regardless_of_listing_order() -> (
    None
):
    """Two merged pull requests both plainly
    close the same item -- the one that actually landed it first (the
    earlier `merged_at`) must win the row every time, never whichever the
    adapter happens to list first."""
    earlier = forge_records.PullRequest(
        201, "First fix", "Closes #90.", "branch-a", merged_at="2026-08-10T00:00:00Z"
    )
    later = forge_records.PullRequest(
        202, "Follow-up fix", "Closes #90.", "branch-b", merged_at="2026-08-15T00:00:00Z"
    )

    listed_late_first = landing_grammar.landing_rows(
        (), (later, earlier), REPOSITORY, Storage.GITHUB
    )
    listed_early_first = landing_grammar.landing_rows(
        (), (earlier, later), REPOSITORY, Storage.GITHUB
    )

    assert listed_late_first == listed_early_first
    (row,) = listed_late_first
    assert row.evidence == landing_grammar.PullRequestLandingEvidence(201)


def test_landing_rows_orders_equal_timestamp_rows_by_item_number() -> None:
    """Two items landed by the same trunk
    commit share one `committed_at` -- with no tie-break, their row order
    would depend on the trunk walk's own dict iteration. The lower item
    number sorts first among equal timestamps."""
    landed_at = datetime(2026, 8, 29, tzinfo=UTC)
    higher = landing_grammar.TrunkLandingItem(82, "b" * 40, landed_at)
    lower = landing_grammar.TrunkLandingItem(81, "a" * 40, landed_at)

    rows = landing_grammar.landing_rows((higher, lower), (), REPOSITORY, Storage.GITHUB)

    assert tuple(row.item for row in rows) == (81, 82)


@pytest.mark.parametrize(
    ("body", "closed"),
    [
        pytest.param("Closes #72", (72,), id="keyword-space-reference"),
        pytest.param("Fixes: #72", (72,), id="colon-then-space"),
        pytest.param("resolved  #72.", (72,), id="sentence-punctuation-ends-it"),
        pytest.param(f"Closes {REPOSITORY}#72, then rest", (72,), id="qualified-reference"),
        pytest.param("Closes#72", (), id="no-space-after-the-keyword"),
        pytest.param("Closes:#72", (), id="colon-without-space"),
        pytest.param("Closes\n#72", (), id="reference-on-the-next-line"),
        pytest.param("Closes #72suffix", (), id="reference-runs-into-a-word"),
        pytest.param("Lands #72", (), id="keyword-github-never-closes-on"),
    ],
)
def test_a_closing_reference_follows_githubs_own_syntax(body: str, closed: tuple[int, ...]) -> None:
    assert landing_grammar.closing_references(body, REPOSITORY) == frozenset(
        forge_records.IssueReference(REPOSITORY, number) for number in closed
    )


def test_a_non_ascii_digit_in_a_hash_reference_is_not_an_issue_number() -> None:
    """Spec: LAND-78."""
    qualified = landing_grammar.closing_references(f"Closes {REPOSITORY}#٣", REPOSITORY)
    work_item = landing_grammar.parse_pull_request_classification("Work-Item: #٣", REPOSITORY)
    assert qualified == frozenset()
    assert isinstance(work_item, ClassificationDefect)


def test_an_issue_number_past_the_int_digit_limit_is_no_issue_number() -> None:
    """Spec: LAND-78."""
    number = "1" * 4301
    line = f"Work-Item: #{number}"
    assert landing_grammar.closing_references(f"Closes #{number}", REPOSITORY) == frozenset()
    assert isinstance(
        landing_grammar.parse_pull_request_classification(line, REPOSITORY), ClassificationDefect
    )
    assert landing_grammar.classification_line_state(
        line, NoItemKind.DEPS, REPOSITORY
    ) == landing_grammar.OtherClassificationLine(line)


@pytest.mark.parametrize(
    ("digits", "is_reference"),
    [
        pytest.param(protocol.MAXIMUM_ISSUE_NUMBER_DIGITS, True, id="at-the-bound"),
        pytest.param(protocol.MAXIMUM_ISSUE_NUMBER_DIGITS + 1, False, id="one-past-the-bound"),
        pytest.param(4301, False, id="past-the-int-digit-limit"),
    ],
)
def test_a_number_past_the_digit_bound_is_no_slice_title_number_on_either_side(
    digits: int, is_reference: bool
) -> None:
    """Spec: LAND-78."""
    number = "7" * digits
    parent_side = (4, int(number)) if is_reference else None
    slice_side = (int(number), 5) if is_reference else None
    assert landing_grammar.slice_title_match(f"Title (#{number} Scheibe 4)") == parent_side
    assert landing_grammar.slice_title_match(f"Scheibe 4 von #{number}") == parent_side
    assert landing_grammar.slice_title_match(f"Title (#5 Scheibe {number})") == slice_side
    assert landing_grammar.slice_title_match(f"Scheibe {number} von #5") == slice_side


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(
            "#" + "7" * (protocol.MAXIMUM_ISSUE_NUMBER_DIGITS + 1), id="one-past-the-bound"
        ),
        pytest.param("#" + "7" * 4301, id="past-the-int-digit-limit"),
        pytest.param("#²", id="superscript-digit"),
        pytest.param("#٣", id="non-ascii-digit"),
    ],
)
def test_a_trunk_trailer_past_the_digit_bound_is_a_classification_defect(value: str) -> None:
    """Spec: LAND-78."""
    assert isinstance(
        landing_grammar.trunk_commit_classification((value,), ()), ClassificationDefect
    )


def test_trunk_commit_classification_reads_a_single_work_item_trailer() -> None:
    classification = landing_grammar.trunk_commit_classification(("#10",), ())
    assert classification == landing_grammar.TrunkWorkItemClassification((10,))


def test_trunk_commit_classification_lands_every_item_a_repeated_trailer_names() -> None:
    """LAND-02: A trailer block that repeats `Work-Item:` lands every
    item it names, unlike a pull request body's single-item rule."""
    classification = landing_grammar.trunk_commit_classification(("#10", "#11"), ())
    assert classification == landing_grammar.TrunkWorkItemClassification((10, 11))


@pytest.mark.parametrize("kind", ["docs", "fix", "deps"])
def test_trunk_commit_classification_reads_a_no_item_trailer(kind: str) -> None:
    classification = landing_grammar.trunk_commit_classification((), (kind,))
    assert isinstance(classification, NoItemClassification)
    assert classification.kind.value == kind


@pytest.mark.parametrize(
    ("work_item_values", "no_item_values"),
    [
        pytest.param((), (), id="neither-trailer"),
        pytest.param((), ("not-a-kind",), id="unrecognized-no-item-kind"),
    ],
)
def test_trunk_commit_classification_is_none_without_a_recognized_trailer(
    work_item_values: tuple[str, ...], no_item_values: tuple[str, ...]
) -> None:
    assert landing_grammar.trunk_commit_classification(work_item_values, no_item_values) is None


@pytest.mark.parametrize(
    "work_item_values",
    [("fix/x",), ("#10", "fix/x"), ("fix/x", "#10")],
)
def test_trunk_commit_classification_reports_a_malformed_work_item_as_a_defect(
    work_item_values: tuple[str, ...],
) -> None:
    assert landing_grammar.trunk_commit_classification(
        work_item_values, ()
    ) == ClassificationDefect(
        "carries `Work-Item: fix/x`; a trunk trailer names #n, aco-xxxxxx, or the bare number n"
    )


@pytest.mark.parametrize("malformed_first", [True, False])
def test_trunk_log_classifies_valid_neighbors_of_a_malformed_work_item(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, malformed_first: bool
) -> None:
    malformed_record = "bad-sha\x002026-09-20T10:00:00+00:00\x00fix/x\x00\x00\x00"
    valid_record = "good-sha\x002026-09-20T11:00:00+00:00\x00#10\naco-00000b\x00\x00\x00"
    records = (
        (malformed_record, valid_record) if malformed_first else (valid_record, malformed_record)
    )
    monkeypatch.setattr(trunk_history, "git_output", lambda _arguments, **_kwargs: "".join(records))

    walked = trunk_history.trunk_landings("refs/remotes/origin/main", 2, directory=tmp_path)
    landings = {landing.sha: landing.classification for landing in walked}

    assert isinstance(landings["bad-sha"], ClassificationDefect)
    assert landings["good-sha"] == landing_grammar.TrunkWorkItemClassification((10, 11))


@pytest.mark.parametrize(
    ("work_item_values", "no_item_values"),
    [
        pytest.param(("#10",), ("docs",), id="work-item-and-no-item"),
        pytest.param((), ("docs", "fix"), id="more-than-one-no-item"),
    ],
)
def test_trunk_commit_classification_refuses_a_contradictory_trailer_block(
    work_item_values: tuple[str, ...], no_item_values: tuple[str, ...]
) -> None:
    """A block naming both `Work-Item:` and
    `No-Item:`, or repeating `No-Item:`, refuses with a typed
    `ClassificationDefect` -- the same contradiction `check <pr>` already
    refuses for a pull request body -- rather than letting `Work-Item:` win
    by ordering."""
    defect = landing_grammar.trunk_commit_classification(work_item_values, no_item_values)
    assert isinstance(defect, ClassificationDefect)


@pytest.mark.parametrize(
    ("pull_request_body", "live_line", "appended", "reads_as"),
    [
        pytest.param("", None, "No-Item: deps", NoItemClassification(NoItemKind.DEPS), id="B1"),
        pytest.param(
            "Bump x",
            None,
            "\n\nNo-Item: deps",
            NoItemClassification(NoItemKind.DEPS),
            id="B2",
        ),
        pytest.param(
            "Bump x\n",
            None,
            "\nNo-Item: deps",
            NoItemClassification(NoItemKind.DEPS),
            id="B3",
        ),
        pytest.param(
            "Bump x\n\n",
            None,
            "No-Item: deps",
            NoItemClassification(NoItemKind.DEPS),
            id="B4",
        ),
        pytest.param(
            "Bump x\r\n",
            None,
            "\nNo-Item: deps",
            NoItemClassification(NoItemKind.DEPS),
            id="B5-crlf",
        ),
        pytest.param(
            "```\nNo-Item: deps\n```",
            None,
            "\n\nNo-Item: deps",
            NoItemClassification(NoItemKind.DEPS),
            id="B6-fenced",
        ),
        pytest.param(
            "```\nfoo",
            None,
            "\n\nNo-Item: deps",
            ClassificationDefect("carries no `Work-Item:` or `No-Item:` line"),
            id="B7-unclosed-fence",
        ),
        pytest.param(
            f"Bump x\n\nNo-Item: dep{chr(0x202E)}s",
            "No-Item: dep\\u202es",
            "\n\nNo-Item: deps",
            ClassificationDefect("carries 2 classification lines; exactly one is required"),
            id="B15-display-control",
        ),
        pytest.param(
            "Work-Item: #5\nNo-Item: fix",
            "Work-Item: #5",
            "\n\nNo-Item: deps",
            ClassificationDefect("carries 3 classification lines; exactly one is required"),
            id="first-of-two",
        ),
    ],
)
def test_live_classification_line_and_composition_read_the_whole_body(
    pull_request_body: str,
    live_line: str | None,
    appended: str,
    reads_as: landing_grammar.Classification | ClassificationDefect,
) -> None:
    """Spec: ADOPT-05, ADOPT-11, ADOPT-12 -- first live line escaped, body kept."""
    composed = landing_grammar.body_with_classification(pull_request_body, NoItemKind.DEPS)

    assert landing_grammar.live_classification_line(pull_request_body) == live_line
    assert composed == pull_request_body + appended
    assert landing_grammar.parse_pull_request_classification(composed, REPOSITORY) == reads_as


@pytest.mark.parametrize(
    ("pull_request_body", "expected_state"),
    [
        pytest.param(
            "Bump x\n\nNo-Item: fix",
            lambda: landing_grammar.OtherClassificationLine("No-Item: fix"),
            id="B8-another-kind",
        ),
        pytest.param(
            "Work-Item: #5",
            lambda: landing_grammar.OtherClassificationLine("Work-Item: #5"),
            id="B9-a-work-item",
        ),
        pytest.param(
            "No-Item: chore",
            lambda: landing_grammar.OtherClassificationLine("No-Item: chore"),
            id="B10-an-unknown-kind",
        ),
        pytest.param(
            "Bump x\n\nNo-Item: deps", lambda: landing_grammar.ClassificationLine.PRESENT, id="B11"
        ),
        pytest.param(
            "no-item: DEPS", lambda: landing_grammar.ClassificationLine.PRESENT, id="B12-case"
        ),
        pytest.param(
            "No-Item: deps\nWork-Item: #5",
            lambda: landing_grammar.MalformedClassificationLines(
                ClassificationDefect("carries 2 classification lines; exactly one is required")
            ),
            id="B14-two-lines",
        ),
    ],
)
def test_classification_line_state_tells_the_line_a_rerun_may_keep(
    pull_request_body: str, expected_state: Callable[[], landing_grammar.ClassificationLineState]
) -> None:
    """Spec: ADOPT-05, ADOPT-26, ADOPT-30 -- the one live line is the kind's own (kept), another
    line (refused), or more than one (the parser's defect, refused)."""
    state = landing_grammar.classification_line_state(
        pull_request_body, NoItemKind.DEPS, REPOSITORY
    )

    assert state == expected_state()


@pytest.mark.parametrize(
    ("classification", "expected"),
    [
        pytest.param(
            landing_grammar.WorkItemClassification(forge_records.IssueReference(REPOSITORY, 72)),
            "Work-Item: #72",
            id="work-item",
        ),
        pytest.param(NoItemClassification(NoItemKind.DOCS), "No-Item: docs", id="no-item"),
    ],
)
def test_land_trunk_trailer_renders_the_trunk_grammar_for_both_classifications(
    classification: landing_grammar.Classification,
    expected: str,
) -> None:
    """Spec: LANDCMD-13. Trunk trailers use local issue references or the no-item kind."""
    observed = landing_grammar.land_trunk_trailer(classification)
    assert observed == expected
