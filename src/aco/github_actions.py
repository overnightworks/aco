"""The workflow runs GitHub Actions started at a commit, read to tell which check runs count."""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass

from . import forge
from .untyped_data import is_table

PUSH_EVENT = "push"
COMPLETED = "completed"
WORKFLOW_RUNS_JQ = (
    ".workflow_runs[] | {id,workflow:.workflow_id,"
    'name:(.name // ("workflow " + (.workflow_id | tostring))),event,status,suite:.check_suite_id}'
)
CHECK_RUNS_JQ = (
    '.check_runs[] | {id,name,suite:(if .app.slug == "github-actions" '
    'then .check_suite.id else null end),conclusion:(if .status == "completed" '
    "then .conclusion else null end)}"
)
Counts = Callable[[int], bool]
MALFORMED_WORKFLOW_RUN = "GitHub returned a malformed workflow run"
MALFORMED_CHECK_RUN = "GitHub returned a malformed check run"


@dataclass(frozen=True)
class Admitted:
    """What the workflow runs say of the check runs at a commit: `counts` of a suite, and the
    `pending` checks that stand for replacing runs that have not completed."""

    counts: Counts
    pending: tuple[forge.CheckRun, ...]


Admission = Callable[[Collection[int]], Admitted]


@dataclass(frozen=True)
class _Run:
    id: int
    name: str
    completed: bool
    suite: int


def _integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise forge.ForgeMalformedResponseError(MALFORMED_WORKFLOW_RUN)
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise forge.ForgeMalformedResponseError(MALFORMED_WORKFLOW_RUN)
    return value


def workflow_runs(
    read: Callable[[str, str], tuple[object, ...]],
    repository: forge.RepositoryId,
    sha: str,
    *,
    push_only: bool,
) -> Admission:
    """The workflow runs at `sha`, grouped per workflow and event, as an admission that takes the
    suites carrying a check run. A run a newer (higher id) one of its group replaced is
    superseded and its suite does not count; a suite no listed run owns counts. A replacing run
    that is not completed is one pending check named after its workflow. With `push_only` every
    suite a `push` started counts, and no check is pending."""
    rows = read(f"repos/{repository}/actions/runs?head_sha={sha}&per_page=100", WORKFLOW_RUNS_JQ)
    groups: dict[tuple[int, str], list[_Run]] = {}
    for row in rows:
        fields = row if is_table(row) else {}
        run = _Run(
            _integer(fields.get("id")),
            _text(fields.get("name")),
            _text(fields.get("status")) == COMPLETED,
            _integer(fields.get("suite")),
        )
        event = _text(fields.get("event"))
        groups.setdefault((_integer(fields.get("workflow")), event), []).append(run)
    if push_only:
        push_suites = {
            run.suite
            for (_, event), group in groups.items()
            if event == PUSH_EVENT
            for run in group
        }
        return lambda _carrying: Admitted(push_suites.__contains__, ())
    return lambda carrying: _replacements(groups.values(), carrying)


def _replacements(groups: Iterable[list[_Run]], carrying: Collection[int]) -> Admitted:
    """A group's replacing run is its newest one that is not completed or carries a check run;
    the suites of the runs older than it do not count, and it is a pending check when it has not
    completed. A group no run of which replaces another loses no suite and adds no check."""
    superseded: set[int] = set()
    pending: list[forge.CheckRun] = []
    for group in groups:
        newest_first = sorted(group, key=lambda run: run.id, reverse=True)
        replacing = next(
            (run for run in newest_first if not run.completed or run.suite in carrying), None
        )
        if replacing is None:
            continue
        older = newest_first[newest_first.index(replacing) + 1 :]
        superseded.update(run.suite for run in older)
        if older and not replacing.completed:
            pending.append(forge.CheckRun(replacing.name, None))
    return Admitted(lambda suite: suite not in superseded, tuple(pending))


def newest_per_name(
    rows: Iterable[tuple[int, forge.CheckRun, object]], admit: Admission
) -> tuple[forge.CheckRun, ...]:
    """Each check name's newest run (highest id); an Actions run (one with a check suite) counts
    only when `admit` of the suites carrying a check run admits its suite, judged before the
    newest is chosen. The pending checks `admit` names follow."""
    ordered = sorted(rows, key=lambda row: row[0])
    for _, _, suite in ordered:
        if suite is not None and (isinstance(suite, bool) or not isinstance(suite, int)):
            raise forge.ForgeMalformedResponseError(MALFORMED_CHECK_RUN)
    admitted = admit({suite for _, _, suite in ordered if isinstance(suite, int)})
    named: dict[str, forge.CheckRun] = {}
    for _, run, suite in ordered:
        if suite is None or (isinstance(suite, int) and admitted.counts(suite)):
            named[run.name] = run
    return (*named.values(), *admitted.pending)
