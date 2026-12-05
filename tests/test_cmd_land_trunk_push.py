"""What `aco land` reports about a trunk whose commit also carries manual workflow runs."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from cli_fixtures import real_git, run_cli
from github_fixtures import Checks, FakeForge, landed_world
from github_pages import actions_check, checks_client, other_app_check, workflow_run

from aco import forge

pytestmark = pytest.mark.integration


RELEASED = "RELEASED issue #72: landing\nfreed: none\nnext: none\nworktree: removed\n"
PUSH_SUITE = 501
MANUAL_SUITE = 502
NEWER_PUSH_SUITE = 503
PUSH_RUN = workflow_run(1, 7, "push", PUSH_SUITE)
MANUAL_RUN = workflow_run(2, 7, "workflow_dispatch", MANUAL_SUITE)
NEWER_PUSH_RUN = workflow_run(3, 7, "push", NEWER_PUSH_SUITE)


@dataclass(frozen=True)
class TrunkRead:
    check_runs: list[dict[str, object]]
    workflow_runs: list[dict[str, object]] | forge.ForgeError | str
    trunk_line: str = ""


def checks_read_from(read: TrunkRead, sha: str) -> Callable[[bool], Checks]:
    """The adapter's trunk read of `sha`, answered with the `push_only` the caller passes,
    when GitHub gives `read`'s rows."""
    client = checks_client(read.check_runs, read.workflow_runs)

    def reading(push_only: bool) -> Checks:
        try:
            return client.commit_checks(sha, push_only=push_only)
        except forge.ForgeError as error:
            return error

    return reading


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(
            TrunkRead(
                [
                    actions_check(1, "Gate", "failure", MANUAL_SUITE),
                    actions_check(2, "CI", "success", PUSH_SUITE),
                ],
                [MANUAL_RUN, PUSH_RUN],
            ),
            id="a-manual-run-refusal-is-not-red",
        ),
        pytest.param(
            TrunkRead(
                [
                    actions_check(1, "Image", "success", PUSH_SUITE),
                    actions_check(2, "Image", "skipped", MANUAL_SUITE),
                ],
                [PUSH_RUN, MANUAL_RUN],
            ),
            id="a-manual-skipped-job-does-not-hide-the-push-job",
        ),
        pytest.param(
            TrunkRead(
                [
                    actions_check(1, "Image", "failure", PUSH_SUITE),
                    actions_check(2, "Image", "success", MANUAL_SUITE),
                ],
                [PUSH_RUN, MANUAL_RUN],
                "trunk: red at {sha7}: Image (failure)\n",
            ),
            id="a-newer-manual-job-does-not-hide-a-failed-push-job",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                '{"id": 1, "workflow": 7, "name": "CI", "status": "completed", '
                '"suite": 501, "event": null}',
                "trunk: unreadable at {sha7}: GitHub returned a malformed workflow run\n",
            ),
            id="a-workflow-run-without-an-event-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [{"id": 1, "name": "CI", "conclusion": "failure", "suite": "x"}],
                [PUSH_RUN],
                "trunk: unreadable at {sha7}: GitHub returned a malformed check run\n",
            ),
            id="a-malformed-check-suite-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "Image", "failure", PUSH_SUITE)],
                [PUSH_RUN],
                "trunk: red at {sha7}: Image (failure)\n",
            ),
            id="a-failed-push-job-is-red",
        ),
        pytest.param(
            TrunkRead(
                [
                    actions_check(1, "Lint", "failure", PUSH_SUITE),
                    actions_check(2, "CI", "success", NEWER_PUSH_SUITE),
                ],
                [PUSH_RUN, NEWER_PUSH_RUN],
                "trunk: red at {sha7}: Lint (failure)\n",
            ),
            id="an-older-push-run-of-a-workflow-is-still-judged",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "Gate", "failure", MANUAL_SUITE)],
                [],
            ),
            id="a-run-the-workflow-listing-lacks-is-not-judged",
        ),
        pytest.param(
            TrunkRead(
                [other_app_check(1, "CodeQL", "failure")],
                [],
                "trunk: red at {sha7}: CodeQL (failure)\n",
            ),
            id="another-apps-check-counts-without-a-workflow-run",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                forge.ForgeError("rate limited"),
                "trunk: unreadable at {sha7}: rate limited\n",
            ),
            id="an-unreadable-workflow-run-read-is-never-fine",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                "not json",
                "trunk: unreadable at {sha7}: GitHub returned invalid workflow run JSON\n",
            ),
            id="an-undecodable-workflow-run-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                '{"event": "push"}',
                "trunk: unreadable at {sha7}: GitHub returned a malformed workflow run\n",
            ),
            id="a-malformed-workflow-run-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                '{"id": 1, "name": "CI", "status": "completed", "suite": 501, "event": "push"}',
                "trunk: unreadable at {sha7}: GitHub returned a malformed workflow run\n",
            ),
            id="a-workflow-run-without-a-workflow-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                '{"id": true, "workflow": 7, "suite": 501, "event": "push"}',
                "trunk: unreadable at {sha7}: GitHub returned a malformed workflow run\n",
            ),
            id="a-workflow-run-with-a-boolean-id-is-unreadable",
        ),
        pytest.param(
            TrunkRead(
                [actions_check(1, "CI", "success", PUSH_SUITE)],
                "[1]",
                "trunk: unreadable at {sha7}: GitHub returned a malformed workflow run\n",
            ),
            id="a-workflow-run-that-is-no-object-is-unreadable",
        ),
    ],
)
def test_land_judges_the_push_runs_of_the_trunk(
    read: TrunkRead,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LANDCMD-58, LANDCMD-54, LANDCMD-55."""
    first_parent = real_git(github_clone, "rev-parse", "main").stdout.strip()

    def arrange(client: FakeForge, _head: str) -> None:
        client.commit_checks_by_sha[first_parent] = checks_read_from(read, first_parent)

    landed = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=arrange)
    capsys.readouterr()

    result = run_cli(["land", "12", "--head", landed.landing.head], capsys)

    merged = f"merged: {landed.landing.forge.landings[12].merge_commit}\n"
    expected = RELEASED + merged + read.trunk_line.format(sha7=first_parent[:7])
    assert (result.status, result.stdout, result.stderr) == (0, expected, "")
