"""The pull request classification grammar, declared merges, slice titles and landing rows."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from . import forge_records, items, protocol
from .body import Storage
from .body_fence import walk_fences
from .forge_records import IssueReference, PullRequest

# The number is bounded so `int()` of a match can never meet Python's digit
# limit: a longer one is no reference, whether a pattern below or
# `items.parse_item_reference` reads it. The lookahead keeps an in-bound prefix of a
# longer number from matching.
ISSUE_NUMBER = rf"[1-9]\d{{0,{protocol.MAXIMUM_ISSUE_NUMBER_DIGITS - 1}}}(?!\d)"
REFERENCE_PATTERN = re.compile(rf"(?<!\w)#({ISSUE_NUMBER})", re.ASCII)
# One issue named the way GitHub names it across repositories: `OWNER/REPO#n`,
# or `#n` for the repository the text itself lives in. Every typed line below
# embeds this one grammar, so a shorthand and its qualified spelling always
# parse to the same reference.
QUALIFIED_REFERENCE = (
    rf"(?:(?P<repository>{protocol.REPOSITORY_PATTERN.pattern}))?"
    rf"#(?P<number>{ISSUE_NUMBER})"
)
# GitHub links a keyword to a reference only on one line, separated by
# horizontal space and ending at the reference: `Closes#7`, a keyword whose
# reference sits on the next line, and `#7suffix` all leave the issue open, so
# reading them as a closure would report a landing GitHub never performs.
KEYWORD_SEPARATOR = r"[ \t]*:?[ \t]+"
REFERENCE_BOUNDARY = r"(?![A-Za-z0-9_])"
# The keywords GitHub itself closes an issue on when a pull request merges.
# Nothing else retires an item, so this is what a landing's typed closing
# reference is checked against.
CLOSING_KEYWORDS = r"close(?:s|d)?|fix(?:es|ed)?|resolve(?:s|d)?"
CLOSING_REFERENCE_PATTERN = re.compile(
    rf"(?im)\b(?:{CLOSING_KEYWORDS}){KEYWORD_SEPARATOR}"
    rf"{QUALIFIED_REFERENCE}{REFERENCE_BOUNDARY}",
    re.ASCII,
)
# The board's stage heuristic also believes a pull request that says it landed
# or implemented an issue. GitHub closes on neither word, so this wider set
# answers "which issue did this pull request work on", never "which issue does
# it retire".
LANDING_CLAIM_PATTERN = re.compile(
    rf"(?im)\b(?:{CLOSING_KEYWORDS}|land(?:s|ed)?|implement(?:s|ed)?)"
    rf"{KEYWORD_SEPARATOR}{QUALIFIED_REFERENCE}{REFERENCE_BOUNDARY}",
    re.ASCII,
)
WORK_ITEM_KIND = "work-item"
CLASSIFICATION_LINE_PATTERN = re.compile(r"(?im)^(?P<kind>Work-Item|No-Item):(?P<value>[^\r\n]*)$")
WORK_ITEM_VALUE_PATTERN = re.compile(QUALIFIED_REFERENCE, re.ASCII)
# A slice's pull request must never close its still-open epic — that would
# retire the epic before its remaining slices exist. This repository's
# established substitute is a whole line opening with one of these markers
# (for example "Part of #79.", "Refs #956 and #80", "Refs #<n> ..."). Anchoring
# to the start of the line keeps a casual mid-paragraph mention — "as noted in
# #79's plan" — from counting; only a dedicated reference line does. This is
# still a syntactic marker, not a validated relation: GitHub has no structured
# field for a non-closing PR-to-issue link, and this repository's own children
# use it inconsistently (see `touched_without_closing`'s docstring for the
# named residual and the corroboration this module still requires).
TOUCHES_WITHOUT_CLOSING_LINE_PATTERN = re.compile(
    r"(?im)^(?:Refs?|References?|Part of|Teil von)\b[:\s].*$"
)
# The three slice-title forms: a parenthetical after the real title
# (`(#962 Scheibe 4)`, `(#962 slice 4)`) or a leading German phrase
# (`Scheibe 4 von #962`).
_SLICE_TITLE_PARENTHETICAL_PATTERN = re.compile(
    rf"\(#(?P<parent>{ISSUE_NUMBER})[ \t]+(?:Scheibe|slice)[ \t]+(?P<slice>{ISSUE_NUMBER})\)",
    re.IGNORECASE | re.ASCII,
)
_SLICE_TITLE_VON_PATTERN = re.compile(
    rf"Scheibe[ \t]+(?P<slice>{ISSUE_NUMBER})[ \t]+von[ \t]+#(?P<parent>{ISSUE_NUMBER})",
    re.IGNORECASE | re.ASCII,
)


class NoItemKind(StrEnum):
    DOCS = "docs"
    FIX = "fix"
    DEPS = "deps"


NO_ITEM_KINDS_TEXT = ", ".join(tuple(NoItemKind)[:-1]) + ", or " + tuple(NoItemKind)[-1]
NO_ITEM_KINDS_TRAILER = "|".join(NoItemKind)


@dataclass(frozen=True)
class WorkItemClassification:
    item: IssueReference

    def __str__(self) -> str:
        return f"Work-Item: {self.item}"


@dataclass(frozen=True)
class NoItemClassification:
    kind: NoItemKind

    def __str__(self) -> str:
        return f"No-Item: {self.kind.value}"


Classification = WorkItemClassification | NoItemClassification


@dataclass(frozen=True)
class TrunkWorkItemClassification:
    """The work items one trunk commit's trailer block names as landed.
    A trailer block may repeat `Work-Item:`; every named item
    is landed by that commit -- unlike a pull request body, which
    `parse_pull_request_classification` refuses past a single `Work-Item:`
    line, a commit's trailer block is already-landed history, not a
    contract this repository is still enforcing."""

    numbers: tuple[int, ...]


TrunkClassification = TrunkWorkItemClassification | NoItemClassification


def land_trunk_trailer(classification: Classification) -> str:
    """`classification` rendered as a trunk commit's own trailer grammar
    (`trunk_commit_classification`'s counterpart), never the pull
    request body's qualified `owner/repo#n` form `WorkItemClassification.__str__`
    prints: a git trailer is always local to the repository whose history
    it lands on (see `items.parse_item_reference`'s own
    docstring)."""
    if isinstance(classification, WorkItemClassification):
        return f"Work-Item: #{classification.item.number}"
    return f"No-Item: {classification.kind.value}"


# Git's own blank line (`is_blank_line`): whitespace only. One run of them
# separates two paragraphs, captured so a kept paragraph keeps its own.
_BLANK_LINE_RUN = re.compile(r"(\n(?:[ \t]*\n)+)")


def _without_classification_lines(paragraph: str) -> str:
    return "\n".join(
        line for line in paragraph.split("\n") if not CLASSIFICATION_LINE_PATTERN.fullmatch(line)
    )


def _narrower_separator(dropped: str | None, following: str) -> str:
    """The fewer-line of the two separators around a dropped paragraph,
    `following` on a tie; `following` alone when nothing was dropped."""
    if dropped is None:
        return following
    return min(following, dropped, key=lambda separator: separator.count("\n"))


def body_without_classification(body: str) -> str:
    """`body` with its classification line removed; a paragraph the removal
    leaves blank goes, and its neighbours keep the narrower of the two
    separators around it, so no blank-line run stays where it stood."""
    pieces = _BLANK_LINE_RUN.split(body.replace("\r\n", "\n"))
    composed = ""
    dropped_separator: str | None = None
    for separator, paragraph in zip(["", *pieces[1::2]], pieces[0::2], strict=True):
        remaining = _without_classification_lines(paragraph)
        if not remaining.strip():
            dropped_separator = _narrower_separator(dropped_separator, separator)
            continue
        if composed:
            composed += _narrower_separator(dropped_separator, separator)
        composed += remaining
        dropped_separator = None
    return composed.strip()


def trunk_commit_classification(
    work_item_values: tuple[str, ...], no_item_values: tuple[str, ...]
) -> TrunkClassification | ClassificationDefect | None:
    """A trunk commit's classification from its own trailer block alone:
    `work_item_values`/`no_item_values` are read through git's
    own trailer parsing (`%(trailers:key=...,valueonly)`), so a `Work-Item:`
    or `No-Item:` line elsewhere in the body -- prose, not a trailer --
    never reaches here. `None` means the commit's trailer block named
    neither: most trunk commits are not a dispatched slice's landing, and
    that is not a defect worth surfacing the way an in-flight pull request's
    malformed classification is.

    A block naming both `Work-Item:` and `No-Item:`, or repeating
    `No-Item:`, is contradictory rather than merely absent -- `check <pr>`
    already refuses the equivalent shape in a pull request body
    (`_single_classification_match`) -- so it refuses with a typed
    `ClassificationDefect` instead of letting `Work-Item:` win by ordering.
    A malformed `Work-Item:` value also
    returns a defect: that commit lands no items, while the rest of the
    trunk history remains readable."""
    if work_item_values and no_item_values:
        return ClassificationDefect(
            "carries both `Work-Item:` and `No-Item:` trailers; a landed commit is one or the other"
        )
    if len(no_item_values) > 1:
        return ClassificationDefect("carries more than one `No-Item:` trailer")
    if work_item_values:
        numbers: list[int] = []
        for value in work_item_values:
            try:
                numbers.append(items.parse_item_reference(value))
            except protocol.ClaimUnavailableError:
                return ClassificationDefect(
                    f"carries `Work-Item: {value}`; "
                    "a trunk trailer names #n, aco-xxxxxx, or the bare number n"
                )
        return TrunkWorkItemClassification(tuple(numbers))
    if len(no_item_values) == 1 and no_item_values[0].lower() in {
        kind.value for kind in NoItemKind
    }:
        return NoItemClassification(NoItemKind(no_item_values[0].lower()))
    return None


@dataclass(frozen=True)
class ClassificationDefect:
    """Why a pull request's classification is not one this repository accepts."""

    message: str


@dataclass(frozen=True)
class TrunkLandingItem:
    """One item a trunk commit's own trailer names as landed:
    `sha`/`committed_at` identify that commit. Read once by the caller from
    `trunk_history.trunk_landings` (a layer this module may never import) and
    handed in as plain data -- one entry per named item, since a trailer
    block may repeat `Work-Item:` (`TrunkWorkItemClassification`). The one
    source `landing_rows` below drives the board's Landungen view from,
    under both storages."""

    item: int
    sha: str
    committed_at: datetime


@dataclass(frozen=True)
class TrunkLandingEvidence:
    """A `LandingRow`'s primary evidence: the trailer-carrying
    trunk commit that named its item landed, read straight from local git
    history under both storages."""

    sha: str


@dataclass(frozen=True)
class PullRequestLandingEvidence:
    """A `LandingRow`'s `github`-only supplementary evidence:
    the merged pull request that plainly closed, declared, or landed its
    item (LAND-41's closing/landing keywords; never a bare `Refs`/`Part of`
    touch, LAND-45), used only when no trunk commit's own trailer names
    that item at all -- an older squash landing whose commit message
    carries no trailer."""

    number: int


LandingEvidence = TrunkLandingEvidence | PullRequestLandingEvidence


@dataclass(frozen=True)
class LandingRow:
    """One row of the board's Landungen view: `item` landed at
    `committed_at`, evidenced by `evidence`. This is the one projection
    `board --json` reads, so no two readers ever disagree about what landed
    and when -- independent of whether `item` is still open, unlike
    `Stage.CODE_LANDED`."""

    item: int
    committed_at: datetime
    evidence: LandingEvidence


def _live_text(body: str) -> str:
    """The body's non-fenced lines, joined back in order -- what GitHub
    renders as running text, and the only text this module reads a marker
    (a classification line, a `Refs #n` trailer) out of. An item body fences
    its example, and it must never itself read as live; `body_fence` owns
    what counts as a fence, including the 4-space-indented code block it does
    not model (a marker written there is read as live, visible on
    `board`/`next` and correctable by fencing it properly)."""
    return "\n".join(text for _index, text in walk_fences(body).outside_lines)


def _issue_reference(match: re.Match[str], repository: str) -> IssueReference:
    return IssueReference(match.group("repository") or repository, int(match.group("number")))


def _references_matching(
    pattern: re.Pattern[str], text: str, repository: str
) -> frozenset[IssueReference]:
    """Routed through `_live_text` for the same reason every other marker in
    this module is: a fenced example of the closing-keyword convention
    ("Fixes #64" inside a code block, say) must document the syntax without
    silently closing #64.
    """
    return frozenset(
        _issue_reference(match, repository) for match in pattern.finditer(_live_text(text))
    )


def closing_references(text: str, repository: str) -> frozenset[IssueReference]:
    """Every issue merging this text closes, by GitHub's own keywords."""
    return _references_matching(CLOSING_REFERENCE_PATTERN, text, repository)


def _single_classification_match(
    matches: tuple[re.Match[str], ...],
) -> re.Match[str] | ClassificationDefect:
    """The one classification line a body must carry, or why it doesn't have one."""
    if len(matches) == 0:
        return ClassificationDefect("carries no `Work-Item:` or `No-Item:` line")
    work_items = tuple(match for match in matches if match.group("kind").lower() == WORK_ITEM_KIND)
    if len(work_items) > 1:
        named = " and ".join(match.group("value").strip(" \t") for match in work_items[:2])
        return ClassificationDefect(f"names two work items, {named}; split it")
    if len(matches) > 1:
        return ClassificationDefect(
            f"carries {len(matches)} classification lines; exactly one is required"
        )
    return matches[0]


def _work_item_classification(value: str, repository: str) -> Classification | ClassificationDefect:
    reference = WORK_ITEM_VALUE_PATTERN.fullmatch(value)
    if reference is None:
        return ClassificationDefect(
            f"carries `Work-Item: {value}`; a work item reads OWNER/REPO#n or #n"
        )
    return WorkItemClassification(_issue_reference(reference, repository))


def _no_item_classification(value: str) -> Classification | ClassificationDefect:
    if value.lower() not in {kind.value for kind in NoItemKind}:
        return ClassificationDefect(
            f"carries `No-Item: {value}`; an issue-less pull request is {NO_ITEM_KINDS_TEXT}"
        )
    return NoItemClassification(NoItemKind(value.lower()))


def _selected_classification(
    selected: re.Match[str], repository: str
) -> Classification | ClassificationDefect:
    value = selected.group("value").strip(" \t")
    if selected.group("kind").lower() == WORK_ITEM_KIND:
        return _work_item_classification(value, repository)
    return _no_item_classification(value)


def parse_pull_request_classification(
    body: str, repository: str
) -> Classification | ClassificationDefect:
    """The one `Work-Item:`/`No-Item:` line a pull request body must carry.

    A pull request either lands one work item and closes it, or declares
    itself issue-less documentation, a fix, or a dependency update. Nothing else
    in a body names an item: a dispatched slice is its own item, and its pull
    request closes it.
    """
    matches = tuple(CLASSIFICATION_LINE_PATTERN.finditer(_live_text(body)))
    selected = _single_classification_match(matches)
    if isinstance(selected, ClassificationDefect):
        return selected
    return _selected_classification(selected, repository)


def live_classification_line(body: str) -> str | None:
    """The first live `Work-Item:`/`No-Item:` line of `body`, valid or not,
    as a terminal may show it (a fenced example is no line), or `None`."""
    first = CLASSIFICATION_LINE_PATTERN.search(_live_text(body))
    return None if first is None else protocol.terminal_text(first.group(0))


def pull_request_declaration(number: int, author: str, classification: Classification) -> str:
    """The sentence `check` and `start --pr` print for a pull request that declares
    its classification (LAND-05, LAND-72)."""
    return f"PR #{number} by {author} declares {classification}"


class ClassificationLine(StrEnum):
    ABSENT = "absent"
    PRESENT = "present"


@dataclass(frozen=True)
class OtherClassificationLine:
    """The one live line is not the kind's own `No-Item:` line."""

    line: str


@dataclass(frozen=True)
class MalformedClassificationLines:
    """More than one live line: why the parser refuses the body."""

    defect: ClassificationDefect


ClassificationLineState = (
    ClassificationLine | OtherClassificationLine | MalformedClassificationLines
)


def classification_line_state(
    body: str, kind: NoItemKind, repository: str
) -> ClassificationLineState:
    """What an adoption finds of its own line in `body`: none, the kind's own
    `No-Item: <kind>` (as `parse_pull_request_classification` reads it), another
    single line as a terminal may show it, or the parser's defect for a body
    with several."""
    matches = tuple(CLASSIFICATION_LINE_PATTERN.finditer(_live_text(body)))
    if not matches:
        return ClassificationLine.ABSENT
    selected = _single_classification_match(matches)
    if isinstance(selected, ClassificationDefect):
        return MalformedClassificationLines(selected)
    classification = _selected_classification(selected, repository)
    if isinstance(classification, NoItemClassification) and classification.kind is kind:
        return ClassificationLine.PRESENT
    return OtherClassificationLine(protocol.terminal_text(selected.group(0)))


def body_with_classification(body: str, kind: NoItemKind) -> str:
    """`body` byte for byte, then the blank line that sets the
    classification apart (only what `body`'s own end lacks of it), then
    `No-Item: <kind>` -- the body an adoption would write."""
    classification = f"No-Item: {kind}"
    if not body:
        return classification
    missing_line_feeds = max(0, 2 - (len(body) - len(body.rstrip("\n"))))
    separator = "\n" * missing_line_feeds
    return f"{body}{separator}{classification}"


def declared_work_item_merges(
    pull_requests: tuple[PullRequest, ...], repository: str
) -> dict[int, datetime | None]:
    """The issues of `repository` that these pull requests declare as their work
    item, each with the latest merge of a declaring pull request; `None` when one
    of them carries no merge time."""
    merges: dict[int, datetime | None] = {}
    for pull_request in pull_requests:
        classification = parse_pull_request_classification(pull_request.body, repository)
        if not (
            isinstance(classification, WorkItemClassification)
            and classification.item.repository == repository
        ):
            continue
        number = classification.item.number
        merged = (
            None
            if pull_request.merged_at is None
            else forge_records.board_timestamp(pull_request.merged_at)
        )
        earlier = merges.get(number, merged)
        merges[number] = None if earlier is None or merged is None else max(earlier, merged)
    return merges


def slice_title_match(title: str) -> tuple[int, int] | None:
    """`(slice number, parent issue)` when `title` looks like a dispatched slice.

    Matches the three forms: `(#<n> Scheibe <k>)`, `(#<n> slice
    <k>)`, and `Scheibe <k> von #<n>`. A title carrying none of them returns
    None — the heuristic simply has nothing to check.
    """
    match = _SLICE_TITLE_PARENTHETICAL_PATTERN.search(title) or _SLICE_TITLE_VON_PATTERN.search(
        title
    )
    if match is None:
        return None
    return int(match.group("slice")), int(match.group("parent"))


def _references(text: str) -> frozenset[int]:
    return frozenset(int(number) for number in REFERENCE_PATTERN.findall(text))


def associated_issues(pull_requests: tuple[PullRequest, ...], repository: str) -> frozenset[int]:
    """Issues of `repository` that these pull requests close or claim to land."""
    return frozenset(
        reference.number
        for pull_request in pull_requests
        for reference in _references_matching(
            LANDING_CLAIM_PATTERN, f"{pull_request.title}\n{pull_request.body}", repository
        )
        if reference.repository == repository
    )


def touched_without_closing(pull_requests: tuple[PullRequest, ...]) -> frozenset[int]:
    """Issues a pull request advances without closing — an epic's slices, typically.

    The coordination contract requires a slice to become its own item at
    dispatch, so an epic's work lands through its children's pull requests,
    which deliberately avoid a closing keyword against the epic itself (see
    `TOUCHES_WITHOUT_CLOSING_LINE_PATTERN`). Without this, an epic that is
    cut correctly can never earn a landed or in-flight stage.

    Named residual: this is a syntactic marker, not a validated parent-child
    relation. `unblocks`/`open_blockers` (this module's one real relation)
    only connect two issues through a structured `Blocked by` field; GitHub
    exposes no equivalent structured field for a non-closing PR-to-issue
    link, and this repository's own children reference their epic through
    inconsistent free text (a title suffix, a "Nachbarn" list, a "Refs"/"Part
    of" line) — there is no honest typed relation here to check against. A
    foreign pull request that writes a dedicated, single "Refs #N" line for
    an unrelated reason still confers a stage; that risk is real and is not
    eliminated below, only narrowed. The one real narrowing available:
    every observed genuine slice-to-epic reference names
    its epic a second time elsewhere in the same pull request, in
    substantive prose — never only in the trailer line — so a marker with no
    corroborating mention elsewhere in the text is dropped. Fenced code
    blocks are never live text (`_live_text`), matching every other marker
    this module reads.
    """
    touched: set[int] = set()
    for pull_request in pull_requests:
        live = _live_text(f"{pull_request.title}\n{pull_request.body}")
        marked = frozenset(
            number
            for line in TOUCHES_WITHOUT_CLOSING_LINE_PATTERN.findall(live)
            for number in _references(line)
        )
        if not marked:
            continue
        corroborated = _references(TOUCHES_WITHOUT_CLOSING_LINE_PATTERN.sub("", live))
        touched |= marked & corroborated
    return frozenset(touched)


def _merged_at(pull_request: PullRequest) -> datetime:
    """`pull_request`'s own merge date, parsed the way every other board
    timestamp is: `recent_merged_pull_requests` names only
    already-merged pull requests, so a `None` here is the forge answering a
    listing it does not honor, not a shape this function ever papers over."""
    if pull_request.merged_at is None:
        raise protocol.ClaimError("a recently-merged pull request carries no merge date")
    return forge_records.board_timestamp(pull_request.merged_at)


def _pull_request_landing_rows(
    recent_merged_pull_requests: tuple[PullRequest, ...],
    already_landed: frozenset[int],
    repository: str,
) -> tuple[LandingRow, ...]:
    """`github`'s supplement to the trunk walk: one `LandingRow` per item a merged
    pull request plainly closes, declares, or lands (LAND-41's keywords, never a
    `Refs`/`Part of` touch, LAND-45) that no trunk trailer already names
    (`already_landed`). The pull request merged first wins an item, with its
    number as the tie-break, never the adapter's own order. `_merged_at` is read
    only for a pull request that names an item this way."""
    claims_by_pull_request = {
        pull_request: associated_issues((pull_request,), repository) - already_landed
        for pull_request in recent_merged_pull_requests
    }
    rows: dict[int, LandingRow] = {}
    for pull_request in sorted(
        (pull_request for pull_request, claims in claims_by_pull_request.items() if claims),
        key=lambda pull_request: (_merged_at(pull_request), pull_request.number),
    ):
        claimed = claims_by_pull_request[pull_request] - rows.keys()
        if not claimed:
            continue
        committed_at = _merged_at(pull_request)
        evidence = PullRequestLandingEvidence(pull_request.number)
        for item in sorted(claimed):
            rows[item] = LandingRow(item, committed_at, evidence)
    return tuple(rows.values())


def _landing_row_tie_break_key(row: LandingRow) -> tuple[int, int, int]:
    """The stable, ascending order two rows sharing `committed_at` fall back
    to: item number first, then evidence kind (a trunk
    trailer's row before a pull request's -- the trailer path always wins
    the same item, so this is unreachable today but keeps the key total
    rather than coincidentally sufficient), then pull request number.
    `landing_rows` negates every component below so its one
    `sorted(..., reverse=True)` pass resolves `committed_at` genuinely
    descending while this tie-break still comes out ascending -- avoiding
    a second, sorted-fed-into-sorted pass (Sonar python:S7508)."""
    if isinstance(row.evidence, TrunkLandingEvidence):
        return (row.item, 0, 0)
    return (row.item, 1, row.evidence.number)


def landing_rows(
    trunk_landing_items: tuple[TrunkLandingItem, ...],
    recent_merged_pull_requests: tuple[PullRequest, ...],
    repository: str,
    storage: Storage,
) -> tuple[LandingRow, ...]:
    """The board's Landungen view: one row per item a trunk
    commit's own trailer names as landed, across the trunk walk's own depth
    -- the one source under both storages, independent of whether that item
    is still open. `github` alone adds one more row per item a merged pull
    request plainly landed with no trailer of its own (a squash merge
    whose commit carries no trailer),
    deduplicated against the trunk rows, trailer path first. Newest first,
    so a reader sees the most recent landing at the top -- two rows landed
    at the same instant fall back to `_landing_row_tie_break_key`, negated
    into the same `sorted(..., reverse=True)` pass rather than a second,
    sorted-fed-into-sorted pass, so equal timestamps still resolve to one
    deterministic order."""
    trunk_rows = {
        entry.item: LandingRow(entry.item, entry.committed_at, TrunkLandingEvidence(entry.sha))
        for entry in trunk_landing_items
    }
    pull_request_rows = (
        _pull_request_landing_rows(recent_merged_pull_requests, frozenset(trunk_rows), repository)
        if storage is Storage.GITHUB
        else ()
    )
    return tuple(
        sorted(
            (*trunk_rows.values(), *pull_request_rows),
            key=lambda row: (
                row.committed_at,
                *(-component for component in _landing_row_tie_break_key(row)),
            ),
            reverse=True,
        )
    )


def release_freed_line(freed: tuple[int, ...], storage: Storage) -> str:
    return "freed: " + (
        ", ".join(items.item_label(number, storage) for number in freed) if freed else "none"
    )


def parent_closable_line(number: int | None, storage: Storage) -> str | None:
    if number is None:
        return None
    return f"parent {items.item_label(number, storage)}: no open children — close it"
