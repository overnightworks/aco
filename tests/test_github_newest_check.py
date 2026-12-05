"""The GitHub adapter's check-run read keeps the newest run of each check name."""

import pytest
from board_fixtures import REPOSITORY
from github_fixtures import MERGE_COMMIT_SHA
from github_pages import checks_client, gh_api_prints, listing_answer

from aco import forge, github

pytestmark = pytest.mark.integration


def run_row(run_id: int, name: str, conclusion: str | None) -> dict[str, object]:
    return {"id": run_id, "name": name, "conclusion": conclusion}


def names_and_conclusions(checks: tuple[forge.CheckRun, ...]) -> list[tuple[str, str | None]]:
    return [(check.name, check.conclusion) for check in checks]


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        pytest.param(
            [
                run_row(122559589457, "pr-check", "failure"),
                run_row(122580424334, "pr-check", "success"),
            ],
            [("pr-check", "success")],
            id="newer-after-older",
        ),
        pytest.param(
            [
                run_row(122580424334, "pr-check", "success"),
                run_row(122559589457, "pr-check", "failure"),
            ],
            [("pr-check", "success")],
            id="newer-before-older",
        ),
        pytest.param(
            [run_row(7, "pr-check", "success"), run_row(9, "pr-check", None)],
            [("pr-check", None)],
            id="newest-still-running",
        ),
        pytest.param(
            [
                run_row(3, "build", "failure"),
                run_row(4, "lint", "success"),
                run_row(5, "build", "success"),
            ],
            [("build", "success"), ("lint", "success")],
            id="other-names-stay",
        ),
    ],
)
def test_check_read_keeps_the_newest_run_of_each_name(
    runs: list[dict[str, object]], expected: list[tuple[str, str | None]]
) -> None:
    """Spec: LANDCMD-56."""
    client = checks_client(runs)

    checks = client.commit_checks(MERGE_COMMIT_SHA)

    assert names_and_conclusions(checks) == expected


def test_check_read_compares_runs_across_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec: LANDCMD-56."""
    monkeypatch.setattr(github, "ISSUES_PER_PAGE", 1)
    client = checks_client([run_row(1, "pr-check", "failure"), run_row(2, "pr-check", "success")])

    checks = client.commit_checks(MERGE_COMMIT_SHA)

    assert names_and_conclusions(checks) == [("pr-check", "success")]


@pytest.mark.parametrize("run_id", [None, "7"])
def test_check_read_refuses_a_run_without_an_integer_id(run_id: object) -> None:
    """Spec: LANDCMD-56."""
    client = checks_client([{"id": run_id, "name": "build", "conclusion": "success"}])

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed check run"):
        client.commit_checks(MERGE_COMMIT_SHA)


def test_check_read_names_a_pending_run_without_a_name_after_its_workflow() -> None:
    """Spec: LANDCMD-104."""
    workflow_runs = {
        "total_count": 2,
        "workflow_runs": [
            {
                "id": 1,
                "workflow_id": 7,
                "name": "ci",
                "event": "pull_request",
                "status": "completed",
                "check_suite_id": 11,
            },
            {
                "id": 2,
                "workflow_id": 7,
                "name": None,
                "event": "pull_request",
                "status": "queued",
                "check_suite_id": 12,
            },
        ],
    }
    check_runs = {
        "total_count": 2,
        "check_runs": [
            {
                "id": 10,
                "name": "build",
                "status": "completed",
                "conclusion": "success",
                "app": {"slug": "github-actions"},
                "check_suite": {"id": 11},
            },
            {
                "id": 20,
                "name": "sonar",
                "status": "completed",
                "conclusion": "success",
                "app": {"slug": "sonarcloud"},
                "check_suite": {"id": 11},
            },
        ],
    }

    def transport(arguments: list[str], *, input_data: bytes | None = None) -> str:
        bodies = {
            "actions/runs": workflow_runs,
            "check-runs": check_runs,
            "/status": {"state": "pending", "total_count": 0},
        }
        body = next(body for path, body in bodies.items() if path in arguments[1])
        return listing_answer(arguments, gh_api_prints(arguments, body))

    client = github.GitHubForge(github.repository_id(REPOSITORY), run=transport)

    checks = client.commit_checks(MERGE_COMMIT_SHA)

    assert names_and_conclusions(checks) == [("sonar", "success"), ("workflow 7", None)]
