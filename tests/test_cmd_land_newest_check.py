"""What `aco land` judges of the check runs on the head: several runs of a name, the check runs of
superseded workflow runs, each conclusion."""

from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from cli_fixtures import run_cli
from github_fixtures import MERGE_COMMIT_SHA, FakeForge, landed_world
from github_pages import actions_check, checks_client, other_app_check, workflow_run

RELEASED = (
    "RELEASED issue #72: landing\nfreed: none\nnext: none\nworktree: removed\nmerged: {merged}\n"
)
OLD_RUN = 122559589457
NEW_RUN = 122580424334


def pr_check(run_id: int, conclusion: str | None) -> dict[str, object]:
    return {"id": run_id, "name": "pr-check", "conclusion": conclusion}


OLD_RED = pr_check(OLD_RUN, "failure")
OLD_GREEN = pr_check(OLD_RUN, "success")
NEW_GREEN = pr_check(NEW_RUN, "success")
NEW_RED = pr_check(NEW_RUN, "failure")
NEW_PENDING = pr_check(NEW_RUN, None)
NEW_SKIPPED = pr_check(NEW_RUN, "skipped")
NEW_NEUTRAL = pr_check(NEW_RUN, "neutral")


@dataclass(frozen=True)
class RunsCase:
    runs: list[dict[str, object]]
    status: int
    stdout: str
    stderr: str = ""
    workflow_runs: list[dict[str, object]] = field(default_factory=list)


SUPERSEDED_SUITE = 61
NEWER_SUITE = 62
UNLISTED_SUITE = 99
EMPTY_SUITE = 63
PULL_REQUEST_EVENT = "pull_request"


CANCELLED_JOB = actions_check(1, "github.job", "cancelled", SUPERSEDED_SUITE)
NEWER_GREEN_JOB = actions_check(2, "verdict", "success", NEWER_SUITE)
SUPERSEDED_RUN = workflow_run(100, 7, PULL_REQUEST_EVENT, SUPERSEDED_SUITE)
NEWER_RUN = workflow_run(101, 7, PULL_REQUEST_EVENT, NEWER_SUITE)
SONAR_GREEN = other_app_check(3, "Sonar", "success")
CANCELLED_WITHOUT_CHECK_RUNS = workflow_run(101, 7, PULL_REQUEST_EVENT, NEWER_SUITE)
GITHUB_JOB_CANCELLED = (
    "ERROR: pull request #12 has non-successful checks: github.job (cancelled); land only "
    "after every check succeeds\n"
)
NEWER_QUEUED_RUN = workflow_run(101, 7, PULL_REQUEST_EVENT, NEWER_SUITE, status="queued")
NEWER_IN_PROGRESS_RUN = workflow_run(101, 7, PULL_REQUEST_EVENT, NEWER_SUITE, status="in_progress")
WORKFLOW_STILL_RUNNING = (
    "ERROR: pull request #12 has checks still running: workflow-7; wait for every check to "
    "succeed\n"
)


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(RunsCase([OLD_RED, NEW_GREEN], 0, RELEASED), id="old-red-new-green-lands"),
        pytest.param(
            RunsCase(
                [OLD_GREEN, NEW_RED],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: pr-check (failure); land only "
                "after every check succeeds\n",
            ),
            id="old-green-new-red-refuses",
        ),
        pytest.param(
            RunsCase(
                [OLD_RED, NEW_PENDING],
                2,
                "",
                "ERROR: pull request #12 has checks still running: pr-check; wait for every check "
                "to succeed\n",
            ),
            id="old-red-new-pending-waits",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB], 0, RELEASED, "", [SUPERSEDED_RUN, NEWER_RUN]
            ),
            id="a-superseded-runs-cancelled-job-lands",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB], 0, RELEASED, "", [NEWER_RUN, SUPERSEDED_RUN]
            ),
            id="a-superseded-run-listed-after-the-newer-one-lands",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, actions_check(2, "verdict", None, NEWER_SUITE)],
                2,
                "",
                "ERROR: pull request #12 has checks still running: verdict; wait for every check "
                "to succeed\n",
                [SUPERSEDED_RUN, NEWER_RUN],
            ),
            id="a-newer-run-still-running-waits",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, SONAR_GREEN],
                2,
                "",
                WORKFLOW_STILL_RUNNING,
                [SUPERSEDED_RUN, NEWER_QUEUED_RUN],
            ),
            id="a-newer-run-queued-without-check-runs-waits-beside-a-green-status",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB, SONAR_GREEN],
                2,
                "",
                WORKFLOW_STILL_RUNNING,
                [SUPERSEDED_RUN, NEWER_IN_PROGRESS_RUN],
            ),
            id="a-newer-run-in-progress-with-green-checks-waits",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, SONAR_GREEN],
                2,
                "",
                GITHUB_JOB_CANCELLED,
                [SUPERSEDED_RUN, CANCELLED_WITHOUT_CHECK_RUNS],
            ),
            id="a-newer-run-completed-without-check-runs-supersedes-nothing",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB, SONAR_GREEN],
                0,
                RELEASED,
                "",
                [
                    SUPERSEDED_RUN,
                    workflow_run(101, 7, PULL_REQUEST_EVENT, NEWER_SUITE),
                    workflow_run(102, 7, PULL_REQUEST_EVENT, EMPTY_SUITE),
                ],
            ),
            id="a-newest-run-without-check-runs-leaves-the-run-before-it-superseding",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, SONAR_GREEN],
                2,
                "",
                WORKFLOW_STILL_RUNNING,
                [
                    SUPERSEDED_RUN,
                    NEWER_QUEUED_RUN,
                    workflow_run(102, 7, PULL_REQUEST_EVENT, EMPTY_SUITE),
                ],
            ),
            id="a-queued-run-replaced-by-a-run-without-check-runs-still-waits",
        ),
        pytest.param(
            RunsCase([NEWER_GREEN_JOB, SONAR_GREEN], 0, RELEASED, "", [NEWER_IN_PROGRESS_RUN]),
            id="a-lone-running-run-adds-no-pending-check",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: github.job (cancelled); land "
                "only after every check succeeds\n",
                [workflow_run(100, 8, PULL_REQUEST_EVENT, SUPERSEDED_SUITE), NEWER_RUN],
            ),
            id="an-older-run-of-another-workflow-stays-judged",
        ),
        pytest.param(
            RunsCase(
                [CANCELLED_JOB, NEWER_GREEN_JOB],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: github.job (cancelled); land "
                "only after every check succeeds\n",
                [workflow_run(100, 7, "workflow_dispatch", SUPERSEDED_SUITE), NEWER_RUN],
            ),
            id="an-older-run-of-another-event-stays-judged",
        ),
        pytest.param(
            RunsCase(
                [actions_check(1, "build", "failure", UNLISTED_SUITE), SONAR_GREEN],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: build (failure); land only "
                "after every check succeeds\n",
                [NEWER_RUN],
            ),
            id="a-red-run-of-an-unlisted-suite-stays-judged",
        ),
        pytest.param(
            RunsCase(
                [
                    CANCELLED_JOB,
                    NEWER_GREEN_JOB,
                    other_app_check(3, "CodeQL", "failure"),
                ],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: CodeQL (failure); land only "
                "after every check succeeds\n",
                [SUPERSEDED_RUN, NEWER_RUN],
            ),
            id="another-apps-check-stays-judged",
        ),
    ],
)
def test_land_judges_the_check_runs_that_count_on_the_head(
    case: RunsCase,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-56, LANDCMD-103, LANDCMD-104, LANDCMD-105, LANDCMD-45."""
    assert_land_outcome(case, github_clone, bare_remote, monkeypatch, capsys)


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(RunsCase([NEW_SKIPPED], 0, RELEASED), id="skipped-lands"),
        pytest.param(
            RunsCase(
                [NEW_NEUTRAL],
                2,
                "",
                "ERROR: pull request #12 has non-successful checks: pr-check (neutral); land "
                "only after every check succeeds\n",
            ),
            id="neutral-refuses",
        ),
    ],
)
def test_land_reads_a_skipped_check_as_no_failure_and_a_neutral_one_as_failure(
    case: RunsCase,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-06."""
    assert_land_outcome(case, github_clone, bare_remote, monkeypatch, capsys)


def assert_land_outcome(
    case: RunsCase,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:

    def arrange(client: FakeForge, _head: str) -> None:
        readiness = client.readiness_by_number[12]
        checks = checks_client(case.runs, case.workflow_runs).commit_checks(MERGE_COMMIT_SHA)
        client.readiness_by_number[12] = replace(readiness, checks=checks)

    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=arrange)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", landed.landing.head], capsys)

    merge_commit = landed.landing.forge.landings[12].merge_commit
    expected_stdout = case.stdout.format(merged=merge_commit)
    assert (result.status, result.stdout, result.stderr) == (
        case.status,
        expected_stdout,
        case.stderr,
    )
