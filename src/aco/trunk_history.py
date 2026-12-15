"""Trunk history: landings, commit trailers and landed-commit lookup on the trunk."""

import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import body, items, landing_grammar, protocol, trunk_message
from .checkout import git_output
from .protocol import ClaimError


def _git_hex_placeholder(character: str) -> str:
    """`character`, as the git `--format=`/`%(trailers:...)` `%xHH` escape
    that makes git itself emit the raw byte at run time -- the one owner for
    every separator `_TRUNK_LANDING_LOG_FORMAT` embeds. (A raw NUL can never
    sit in the `--format=` argument: an argv string is a C string.)"""
    return f"%x{ord(character):02x}"


# Field separator between a trunk-landing record's `sha`/`committed_at`/
# `Work-Item` trailer values/`No-Item` trailer values/raw message. NUL is also
# `git log -z`'s own record terminator, so splitting the whole raw stream on it
# (`trunk_landings`, below) reads every field *and* the boundary between
# records through the one byte git forbids inside a commit message -- unlike a
# `\x1f` separator, which git never escapes inside a trailer *value* (a probed
# value `#12\x1f#13` survived verbatim and split into two fabricated work items).
#
# Repeated trailer values within one field join on a real newline instead:
# git's own `unfold` guarantees one physical line per logical trailer value,
# so a value can never itself contain the byte the split relies on.
TRUNK_LANDING_FIELD_SEPARATOR = "\x00"
_TRUNK_LANDING_TRAILER_VALUE_SEPARATOR = "\n"
_TRUNK_LANDING_FIELD_COUNT = 5
_WORK_ITEM_TRAILER = "Work-Item"
_NO_ITEM_TRAILER = "No-Item"
_TRUNK_LANDING_LOG_FORMAT = (
    "%H"
    f"{_git_hex_placeholder(TRUNK_LANDING_FIELD_SEPARATOR)}%cI"
    f"{_git_hex_placeholder(TRUNK_LANDING_FIELD_SEPARATOR)}"
    f"%(trailers:key={_WORK_ITEM_TRAILER},valueonly,"
    f"separator={_git_hex_placeholder(_TRUNK_LANDING_TRAILER_VALUE_SEPARATOR)},unfold)"
    f"{_git_hex_placeholder(TRUNK_LANDING_FIELD_SEPARATOR)}"
    f"%(trailers:key={_NO_ITEM_TRAILER},valueonly,"
    f"separator={_git_hex_placeholder(_TRUNK_LANDING_TRAILER_VALUE_SEPARATOR)},unfold)"
    f"{_git_hex_placeholder(TRUNK_LANDING_FIELD_SEPARATOR)}%B"
)


@dataclass(frozen=True)
class TrunkLanding:
    """One first-parent commit on the trunk: its identity, when it landed,
    and -- when its own trailer block names one -- what it landed.
    `classification` is read solely from the trailer block git's own parsing
    recognizes (past the merge queue's appended `Co-authored-by:` block,
    `trunk_message`); a `Work-Item:`/`No-Item:` line anywhere else is prose,
    so most trunk commits carry `None`. `work_item_values` keeps the
    `Work-Item:` values verbatim, so a refusal can quote what landed."""

    sha: str
    committed_at: datetime
    classification: (
        landing_grammar.TrunkClassification | landing_grammar.ClassificationDefect | None
    )
    work_item_values: tuple[str, ...]


def _trailer_values(field: str) -> tuple[str, ...]:
    return tuple(field.split(_TRUNK_LANDING_TRAILER_VALUE_SEPARATOR)) if field else ()


def _parsed_trunk_landing(fields: tuple[str, ...], *, directory: Path) -> TrunkLanding:
    sha, raw_committed_at, work_item_field, no_item_field, message = fields
    try:
        committed_at = datetime.fromisoformat(raw_committed_at)
    except ValueError as error:
        raise ClaimError("git returned a malformed trunk landing timestamp") from error
    if committed_at.tzinfo is None:
        raise ClaimError("git returned a malformed trunk landing timestamp")
    work_item_values = _trailer_values(work_item_field)
    no_item_values = _trailer_values(no_item_field)
    unappended = trunk_message.without_appended_coauthors(message)
    if unappended and not (work_item_values or no_item_values):
        trailers = message_trailers(unappended, directory=directory)
        work_item_values = trunk_message.trailer_values(trailers, _WORK_ITEM_TRAILER)
        no_item_values = trunk_message.trailer_values(trailers, _NO_ITEM_TRAILER)
    classification = landing_grammar.trunk_commit_classification(work_item_values, no_item_values)
    return TrunkLanding(sha, committed_at.astimezone(UTC), classification, work_item_values)


def trunk_landings(trunk: str, depth: int, *, directory: Path) -> tuple[TrunkLanding, ...]:
    """The most recent `depth` first-parent landings on `trunk`, read in
    `directory`, oldest first, each classified from its own trailer block
    alone.

    A merge counts once. Reading the trunk — never the work branch — is the
    contract: a ruling ages with trunk, not with local commits, and `trunk`
    is the caller's own canonical remote's (its `RunContext`'s), never a
    hardcoded `origin`'s. A caller that must see a commit the forge just
    reported merged passes the trunk its context fetched first.
    """
    raw = git_output(
        [
            "log",
            "-z",
            "--first-parent",
            "--reverse",
            f"--format={_TRUNK_LANDING_LOG_FORMAT}",
            "-n",
            str(depth),
            trunk,
        ],
        directory=directory,
        lossy=True,
    )
    if not raw:
        return ()
    # `-z` terminates every record, the last too, with the byte that separates its
    # fields, so splitting the stream on it leaves exactly one trailing empty token;
    # `sha` is never empty, so any other shape is git misbehaving.
    fields = raw.split(TRUNK_LANDING_FIELD_SEPARATOR)
    width = _TRUNK_LANDING_FIELD_COUNT
    if fields[-1] != "" or len(fields) % width != 1:
        raise ClaimError("git returned a malformed trunk landing log")
    return tuple(
        _parsed_trunk_landing(tuple(fields[index : index + width]), directory=directory)
        for index in range(0, len(fields) - 1, width)
    )


def message_trailers(message: str, *, directory: Path) -> tuple[str, ...]:
    """The trailers git reads in commit message `message` under the configuration of the
    repository in `directory`, one `Token: value` line each -- the block `trunk_landings`
    reads through `%(trailers)`, so `--no-divider` keeps a Markdown `---` rule prose. Only
    git's stdout is the answer: a warning git writes to stderr while exiting 0 is no trailer."""
    with tempfile.TemporaryDirectory(prefix="aco-trailers-") as scratch:
        message_path = Path(scratch) / "message"
        message_path.write_text(message, encoding="utf-8")
        parsed = git_output(
            ["interpret-trailers", "--parse", "--no-divider", str(message_path)],
            directory=directory,
        )
    return tuple(parsed.split("\n")) if parsed else ()


def _trunk_no_item_landing_defect(
    landings: tuple[TrunkLanding, ...], sha: str, pull_request: int
) -> str | None:
    """Why `sha`'s own trailer block does not authorize an issue-less lane's `--merged` release."""
    landing = next((entry for entry in landings if entry.sha == sha), None)
    if landing is None:
        return SHA_NOT_ON_TRUNK_DEFECT
    classification = landing.classification
    if isinstance(classification, landing_grammar.TrunkWorkItemClassification):
        releases = [f"aco release {n} --merged {pull_request}" for n in classification.numbers]
        values = ", ".join(landing.work_item_values)
        return f"carries `Work-Item: {values}`; release it with {' or '.join(releases)}"
    if landing.work_item_values:
        return _lane_work_item_trailer_defect(landing.work_item_values, pull_request)
    if classification is None:
        return "carries no `Work-Item:` or `No-Item:` trailer"
    if isinstance(classification, landing_grammar.ClassificationDefect):
        return classification.message
    return None


def _lane_work_item_trailer_defect(work_item_values: tuple[str, ...], pull_request: int) -> str:
    """The lane rule a malformed or foreign `Work-Item:` trailer breaks; a landed trailer
    cannot change, so the lane is released as abandoned with the landing named."""
    values = ", ".join(work_item_values)
    return (
        f"carries `Work-Item: {values}`; an issue-less lane needs a "
        f"`No-Item: <{landing_grammar.NO_ITEM_KINDS_TRAILER}>` "
        f'trailer; release it with --abandoned "landed as PR #{pull_request} '
        'with a malformed trailer"'
    )


def trunk_since(landings: tuple[TrunkLanding, ...], sha: str) -> frozenset[str]:
    """The walked first-parent trunk commits from `sha` -- one of them, the
    trailer check already proved -- to the walk's tip (`landings` reads
    oldest first)."""
    shas = [landing.sha for landing in landings]
    return frozenset(shas[shas.index(sha) :])


def verify_landing_authority(
    identity: protocol.ClaimIdentity,
    landings: tuple[TrunkLanding, ...],
    pull_request: int,
    merge_commit: str,
    storage: body.Storage,
) -> None:
    """`claim_release._verify_merged_release`'s trailer authority check on the fetched
    trunk's `landings`."""
    if isinstance(identity, protocol.LaneIdentity):
        defect = _trunk_no_item_landing_defect(landings, merge_commit, pull_request)
        if defect is not None:
            raise protocol.ClaimUnavailableError(
                f"merge commit {merge_commit} of pull request #{pull_request} {defect}"
            )
        return
    _verify_merge_commit_authority(landings, pull_request, identity.issue, merge_commit, storage)


def _newest_landed_commit(
    landings: tuple[TrunkLanding, ...], item: int, storage: body.Storage
) -> str:
    """The most recent first-parent trunk commit whose own trailer names
    `item` (LAND-47): the empty-value form of `release
    --merged`'s own sha argument under `storage = "state-ref"`."""
    for landing in reversed(landings):
        classification = landing.classification
        if (
            isinstance(classification, landing_grammar.TrunkWorkItemClassification)
            and item in classification.numbers
        ):
            return landing.sha
    raise protocol.ClaimUnavailableError(
        f"no trunk commit carries a Work-Item: trailer naming {items.item_label(item, storage)}"
    )


SHA_NOT_ON_TRUNK_DEFECT = "is not on the first-parent trunk"
NO_WORK_ITEM_TRAILER_DEFECT = "carries no `Work-Item:` trailer"


def _trunk_landing_defect(
    landings: tuple[TrunkLanding, ...], number: int, sha: str, storage: body.Storage
) -> str | None:
    """Why `sha` does not authorize closing work item `number` from the
    walked first-parent trunk (LAND-52), or `None` when it does:
    `sha` must sit on that trunk and carry a `Work-Item:` trailer naming
    exactly `number`. One reader (`trunk_landings`) and one grammar
    (`landing_grammar.trunk_commit_classification`) for both `release --merged
    <sha|empty>` under `storage = state-ref` and
    `release --merged <pr>` under `storage = github`'s own merge-commit
    verification -- neither trusts a different notion of "landed"."""
    landing = next((entry for entry in landings if entry.sha == sha), None)
    if landing is None:
        return SHA_NOT_ON_TRUNK_DEFECT
    classification = landing.classification
    if classification is None:
        return NO_WORK_ITEM_TRAILER_DEFECT
    if isinstance(classification, landing_grammar.ClassificationDefect):
        return classification.message
    if (
        not isinstance(classification, landing_grammar.TrunkWorkItemClassification)
        or number not in classification.numbers
    ):
        return f"does not name work item {items.item_label(number, storage)}"
    return None


def _landed_commit_by_sha(
    landings: tuple[TrunkLanding, ...], number: int, sha: str, storage: body.Storage
) -> str:
    """`sha`, verified as `number`'s own landing commit (LAND-52): refused by name before anything
    is written otherwise."""
    defect = _trunk_landing_defect(landings, number, sha, storage)
    if defect is not None:
        raise protocol.ClaimUnavailableError(f"{sha} {defect}")
    return sha


def _verify_merge_commit_authority(
    landings: tuple[TrunkLanding, ...],
    pull_request: int,
    number: int,
    sha: str,
    storage: body.Storage,
) -> None:
    """Refuse a github `release --merged <pr>` whose merge commit does not
    authorize closing `number`: `number` is the
    claim's own issue, resolved before `claim_release._verify_merged_release` ever calls
    this -- never the pull request's own mutable body -- and this merge
    commit trailer is the actual authority, the same `_trunk_landing_defect`
    reads for `storage = state-ref`."""
    defect = _trunk_landing_defect(landings, number, sha, storage)
    if defect is None:
        return
    refusal = f"merge commit {sha} of pull request #{pull_request} {defect}"
    if defect == NO_WORK_ITEM_TRAILER_DEFECT:
        refusal += (
            f'; release it with --abandoned "landed as PR #{pull_request} without a '
            f'Work-Item: trailer" and close {items.item_label(number, storage)} by hand'
        )
    raise protocol.ClaimUnavailableError(refusal)


def landed_commit(
    landings: tuple[TrunkLanding, ...],
    number: int,
    requested: str,
    storage: body.Storage,
) -> str:
    """The trunk-landing commit `release --merged <sha|empty>` closes
    `number` from, under `storage = "state-ref"` (LAND-47/
    LAND-52): `requested` empty picks the newest such commit
    (`_newest_landed_commit`); a given sha is verified instead
    (`_landed_commit_by_sha`)."""
    if requested:
        return _landed_commit_by_sha(landings, number, requested, storage)
    return _newest_landed_commit(landings, number, storage)
