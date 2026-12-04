"""The workflow runs GitHub Actions started at a commit, read to tell which check runs count."""

from collections.abc import Callable, Iterable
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
MALFORMED_WORKFLOW_RUN = "GitHub returned a malformed workflow run"
MALFORMED_CHECK_RUN = "GitHub returned a malformed check run"


@dataclass(frozen=True)
class WorkflowRuns:
    """What the workflow runs at a commit say of its check runs: which suites `counts`, and the
    `pending` checks standing for newest runs that replaced another and have not completed."""

    counts: Counts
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
    after its workflow. With `push_only` only the newest runs a `push` started count, and no
    check is pending."""
    rows = read(f"repos/{repository}/actions/runs?head_sha={sha}&per_page=100", WORKFLOW_RUNS_JQ)
    groups: dict[tuple[int, str], list[_Run]] = {}
    for row in rows:
        fields = row if isinstance(row, dict) else {}
        event = _text(fields.get("event"))
        if push_only and event != PUSH_EVENT:
            continue
        run = _Run(
            _integer(fields.get("id")),
            _text(fields.get("name")),
            _text(fields.get("status")) == COMPLETED,
            _integer(fields.get("suite")),
        )
        groups.setdefault((_integer(fields.get("workflow")), event), []).append(run)
    if push_only:
        newest_suites = {max(group, key=lambda run: run.id).suite for group in groups.values()}
        return WorkflowRuns(newest_suites.__contains__, ())
    superseded: set[int] = set()
    pending: list[forge.CheckRun] = []
    for group in groups.values():
        newest = max(group, key=lambda run: run.id)
        superseded.update(run.suite for run in group if run is not newest)
        if len(group) > 1 and not newest.completed:
            pending.append(forge.CheckRun(newest.name, None))
    return WorkflowRuns(lambda suite: suite not in superseded, tuple(pending))


def newest_per_name(
    rows: Iterable[tuple[int, forge.CheckRun, object]], counts: Counts
) -> tuple[forge.CheckRun, ...]:
    """Each check name's newest run (highest id); an Actions run (one with a check suite) counts
    only when `counts` admits its suite, judged before the newest is chosen."""
    named: dict[str, forge.CheckRun] = {}
    for _, run, suite in sorted(rows, key=lambda row: row[0]):
        if suite is None:
            named[run.name] = run
        elif isinstance(suite, bool) or not isinstance(suite, int):
            raise forge.ForgeMalformedResponseError(MALFORMED_CHECK_RUN)
        elif counts(suite):
            named[run.name] = run
    return tuple(named.values())
