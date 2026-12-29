"""Pull-request landing checks for classification, closing references, claims,
and parent requirements, the adoption's preflight, plus the claim width gate."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache, cached_property
from pathlib import Path

from . import (
    ahead_of_caller,
    board_config,
    body,
    checkout,
    claim_overlap,
    forge,
    forge_records,
    items,
    landing_grammar,
    protocol,
    refusal_text,
    wide_scope,
)
from .container_verdict import (
    ChildlessContainerVerdict,
    CloseVerdict,
    CutVerdict,
    HeldVerdict,
    UnprintableRowVerdict,
    childless_container_verdict,
)
from .session import (
    LaneSharedReading,
    RunContext,
    paths_outside_claim,
    trunk_lane_shared_reading,
    uncovered_paths,
)

NOT_OPEN_FOR_ADOPTION = "pull request #{number} is not open; it cannot be adopted"
# `land` and `start --pr` print `pull request #<number> ` before a defect's message and bound the
# line; seven digits of number keep the message's closing words inside that bound.
_PULL_REQUEST_REFUSAL_PREFIX_ROOM = len("pull request #") + 7 + len(" ")


def _scope_cost(versioned: tuple[str, ...], scope: tuple[str, ...]) -> tuple[int, int, float]:
    covered_file_count = len(checkout.paths_under_scope(versioned, scope))
    versioned_file_count = len(versioned)
    share = 0.0 if versioned_file_count == 0 else covered_file_count / versioned_file_count
    return covered_file_count, versioned_file_count, share


def _wide_scope_condition(trip: wide_scope.WideScopeTrip) -> str:
    """The tripped condition in words, with the numbers it was judged
    against -- what the refusal names instead of restating the whole rule."""
    if trip.reason is wide_scope.WideScopeReason.PATH_COUNT:
        return f"{trip.path_count} paths exceeds three"
    if trip.reason is wide_scope.WideScopeReason.DIRECTORY:
        noun = "directory" if len(trip.directories) == 1 else "directories"
        return f"{len(trip.directories)} {noun} in scope ({', '.join(trip.directories)})"
    covered, total = trip.covered_file_count, trip.versioned_file_count
    percent = round(100 * covered / total)
    path_word = "path" if covered == 1 else "paths"
    return f"{covered} {path_word} of {total} versioned files ({percent} %) exceeds a quarter"


def _wide_scope_refusal(trip: wide_scope.WideScopeTrip, *, names_body_fallback: bool) -> str:
    suffix = " or set whole in the body" if names_body_fallback else ""
    return f"scope is wide: {_wide_scope_condition(trip)}; pass --whole REASON{suffix}"


def reject_wide_scope(
    scope: tuple[str, ...],
    versioned: tuple[str, ...],
    whole_reason: str | None,
    *,
    directories: tuple[str, ...],
    whole_from_body: Callable[[], str | None] | None = None,
) -> tuple[int, int, float, str | None]:
    """`scope`'s own width gate, `whole_reason`'s own text
    admitting a wide one exactly as before -- plus, for `start`, the effective reason
    actually used: `whole_reason` itself
    when given, else `whole_from_body()`, read only once the gate actually
    trips and the caller named none, so a narrow scope or an explicit
    `--whole` never costs the body read `whole_from_body` performs.
    `rescope` judges an issue claim by the same rule, from the
    body it already read; a lane claim names no item, passes no
    `whole_from_body`, and keeps the plain refusal. `directories` are
    the scope entries that name a directory in the tree `versioned` lists
    (`checkout.scope_directories`)."""
    covered_file_count, versioned_file_count, share = _scope_cost(versioned, scope)
    trip = wide_scope_trip(scope, versioned, directories=directories)
    if trip is None:
        return covered_file_count, versioned_file_count, share, whole_reason
    effective = whole_reason
    if effective is None and whole_from_body is not None:
        effective = whole_from_body()
    if effective is None:
        raise protocol.ClaimError(
            _wide_scope_refusal(trip, names_body_fallback=whole_from_body is not None)
        )
    return covered_file_count, versioned_file_count, share, effective


def wide_scope_trip(
    scope: tuple[str, ...], versioned: tuple[str, ...], *, directories: tuple[str, ...]
) -> wide_scope.WideScopeTrip | None:
    """`scope`'s width judged against the tree `versioned` lists, whose
    entries naming a directory are `directories` -- the one measure the
    width gate refuses by and `next`'s advice anticipates."""
    covered_file_count, versioned_file_count, _share = _scope_cost(versioned, scope)
    return wide_scope.wide_scope_trip(
        scope,
        directories=directories,
        covered_file_count=covered_file_count,
        versioned_file_count=versioned_file_count,
    )


def reject_ungrounded_comma_scope(
    scope: tuple[str, ...], versioned: tuple[str, ...], *, flag: str
) -> None:
    """Refuse a scope entry that contains a comma and matches no versioned
    file -- the shape `{flag} a.py,b.py` takes when passed as one flag from
    habit instead of one path per flag. Stored verbatim, that
    single entry names a path nothing tracks, so the claim protects nothing:
    the lane's real files stay uncovered and no overlap check can ever fire
    for them.

    Never call this over `--drop`: a value the live claim already holds is a
    fact about the claim, not a typo about the checkout, and dropping a value
    the claim does not hold is already refused by `combined_scope` with a
    truer sentence naming the claim rather than the checkout -- adding this
    check there would either block the very repair this refusal exists to
    leave open (dropping an already-claimed ungrounded value), or never fire
    at all (a not-yet-dropped value the claim lacks is refused first).

    Splitting on the comma would be the old, wrong fix: it made
    a real comma-bearing filename unrepresentable. So a real comma-bearing
    path that names a versioned file, or a directory holding one, still
    passes here -- `paths_under_scope` matches either. So does a comma-free
    path that does not exist yet, since a lane routinely claims files it is
    about to create; only a comma with no match among versioned files is the
    signature this refuses.
    """
    for entry in scope:
        if "," in entry and not checkout.paths_under_scope(versioned, (entry,)):
            raise protocol.ClaimError(
                f"{entry!r} matches no versioned file; one {flag} path per flag, so its comma "
                f"is read literally -- repeat {flag} for a second path"
            )


def _matching_claim(
    claims: tuple[protocol.ActiveClaim, ...],
    detail: forge.Landing,
    identity: protocol.ClaimIdentity,
) -> landing_grammar.ClassificationDefect | protocol.ActiveClaim:
    """A landing declares only what its own head branch holds a live store claim on."""
    matching = next(
        (
            claim
            for claim in claims
            if claim.identity == identity and claim.branch == detail.source_branch
        ),
        None,
    )
    if matching is None:
        subject = (
            f"claim for #{identity.issue}"
            if isinstance(identity, protocol.IssueIdentity)
            else "issue-less lane claim"
        )
        return landing_grammar.ClassificationDefect(
            f"has no active {subject} on branch {detail.source_branch!r}"
        )
    return matching


def listed_paths(
    changes: forge.PullRequestChanges, expected_head: str
) -> landing_grammar.ClassificationDefect | frozenset[str]:
    if changes.before != changes.after or changes.before.head_sha != expected_head:
        return landing_grammar.ClassificationDefect(
            "changed while aco listed its files; run the command again"
        )
    if len(changes.files) != changes.before.changed_files:
        return landing_grammar.ClassificationDefect(
            f"lists {len(changes.files)} of its {changes.before.changed_files} changed files; "
            "aco judges only a complete listing"
        )
    return frozenset(
        path
        for file in changes.files
        for path in (file.path, file.previous_path)
        if path is not None
    )


def dependency_rule_defect(
    config: board_config.BoardConfig,
    listed: Callable[[], landing_grammar.ClassificationDefect | frozenset[str]],
) -> landing_grammar.ClassificationDefect | None:
    if not config.dependency_paths:
        return landing_grammar.ClassificationDefect(
            f"declares No-Item: deps, but {board_config.CONFIG_PATH.as_posix()} "
            "names no dependency_paths"
        )
    paths = listed()
    if isinstance(paths, landing_grammar.ClassificationDefect):
        return paths
    outside = sorted(path for path in paths if not config.covers_dependency_path(path))
    if outside:
        named = claim_overlap.named_paths(outside)
        before = "changes "
        after = (
            f", which dependency_paths in {board_config.CONFIG_PATH.as_posix()} does not name; "
            "a bump that needs a code edit lands as No-Item: fix"
        )
        room = refusal_text.foreign_text_room(
            before + after, reserved=_PULL_REQUEST_REFUSAL_PREFIX_ROOM
        )
        return landing_grammar.ClassificationDefect(
            before + refusal_text.cut_foreign_text(named, room) + after
        )
    return None


def _landing_listing(
    context: LandingCheckContext, detail: forge.Landing, expected_head: str
) -> Callable[[], landing_grammar.ClassificationDefect | frozenset[str]]:
    """The listing of `detail`'s changed paths, read at most once per check."""

    @cache
    def listing() -> landing_grammar.ClassificationDefect | frozenset[str]:
        return listed_paths(context.client.pull_request_changes(detail), expected_head)

    return listing


@dataclass(frozen=True)
class LandingScope:
    """What a landing's listing makes of its live `claim`: the paths other claims are
    judged against (`counted`, every listed path but those only a lane-shared entry
    covers, LAND-99) and the ones the claim and the trunk's lane-shared entries leave
    `uncovered` (LAND-87, LAND-88)."""

    claim: protocol.ActiveClaim
    counted: tuple[str, ...]
    uncovered: tuple[str, ...]


def landing_scope(
    context: LandingCheckContext,
    claim: protocol.ActiveClaim,
    listed: Callable[[], landing_grammar.ClassificationDefect | frozenset[str]],
) -> landing_grammar.ClassificationDefect | LandingScope:
    """The scope of the pull request's listing, or why that listing is no
    complete one (LAND-73..76). The trunk's lane-shared entries are read only when
    the claim's scope leaves a path."""
    listing = listed()
    if isinstance(listing, landing_grammar.ClassificationDefect):
        return listing
    paths = tuple(sorted(listing))
    uncovered = uncovered_paths(claim.scope, paths, lambda: context.lane_shared)
    only_lane_shared = set(paths_outside_claim(claim.scope, (), paths)) - set(uncovered)
    return LandingScope(
        claim, tuple(path for path in paths if path not in only_lane_shared), uncovered
    )


def landing_notes(
    context: LandingCheckContext, claims: tuple[protocol.ActiveClaim, ...], scope: LandingScope
) -> tuple[str, ...]:
    """The lines an accepted pull request prints beside its acceptance (CHECK-26)."""
    return claim_overlap.landing_notes(
        replace(scope.claim, scope=scope.counted),
        scope.uncovered,
        tuple(claim for claim in claims if claim.claim_id != scope.claim.claim_id),
        context.run,
        lambda: context.lane_shared,
    )


def _ahead_of_caller_defect(
    context: LandingCheckContext,
    listing: Callable[[], landing_grammar.ClassificationDefect | frozenset[str]],
    expected_head: str,
) -> landing_grammar.ClassificationDefect | None:
    """Why a pull request changing the list of code built ahead of its caller leaves it
    malformed at its head (LAND-94); a pull request that does not change the list is not
    judged by it."""
    paths = listing()
    # A listing defect was refused by the landing-scope decision before this rule runs.
    if (
        isinstance(paths, landing_grammar.ClassificationDefect)
        or ahead_of_caller.LIST_PATH not in paths
    ):
        return None
    text = context.client.file_at_commit(Path(ahead_of_caller.LIST_PATH), expected_head)
    parsed = ahead_of_caller.parse(text or "")
    if not isinstance(parsed, ahead_of_caller.Unavailable):
        return None
    before = f"leaves {ahead_of_caller.LIST_PATH} malformed: "
    room = refusal_text.foreign_text_room(before, reserved=_PULL_REQUEST_REFUSAL_PREFIX_ROOM)
    sentence = refusal_text.cut_foreign_text(parsed.sentence, room)
    return landing_grammar.ClassificationDefect(before + sentence)


def _no_item_defect(
    context: LandingCheckContext,
    claims: tuple[protocol.ActiveClaim, ...],
    detail: forge.Landing,
    kind: landing_grammar.NoItemKind,
    listing: Callable[[], landing_grammar.ClassificationDefect | frozenset[str]],
) -> landing_grammar.ClassificationDefect | LandingScope:
    """Why this repository does not accept an issue-less landing as declared, or its
    claim's scope of the listing.

    A `No-Item` lane owns no issue, so it needs its own lane claim and may
    retire nothing: a closing reference here would close an item no claim and
    no `Work-Item:` line ever named. A deps lane must also stay inside the
    configured dependency paths, proven by a complete listing at the expected head.
    """
    claim = _matching_claim(claims, detail, protocol.LaneIdentity())
    if isinstance(claim, landing_grammar.ClassificationDefect):
        return claim
    closing_defect = closing_reference_defect(detail.body, context.repository)
    if closing_defect is not None:
        return closing_defect
    if kind is landing_grammar.NoItemKind.DEPS:
        dependency_defect = dependency_rule_defect(context.run.config, listing)
        if dependency_defect is not None:
            return dependency_defect
    return landing_scope(context, claim, listing)


def closing_reference_defect(
    body: str, repository: str
) -> landing_grammar.ClassificationDefect | None:
    """Why an issue-less body cannot close the items it names."""
    closing = landing_grammar.closing_references(body, repository)
    if closing:
        named = ", ".join(str(reference) for reference in sorted(closing, key=str))
        return landing_grammar.ClassificationDefect(
            f"declares no work item but closes {named}; name it as the work item"
        )
    return None


@dataclass(frozen=True)
class LandingCheckContext:
    """What every landing-classification helper needs beyond the pull request's own detail and the
    store's live claims: which forge to read, how to read an item and which repository owns the
    check -- grouped so the cluster of helpers below stays under the five-argument limit as claims
    moved from a `client`-read ledger walk to a separately threaded store snapshot."""

    run: RunContext
    repository: str
    storage: body.Storage
    item_reference: Callable[[int], forge.ItemReference]

    def holding(self, number: int, reference: forge.ItemReference) -> LandingCheckContext:
        def held(at: int) -> forge.ItemReference:
            return reference if at == number else self.item_reference(at)

        return LandingCheckContext(self.run, self.repository, self.storage, held)

    @property
    def client(self) -> forge.ForgeReader:
        return self.run.forge

    @cached_property
    def lane_shared(self) -> LaneSharedReading:
        """The trunk's lane-shared entries, read at most once per check and
        shared by the landing-scope decision and the peers' held paths (LAND-90)."""
        return trunk_lane_shared_reading(self.run.configured_canonical_remote, self.run.toplevel)


@dataclass(frozen=True)
class _ParentRequirement:
    """What an item's parent demands of the pull request that lands the item.

    `last_child` says this landing closes the parent's one remaining open
    child, the only case in which closing the parent can be required or
    permitted; `verdict` is what the parent's own body says about closing it,
    and a refusal to close it holds whether or not this is the last child.
    """

    reference: forge_records.IssueReference
    verdict: ChildlessContainerVerdict
    last_child: bool


def _parent_body_finding(reference: forge_records.IssueReference, parsed: body.ParsedBody) -> str:
    """Why a malformed parent body refuses the last-child rule before its
    `Next` line is ever consulted."""
    defect = parsed.contract.defects[0]
    return f"has parent {reference} with a {body.body_defect_text(defect)}"


def _parent_reference_defect(
    parent: forge_records.ParentIssue,
) -> landing_grammar.ClassificationDefect | None:
    """Whether the same-repository parent is even a container --
    checked before its body is read at all."""
    if parent.kind is not body.ItemKind.CONTAINER:
        kind_text = parent.kind.value if parent.kind is not None else "unknown"
        return landing_grammar.ClassificationDefect(
            f"has parent {parent.reference} of kind {kind_text}, which is not a "
            "container; only a container holds children"
        )
    return None


def _parent_requirement(
    context: LandingCheckContext,
    item: forge_records.IssueReference,
) -> _ParentRequirement | landing_grammar.ClassificationDefect | None:
    """The parent's demand, read from GitHub's sub-issue relation and its
    body under the repository's own pin.

    Closing a parent's last open child completes the parent whenever the
    parent holds no uncut `[[slice]]` row (LAND-21); with an uncut row the
    parent stays open (LAND-22). A parent keeping other
    open children stays open, and must say what happens next. A parent in
    another repository sets no requirement: its own repository closes it.
    """
    parent = context.client.parent_issue(item.number)
    if parent is None or not parent.sits_in(context.repository):
        return None
    reference_defect = _parent_reference_defect(parent)
    if reference_defect is not None:
        return reference_defect
    parsed_parent = body.parse_body(parent.body, storage=context.storage)
    if parsed_parent.read_state is not body.BodyReadState.VALID:
        return landing_grammar.ClassificationDefect(
            _parent_body_finding(parent.reference, parsed_parent)
        )
    remaining = tuple(
        child
        for child in forge.item_relations(context.client, parent.reference.number).children
        if child.state is forge_records.ChildState.OPEN
        and (isinstance(child, forge_records.ForeignChild) or child.number != item.number)
    )
    verdict = childless_container_verdict(parsed_parent)
    if not remaining:
        return _ParentRequirement(parent.reference, verdict, True)
    if not parsed_parent.contract.next:
        children = "child" if len(remaining) == 1 else "children"
        return landing_grammar.ClassificationDefect(
            f"leaves parent {parent.reference} open with {len(remaining)} other open "
            f"{children}, whose body carries no Next line"
        )
    return _ParentRequirement(parent.reference, verdict, False)


def _parent_closing_defect(
    closing: frozenset[forge_records.IssueReference],
    requirement: _ParentRequirement | None,
) -> landing_grammar.ClassificationDefect | None:
    """Whether closing the parent, or leaving it open, contradicts its body (LAND-21, LAND-79,
    LAND-92, LAND-96, LAND-97)."""
    if requirement is None:
        return None
    reference = requirement.reference
    parent_closed = reference in closing
    match requirement.verdict:
        case CutVerdict() | UnprintableRowVerdict() if parent_closed:
            return landing_grammar.ClassificationDefect(
                f"closes parent {reference} although its body still holds "
                "an uncut slice row; cut it or delete the row first"
            )
        case HeldVerdict(hold=hold) if parent_closed:
            return landing_grammar.ClassificationDefect(
                f"closes parent {reference} {hold.close_refusal}"
            )
        case CloseVerdict() if requirement.last_child and not parent_closed:
            return landing_grammar.ClassificationDefect(
                f"closes the last open child of parent {reference}; close the parent too"
            )
        case _:
            return None


def _closing_defect(
    detail: forge.Landing,
    repository: str,
    item: forge_records.IssueReference,
    requirement: _ParentRequirement | None,
) -> landing_grammar.ClassificationDefect | None:
    """Which issues this landing must close, and that it closes nothing else."""
    closing = landing_grammar.closing_references(detail.body, repository)
    if item not in closing:
        return landing_grammar.ClassificationDefect(
            f"carries no closing reference for its work item {item}"
        )
    parent_defect = _parent_closing_defect(closing, requirement)
    if parent_defect is not None:
        return parent_defect
    permitted_parent: set[forge_records.IssueReference] = (
        {requirement.reference} if requirement is not None and requirement.last_child else set()
    )
    besides = tuple(sorted(closing - {item} - permitted_parent, key=str))
    if besides:
        named = ", ".join(str(reference) for reference in besides)
        return landing_grammar.ClassificationDefect(
            f"closes {named} besides its work item {item}; a pull request lands one item"
        )
    return None


def _work_item_defect(
    context: LandingCheckContext,
    claims: tuple[protocol.ActiveClaim, ...],
    detail: forge.Landing,
    item: forge_records.IssueReference,
    listing: Callable[[], landing_grammar.ClassificationDefect | frozenset[str]],
) -> landing_grammar.ClassificationDefect | LandingScope:
    """Why this repository does not accept `item` as the landing pull request's work item,
    or its claim's scope of the listing."""
    if item.repository != context.repository:
        return landing_grammar.ClassificationDefect(
            f"names work item {item} of another repository, which holds no claim here"
        )
    if context.item_reference(item.number).kind is body.ItemKind.CONTAINER:
        return landing_grammar.ClassificationDefect(
            f"Work-Item {item} is a container; a container lands through its children: declare "
            f"the child item this change lands, or cut one with aco cut {item.number}"
        )
    claim = _matching_claim(claims, detail, protocol.IssueIdentity(item.number))
    if isinstance(claim, landing_grammar.ClassificationDefect):
        return claim
    requirement = _parent_requirement(context, item)
    if isinstance(requirement, landing_grammar.ClassificationDefect):
        return requirement
    closing_defect = _closing_defect(detail, context.repository, item, requirement)
    if closing_defect is not None:
        return closing_defect
    return landing_scope(context, claim, listing)


def cross_repository_defect(
    repository: str, detail: forge.Landing
) -> landing_grammar.ClassificationDefect | None:
    """Why a pull request from another repository's branch is never classified (LAND-12)."""
    if detail.source_repository.path != repository:
        return landing_grammar.ClassificationDefect(
            f"proposes a branch of {detail.source_repository}; cross-repository pull "
            "requests are not classified"
        )
    return None


def unsafe_head_branch_defect(detail: forge.Landing) -> landing_grammar.ClassificationDefect | None:
    """Why a pull request with an unsafe head branch name is never acted on (ADOPT-17)."""
    if not protocol.is_safe_branch_name(detail.source_branch):
        return landing_grammar.ClassificationDefect(
            f"head branch {detail.source_branch!r} is no safe branch name"
        )
    return None


def _target_branch_defect(detail: forge.Landing) -> landing_grammar.ClassificationDefect | None:
    if not detail.targets_default_branch:
        return landing_grammar.ClassificationDefect(
            f"targets {detail.target_branch!r}, not the default branch {detail.default_branch!r}"
        )
    return None


def structural_classification(
    context: LandingCheckContext, detail: forge.Landing
) -> landing_grammar.Classification | landing_grammar.ClassificationDefect:
    """The classification `check <pr>` and `land` both start from: whether this pull request's own
    shape -- its source repository,
    its `Work-Item:`/`No-Item:` line, its target branch -- names one item at
    all. Never touches a claim, a parent, or a closing reference: `land`'s
    own preflight checks the named item's live open state between this and
    `classification_defect` (LANDCMD-08 before claim validation)."""
    cross_repository = cross_repository_defect(context.repository, detail)
    if cross_repository is not None:
        return cross_repository
    if (
        detail.author_is_dependency_bot
        and landing_grammar.live_classification_line(detail.body) is None
    ):
        classification = landing_grammar.NoItemClassification(landing_grammar.NoItemKind.DEPS)
    else:
        classification = landing_grammar.parse_pull_request_classification(
            detail.body, context.repository
        )
    if isinstance(classification, landing_grammar.ClassificationDefect):
        return classification
    target_branch = _target_branch_defect(detail)
    if target_branch is not None:
        return target_branch
    return classification


def classification_defect(
    context: LandingCheckContext,
    claims: tuple[protocol.ActiveClaim, ...],
    detail: forge.Landing,
    classification: landing_grammar.Classification,
    *,
    expected_head: str,
) -> landing_grammar.ClassificationDefect | LandingScope:
    """Why `classification`'s own claim, parent, and closing rules do not hold, or the claim's
    scope of the listing: the second half of
    `cmd_check._checked_classification`, split out so
    a caller needing a live-store read only for this half (`land`'s own
    preflight, which fetches store state no earlier than this) never pays
    for one just to read the pull request's own shape."""
    listing = _landing_listing(context, detail, expected_head)
    decided = (
        _no_item_defect(context, claims, detail, classification.kind, listing)
        if isinstance(classification, landing_grammar.NoItemClassification)
        else _work_item_defect(context, claims, detail, classification.item, listing)
    )
    if isinstance(decided, landing_grammar.ClassificationDefect):
        return decided
    return _ahead_of_caller_defect(context, listing, expected_head) or decided


@dataclass(frozen=True)
class AdoptionRequest:
    number: int
    kind: landing_grammar.NoItemKind
    agent: str
    role: str


@dataclass(frozen=True)
class FreshAdoption:
    """What `adoption_preflight` proved adoptable: the claim's scope (LAND-74's
    path set) and the head it was judged at."""

    scope: tuple[str, ...]
    expected_head: str


@dataclass(frozen=True)
class HolderResume:
    """The branch's one live claim is the asking session's own builder lane
    claim: its rerun resumes it (ADOPT-26)."""

    claim: protocol.ActiveClaim


@dataclass(frozen=True)
class AdoptionRefusal:
    sentence: str


def _adoption_refusal(number: int, defect: landing_grammar.ClassificationDefect) -> AdoptionRefusal:
    return AdoptionRefusal(f"pull request #{number} {defect.message}")


def adoption_holder(
    holders: tuple[protocol.ActiveClaim, ...],
    storage: body.Storage,
    agent: str,
    role: str,
    identity: protocol.ClaimIdentity,
) -> AdoptionRefusal | HolderResume | None:
    """ADOPT-06, ADOPT-26, ADOPT-32, START-42: `holders`, the live claims on the head
    branch (`protocol.branch_holders`), refuse naming the first that is not `agent`'s own
    `identity` claim as `role`; that one claim, alone there, is the holder's to resume."""
    if not holders:
        return None
    foreign = next(
        (
            claim
            for claim in holders
            if claim.identity != identity or not protocol.held_by(claim, agent, role)
        ),
        None,
    )
    if foreign is None:
        return HolderResume(holders[0])
    return AdoptionRefusal(
        protocol.claimed_by_sentence(
            identity, foreign.branch, foreign, items.item_labeller(storage)
        )
    )


def _line_defect(
    body_text: str, state: landing_grammar.ClassificationLineState, *, resumed: bool
) -> landing_grammar.ClassificationDefect | None:
    """ADOPT-05, ADOPT-30: start never changes a classification line; only a
    resumed rerun keeps its own."""
    if state is landing_grammar.ClassificationLine.ABSENT or (
        resumed and state is landing_grammar.ClassificationLine.PRESENT
    ):
        return None
    if resumed and isinstance(state, landing_grammar.MalformedClassificationLines):
        return landing_grammar.ClassificationDefect(
            f"{state.defect.message}; start never changes a classification line"
        )
    live_line = (
        state.line
        if isinstance(state, landing_grammar.OtherClassificationLine)
        else landing_grammar.live_classification_line(body_text)
    )
    return landing_grammar.ClassificationDefect(
        f"already carries {live_line}; start never changes a classification line"
    )


def adoption_body(
    context: LandingCheckContext,
    detail: forge.Landing,
    kind: landing_grammar.NoItemKind,
    *,
    resumed: bool,
) -> landing_grammar.ClassificationDefect | str | None:
    """The one decider of what an adoption writes: the body it leaves on the
    pull request, `None` when `detail.body` already reads as adopt leaves it
    (a resumed rerun keeps its own line, ADOPT-26), or why it is no issue-less
    landing: it already carries a classification line (ADOPT-05), it would not
    read `No-Item: <kind>` once the line is added (ADOPT-11), it targets
    another branch than the default (ADOPT-04), or it closes an item
    (ADOPT-07)."""
    state = landing_grammar.classification_line_state(detail.body, kind, context.repository)
    line_defect = _line_defect(detail.body, state, resumed=resumed)
    if line_defect is not None:
        return line_defect
    prospective = (
        detail.body
        if state is landing_grammar.ClassificationLine.PRESENT
        else landing_grammar.body_with_classification(detail.body, kind)
    )
    classification = landing_grammar.parse_pull_request_classification(
        prospective, context.repository
    )
    if isinstance(classification, landing_grammar.ClassificationDefect):
        return landing_grammar.ClassificationDefect(
            f"body would not read No-Item: {kind} with the line added: {classification.message}"
        )
    defect = _target_branch_defect(detail) or closing_reference_defect(
        prospective, context.repository
    )
    if defect is not None:
        return defect
    return None if state is landing_grammar.ClassificationLine.PRESENT else prospective


def _adoption_scope(
    context: LandingCheckContext, detail: forge.Landing, kind: landing_grammar.NoItemKind
) -> landing_grammar.ClassificationDefect | frozenset[str]:
    """The listing's path set when the dependency rule (`deps`) and the
    listing's own completeness (LAND-73, LAND-75, LAND-76) hold and it names
    a file (ADOPT-16); the listing is read once, and only past the
    configuration check."""

    @cache
    def listing() -> landing_grammar.ClassificationDefect | frozenset[str]:
        return listed_paths(context.client.pull_request_changes(detail), detail.head_sha)

    if kind is landing_grammar.NoItemKind.DEPS:
        dependency_defect = dependency_rule_defect(context.run.config, listing)
        if dependency_defect is not None:
            return dependency_defect
    listed = listing()
    if not listed:
        return landing_grammar.ClassificationDefect("changes no file; there is nothing to adopt")
    return listed


def _judged_scope(
    context: LandingCheckContext,
    detail: forge.Landing,
    kind: landing_grammar.NoItemKind,
    *,
    resumed: bool,
) -> landing_grammar.ClassificationDefect | frozenset[str]:
    """The listing's path set, once the body adopt would leave passes its own
    checks: the listing is read only past them."""
    left_body = adoption_body(context, detail, kind, resumed=resumed)
    if isinstance(left_body, landing_grammar.ClassificationDefect):
        return left_body
    return _adoption_scope(context, detail, kind)


def adoption_preflight(
    context: LandingCheckContext,
    request: AdoptionRequest,
    detail: forge.Landing,
    reference: forge.ItemReference,
    claims_provider: Callable[[], protocol.ClaimState],
) -> FreshAdoption | HolderResume | AdoptionRefusal:
    """Every refusal of an adoption that comes before its build, in the one
    order of `docs/specs/adopt.spec.md`: the first failing step wins. `detail` and
    `reference` are the caller's reads; the claims are read once, only past
    the pull request's own openness and repository, and the listing only past
    the body's checks, as `cmd_land._land_preflight` orders its reads. The
    holder's rerun (ADOPT-26) is judged by the same steps on the body it
    would leave (ADOPT-31)."""
    if reference.state is not forge.ItemState.OPEN:
        return AdoptionRefusal(NOT_OPEN_FOR_ADOPTION.format(number=request.number))
    cross_repository = cross_repository_defect(context.repository, detail)
    if cross_repository is not None:
        return _adoption_refusal(request.number, cross_repository)
    holders = protocol.branch_holders(claims_provider().claims, detail.source_branch)
    holder = adoption_holder(
        holders, context.storage, request.agent, request.role, protocol.LaneIdentity()
    )
    if isinstance(holder, AdoptionRefusal):
        return holder
    scope = _judged_scope(context, detail, request.kind, resumed=holder is not None)
    if isinstance(scope, landing_grammar.ClassificationDefect):
        return _adoption_refusal(request.number, scope)
    if holder is not None:
        return holder
    return FreshAdoption(tuple(sorted(scope)), detail.head_sha)
