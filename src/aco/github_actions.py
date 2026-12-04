"""The workflow runs GitHub Actions started at a commit, read to tell which check runs count."""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass

from . import forge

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
Admission = Callable[[Collection[int]], Counts]
MALFORMED_WORKFLOW_RUN = "GitHub returned a malformed workflow run"
MALFORMED_CHECK_RUN = "GitHub returned a malformed check run"


@dataclass(frozen=True)
class WorkflowRuns:
    """What the workflow runs at a commit say of its check runs: `admit` of the suites that carry
    a check run gives which suites count, and the `pending` checks stand for newest runs that
    replaced another and have not completed."""

    admit: Admission
    pending: tuple[forge.CheckRun, ...]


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
) -> WorkflowRuns:
    """The workflow runs at `sha`, grouped per workflow and event. A run a newer (higher id) one
    of its group replaced is superseded and its suite does not count; a suite no listed run owns
    counts. A newest run that replaced another and is not completed is one pending check named
    after its workflow. With `push_only` every suite a `push` started counts, and no check is
    pending."""
    rows = read(f"repos/{repository}/actions/runs?head_sha={sha}&per_page=100", WORKFLOW_RUNS_JQ)
    groups: dict[tuple[int, str], list[_Run]] = {}
    for row in rows:
        fields = row if isinstance(row, dict) else {}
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
        return WorkflowRuns(lambda _carrying: push_suites.__contains__, ())
    newest_runs = (
        max(group, key=lambda run: run.id) for group in groups.values() if len(group) > 1
    )
    pending = tuple(forge.CheckRun(run.name, None) for run in newest_runs if not run.completed)
    return WorkflowRuns(lambda carrying: _unsuperseded(groups.values(), carrying), pending)


def _unsuperseded(groups: Iterable[list[_Run]], carrying: Collection[int]) -> Counts:
    """The suites that count. A group's replacing run is its newest one that is not completed or
    carries a check run; the suites of the runs older than it do not count. A group no run of
    which replaces another loses no suite."""
    superseded: set[int] = set()
    for group in groups:
        newest_first = sorted(group, key=lambda run: run.id, reverse=True)
        replacing = next(
            (
                index
                for index, run in enumerate(newest_first)
                if not run.completed or run.suite in carrying
            ),
            None,
        )
        if replacing is not None:
            superseded.update(run.suite for run in newest_first[replacing + 1 :])
    return lambda suite: suite not in superseded


def newest_per_name(
    rows: Iterable[tuple[int, forge.CheckRun, object]], admit: Admission
) -> tuple[forge.CheckRun, ...]:
    """Each check name's newest run (highest id); an Actions run (one with a check suite) counts
    only when `admit` of the suites carrying a check run admits its suite, judged before the
    newest is chosen."""
    ordered = sorted(rows, key=lambda row: row[0])
    for _, _, suite in ordered:
        if suite is not None and (isinstance(suite, bool) or not isinstance(suite, int)):
            raise forge.ForgeMalformedResponseError(MALFORMED_CHECK_RUN)
    counts = admit({suite for _, _, suite in ordered if isinstance(suite, int)})
    named: dict[str, forge.CheckRun] = {}
    for _, run, suite in ordered:
        if suite is None or (isinstance(suite, int) and counts(suite)):
            named[run.name] = run
    return tuple(named.values())
