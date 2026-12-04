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
Counts = Callable[[int], bool]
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
) -> Counts:
    """Whether the check runs of a check suite count at `sha`. Of the workflow runs there, per
    workflow and event only the newest (highest id) counts; a suite no listed run owns still
    counts, except with `push_only`, where only the newest runs a `push` started do."""
    rows = read(f"repos/{repository}/actions/runs?head_sha={sha}&per_page=100", WORKFLOW_RUNS_JQ)
    newest: dict[tuple[int, str], tuple[int, int]] = {}
    listed: set[int] = set()
    for row in rows:
        fields = row if isinstance(row, dict) else {}
        run_id, workflow, suite = (_integer(fields.get(key)) for key in ("id", "workflow", "suite"))
        event = fields.get("event")
        if not isinstance(event, str) or not event:
            raise forge.ForgeMalformedResponseError(MALFORMED_WORKFLOW_RUN)
        if push_only and event != PUSH_EVENT:
            continue
        listed.add(suite)
        if (workflow, event) not in newest or newest[workflow, event][0] < run_id:
            newest[workflow, event] = (run_id, suite)
    counted = frozenset(suite for _, suite in newest.values())
    if push_only:
        return counted.__contains__
    superseded = listed - counted
    return lambda suite: suite not in superseded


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
