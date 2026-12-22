"""`aco wait` without an item over a forge that answers cut short (`docs/specs/wait.spec.md`,
WAIT-29, WAIT-30), through the real entry and the real GitHub probe over a fake `gh` on `PATH`,
with only the forge, the pause and the clock injected."""

import pytest
from board_fixtures import block_dependency, blocked_issue
from cli_fixtures import FROZEN_CLI_NOW, run_cli
from fake_gh import CUT_SHORT, FakeGh, Resource
from github_fixtures import FakeForge, serve_forge
from wait_fixtures import ITEM, OTHER_ITEM, free_item, install, open_reference, waiting_card

from aco import board_wait, cmd_wait, forge_records

FOREIGN = "other/repo"
FOREIGN_BLOCKER = 3
PAUSES_PER_PROBE = int(board_wait.PROBE_SECONDS / cmd_wait.SIGNAL_POLL_SECONDS)
FIRST_PAUSE_AFTER_THE_READ = 5
STILL_WAITING = "WARNING: the board could not be read, still waiting: "
BAD_GATEWAY_HEAD = (
    "HTTP/2.0 502 Bad Gateway\r\n"
    "Content-Type: application/json; charset=utf-8\r\n"
    "X-Github-Request-Id: 8F3A:1B2C:3D4E\r\n"
    "X-Xss-Protection: 0\r\n"
    "\r\n"
)
HEAD_LINES = ("X-Xss-Protection", "HTTP/2.0", "Content-Type")

pytestmark = [pytest.mark.usefixtures("frozen_wait_world"), pytest.mark.integration]


REPOSITORY_NEWEST = "per_page=1"
BLOCKER = f"issues/{FOREIGN_BLOCKER}"


@pytest.fixture
def gh(gh_server: FakeGh) -> FakeGh:
    """The forge's two probed resources: the repository's newest issue and the foreign blocker."""
    gh_server.serve(REPOSITORY_NEWEST, Resource(etag="A"))
    gh_server.serve(BLOCKER, Resource('{"state": "open"}', etag="B"))
    return gh_server


def assert_one_warning_without_a_header_line(stderr: str) -> None:
    assert stderr.startswith(STILL_WAITING)
    assert stderr.count(STILL_WAITING) == 1
    assert not any(line in stderr for line in HEAD_LINES)


@pytest.mark.parametrize("failed_probes", [1, 3], ids=["one-probe", "three-probes"])
def test_a_probe_answered_cut_short_is_one_warning_and_the_wait_goes_on(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    gh: FakeGh,
    failed_probes: int,
) -> None:
    """Spec: WAIT-29, WAIT-30, OUT-23 -- a cut-short 502 warns once, its status and no head line
    however long it lasts; the first probe that answers ends the wait by WAIT-14."""
    client = serve_forge(
        monkeypatch,
        FakeForge(
            board_issues=(waiting_card(),),
            issue_references={ITEM: open_reference(waiting_card().body)},
        ),
    )
    ticks = install(monkeypatch, lambda: 0)

    def fail() -> None:
        gh.serve(REPOSITORY_NEWEST, Resource(etag="A", failure=(BAD_GATEWAY_HEAD, CUT_SHORT)))

    def answer_with_a_new_card() -> None:
        gh.serve(REPOSITORY_NEWEST, Resource(etag="A+"))
        client.board_issues = (waiting_card(), free_item())

    ticks.afterwards[FIRST_PAUSE_AFTER_THE_READ] = fail
    ticks.afterwards[failed_probes * PAUSES_PER_PROBE + FIRST_PAUSE_AFTER_THE_READ] = (
        answer_with_a_new_card
    )
    result = run_cli(["wait"], capsys)
    assert (result.status, result.stdout) == (0, f"ACTIONABLE #{OTHER_ITEM}\n")
    assert result.stderr == f"{STILL_WAITING}GitHub answered HTTP 502: {CUT_SHORT}\n"
    assert_one_warning_without_a_header_line(result.stderr)
    assert len(ticks.pauses) == (failed_probes + 1) * PAUSES_PER_PROBE


def test_a_blocker_answered_with_a_cut_body_is_one_warning_and_the_wait_goes_on(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    gh: FakeGh,
) -> None:
    """Spec: WAIT-29, WAIT-30 -- a 200 whose body does not parse warns once; the next probe
    that shows the blocker closed wakes its dependent."""
    dependent, dependencies = blocked_issue(
        OTHER_ITEM, "Alpha", block_dependency(FOREIGN_BLOCKER, repository=FOREIGN)
    )
    client = serve_forge(
        monkeypatch, FakeForge(board_issues=(dependent,), board_dependencies=dependencies)
    )
    ticks = install(monkeypatch, lambda: 0)

    def cut_the_answer() -> None:
        gh.serve(BLOCKER, Resource('{"sta', etag="B+"))

    def close_the_blocker() -> None:
        gh.serve(BLOCKER, Resource('{"state": "closed"}', etag="B++"))
        client.board_dependencies = {
            OTHER_ITEM: (
                block_dependency(
                    FOREIGN_BLOCKER,
                    repository=FOREIGN,
                    state=forge_records.BlockerState.CLOSED,
                    closed_at=FROZEN_CLI_NOW,
                ),
            )
        }

    ticks.afterwards[FIRST_PAUSE_AFTER_THE_READ] = cut_the_answer
    ticks.afterwards[PAUSES_PER_PROBE + FIRST_PAUSE_AFTER_THE_READ] = close_the_blocker
    result = run_cli(["wait"], capsys)
    assert (result.status, result.stdout) == (0, f"ACTIONABLE #{OTHER_ITEM}\n")
    assert_one_warning_without_a_header_line(result.stderr)
    assert len(ticks.pauses) == 2 * PAUSES_PER_PROBE
