"""The workflow runs GitHub Actions started at a commit, read to tell which check runs count."""

from collections.abc import Callable, Iterable

from . import forge

PUSH_EVENT = "push"
WORKFLOW_RUNS_JQ = ".workflow_runs[] | {id,workflow:.workflow_id,event,suite:.check_suite_id}"
CHECK_RUNS_JQ = (
    '.check_runs[] | {id,name,suite:(if .app.slug == "github-actions" '
    'then .check_suite.id else null end),conclusion:(if .status == "completed" '
    "then .conclusion else null end)}"
)
Suites = frozenset[int]
MALFORMED_WORKFLOW_RUN = "GitHub returned a malformed workflow run"
MALFORMED_CHECK_RUN = "GitHub returned a malformed check run"


def _integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise forge.ForgeMalformedResponseError(MALFORMED_WORKFLOW_RUN)
    return value


def counted_suites(
    read: Callable[[str, str], tuple[object, ...]],
    repository: forge.RepositoryId,
    sha: str,
    *,
    push_only: bool,
) -> Suites:
    """The check suites of the workflow runs at `sha` whose check runs count: per workflow and
    event the newest run (highest id) alone, among the runs a `push` started when `push_only`."""
    rows = read(f"repos/{repository}/actions/runs?head_sha={sha}&per_page=100", WORKFLOW_RUNS_JQ)
    newest: dict[tuple[int, str], tuple[int, int]] = {}
    for row in rows:
        fields = row if isinstance(row, dict) else {}
        run_id, workflow, suite = (_integer(fields.get(key)) for key in ("id", "workflow", "suite"))
        event = fields.get("event")
        if not isinstance(event, str) or not event:
            raise forge.ForgeMalformedResponseError(MALFORMED_WORKFLOW_RUN)
        if push_only and event != PUSH_EVENT:
            continue
        if (workflow, event) not in newest or newest[workflow, event][0] < run_id:
            newest[workflow, event] = (run_id, suite)
    return frozenset(suite for _, suite in newest.values())


def newest_per_name(
    rows: Iterable[tuple[int, forge.CheckRun, object]], suites: Suites
) -> tuple[forge.CheckRun, ...]:
    """Each check name's newest run (highest id); an Actions run (one with a check suite) counts
    only when its suite is among `suites`, judged before the newest is chosen."""
    oldest_first = sorted(rows, key=lambda row: row[0])
    for _, _, suite in oldest_first:
        if suite is not None and (isinstance(suite, bool) or not isinstance(suite, int)):
            raise forge.ForgeMalformedResponseError(MALFORMED_CHECK_RUN)
    return tuple(
        {
            run.name: run for _, run, suite in oldest_first if suite is None or suite in suites
        }.values()
    )
