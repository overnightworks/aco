"""The record of every `gh` call (`docs/specs/github-calls.spec.md`, CALLS-01 to CALLS-16), read
from the real record file with a fake `gh` on `PATH`."""

import contextlib
import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from cli_fixtures import run_cli
from fake_gh import FakeGh, Resource
from github_pages import open_issues
from rate_limit_fixtures import REST_REFUSAL

from aco import (
    file_lock,
    forge,
    github,
    github_calls,
    github_failure,
    github_probe,
    process,
    protocol,
)

pytestmark = pytest.mark.imports_adapter


REPOSITORY = "example/agent-coordination"
ANOTHER_REPOSITORY = "example/other"
READ = ["gh", "api", f"repos/{REPOSITORY}"]
NOT_MODIFIED = b'HTTP/2.0 304 Not Modified\r\nEtag: W/"4f9c"\r\n\r\n'
NO_RATE_LIMIT = b"gh: Not Found (HTTP 404)"
DECLARED_KEYS = (
    "at",
    "command",
    "repository",
    "quota",
    "outcome",
    "pid",
    "started",
    "method",
    "url_template",
    "uncached",
)


@pytest.fixture(autouse=True)
def answering_gh(gh_server: FakeGh) -> None:
    """A `gh` on `PATH` that answers `{}` and exits 0 until a test says otherwise."""
    gh_server.serve("", Resource(output=b"{}"))


def gh_answers(gh: FakeGh, output: bytes, exit_status: int) -> None:
    gh.serve("", Resource(output=output, exit_status=exit_status))


@pytest.fixture
def state_directory(tmp_path: Path) -> Path:
    return tmp_path / "state" / "aco"


def lines_of(directory: Path) -> list[dict[str, object]]:
    record = directory / github_calls.RECORD_FILE
    return [json.loads(line) for line in record.read_text().splitlines()]


def read() -> tuple[str, int]:
    return github.response_command(READ, purpose="a test call", repository=REPOSITORY)


def call(command: list[str] | None = None, repository: str | None = REPOSITORY) -> None:
    """One call through the real hook; a refusal is the caller's business, not the test's."""
    with contextlib.suppress(forge.ForgeError):
        github.response_command(command or READ, purpose="a test call", repository=repository)


@pytest.mark.parametrize(
    ("output", "exit_status", "outcome"),
    [
        pytest.param(b"{}", 0, github_calls.Outcome.ANSWERED, id="answered"),
        pytest.param(
            NOT_MODIFIED, 1, github_calls.Outcome.NOT_MODIFIED, id="304-whatever-gh-exits"
        ),
        pytest.param(NOT_MODIFIED, 0, github_calls.Outcome.NOT_MODIFIED, id="304-exiting-zero"),
        pytest.param(
            REST_REFUSAL.encode(), 1, github_calls.Outcome.RATE_LIMITED, id="rate-limited"
        ),
        pytest.param(NO_RATE_LIMIT, 1, github_calls.Outcome.FAILED, id="other-failure"),
        pytest.param(b"\xff\xfe", 0, github_calls.Outcome.ANSWERED, id="non-utf8-answer"),
    ],
)
def test_a_call_records_how_it_ended(
    gh_server: FakeGh,
    state_directory: Path,
    output: bytes,
    exit_status: int,
    outcome: github_calls.Outcome,
) -> None:
    """Spec: CALLS-04."""
    gh_answers(gh_server, output, exit_status)

    with github_calls.recording(state_directory, "item"):
        call()

    assert [line["outcome"] for line in lines_of(state_directory)] == [outcome]


def test_a_non_utf8_answer_still_raises_after_it_is_recorded(
    gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-01, CALLS-04 -- recording judges the raw answer, before it is decoded."""
    gh_answers(gh_server, b"\xff\xfe", 0)

    with github_calls.recording(state_directory, "item"), pytest.raises(forge.ForgeError):
        read()

    assert len(lines_of(state_directory)) == 1


def test_a_call_that_gives_no_answer_within_its_bounds_records_failed(
    gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-04 -- output past the bound is no answer, and the read raises as before."""
    gh_server.serve("", Resource(flood_bytes=process.MAX_COMMAND_OUTPUT_BYTES + 1))

    with github_calls.recording(state_directory, "item"), pytest.raises(forge.ForgeError):
        read()

    assert [line["outcome"] for line in lines_of(state_directory)] == [github_calls.Outcome.FAILED]


def test_a_gh_that_cannot_be_started_records_nothing(
    monkeypatch: pytest.MonkeyPatch, state_directory: Path
) -> None:
    """Spec: CALLS-01."""
    monkeypatch.setenv("PATH", str(state_directory))

    with github_calls.recording(state_directory, "item"), pytest.raises(protocol.ClaimError):
        github.response_command(READ, purpose="a test call", repository=REPOSITORY)

    assert not (state_directory / github_calls.RECORD_FILE).exists()


@pytest.mark.parametrize(
    ("command", "quota"),
    [
        pytest.param(["gh", "api", "graphql", "-f", "query={x}"], github_failure.Quota.GRAPHQL),
        pytest.param(["gh", "api", "search/issues?q=x"], github_failure.Quota.SEARCH),
        pytest.param(READ, github_failure.Quota.CORE),
    ],
    ids=["graphql", "search", "core"],
)
def test_a_call_records_the_quota_it_spends(
    state_directory: Path, command: list[str], quota: github_failure.Quota
) -> None:
    """Spec: CALLS-05."""
    with github_calls.recording(state_directory, "item"):
        call(command)

    assert [line["quota"] for line in lines_of(state_directory)] == [quota]


def shaped(repository_path: str, *options: str) -> list[str]:
    return ["gh", "api", f"repos/{REPOSITORY}/{repository_path}", *options]


@pytest.mark.parametrize(
    ("command", "method", "url_template"),
    [
        pytest.param(
            shaped(
                "issues?state=closed&sort=created&direction=asc&since=2026-12-02T09:00:00Z&per_page=100"
            ),
            "GET",
            "repos/{}/issues?direction={}&per_page={}&since={}&sort={}&state={}",
            id="closed-listing-keeps-only-parameter-names",
        ),
        pytest.param(
            ["gh", "api", "repositories/123456/issues?state=open&per_page=100&page=2"],
            "GET",
            "repositories/{}/issues?page={}&per_page={}&state={}",
            id="next-page-of-a-listing",
        ),
        pytest.param(
            shaped("git/refs/heads/lane/1218-x", "--method", "DELETE"),
            "DELETE",
            "repos/{}/git/refs/heads/{}",
            id="slashed-branch-is-one-placeholder",
        ),
        pytest.param(
            shaped("issues/7/comments", "--input", "-"),
            "POST",
            "repos/{}/issues/{}/comments",
            id="input-without-method-posts",
        ),
        pytest.param(
            ["gh", "api", "graphql", "-f", "query={x}"],
            "POST",
            "graphql",
            id="graphql-fields-stay-out",
        ),
        pytest.param(
            ["gh", "api", "--method", "GET", "search/issues", "-f", "q=x"],
            "GET",
            "search/issues",
            id="search-fields-stay-out",
        ),
        pytest.param(
            shaped("contents/docs/plan.md?ref=0a1b2c"),
            "GET",
            "repos/{}/contents/{}?ref={}",
            id="file-path-and-ref-reduced",
        ),
        pytest.param(
            [
                "gh",
                "api",
                "-i",
                "-H",
                'If-None-Match: W/"1"',
                f"repos/{REPOSITORY}/issues?state=all&sort=updated&direction=desc&per_page=1",
            ],
            "GET",
            "repos/{}/issues?direction={}&per_page={}&sort={}&state={}",
            id="probe-header-before-path",
        ),
        pytest.param(
            shaped("contents/a?b=c&d=e&ref=0a1b2c"),
            "GET",
            "repos/{}/contents/{}?ref={}&{}={}",
            id="unlisted-names-read-as-one-placeholder",
        ),
        pytest.param(
            shaped("issues?labels=a&labels=b"),
            "GET",
            "repos/{}/issues?labels={}",
            id="repeated-name-reads-once",
        ),
        *[
            pytest.param(
                ["gh", "api", option, "q=repos/x/pulls", f"repos/{REPOSITORY}/issues/7/comments"],
                "POST",
                "repos/{}/issues/{}/comments",
                id=f"field-option-{option.lstrip('-')}-posts-and-its-value-is-not-the-path",
            )
            for option in ("-f", "-F", "--field", "--raw-field")
        ],
        pytest.param(
            shaped("pulls/7/merge"),
            "GET",
            "repos/{}/pulls/{}/merge",
            id="path-words-pulls-merge",
        ),
        pytest.param(
            shaped("actions/runs/9/files"),
            "GET",
            "repos/{}/actions/runs/{}/files",
            id="path-words-actions-runs-files",
        ),
        pytest.param(
            shaped("branches/main/commits/abc/check-runs"),
            "GET",
            "repos/{}/branches/{}/commits/{}/check-runs",
            id="path-words-branches-commits-check-runs",
        ),
        pytest.param(
            shaped("commits/abc/status"),
            "GET",
            "repos/{}/commits/{}/status",
            id="path-word-status",
        ),
        pytest.param(
            shaped("issues/7/dependencies/blocked_by"),
            "GET",
            "repos/{}/issues/{}/dependencies/blocked_by",
            id="path-words-dependencies-blocked-by",
        ),
        pytest.param(
            shaped("issues/7/parent"),
            "GET",
            "repos/{}/issues/{}/parent",
            id="path-word-parent",
        ),
        pytest.param(
            shaped("issues/7/labels"),
            "GET",
            "repos/{}/issues/{}/labels",
            id="path-word-labels",
        ),
        pytest.param(
            shaped("issues/7/events"),
            "GET",
            "repos/{}/issues/{}/events",
            id="path-word-events",
        ),
        pytest.param(
            shaped("rules/branches/main"),
            "GET",
            "repos/{}/rules/branches/{}",
            id="path-words-rules-branches",
        ),
        pytest.param(
            shaped("issues/7/sub_issues"),
            "GET",
            "repos/{}/issues/{}/sub_issues",
            id="path-word-sub-issues",
        ),
        pytest.param(
            shaped("secret-word/another/pulls"),
            "GET",
            "repos/{}/pulls",
            id="segments-outside-the-path-words-reduce-to-one-placeholder",
        ),
        pytest.param(
            shaped("actions/runs?head_sha=0a1b2c&secret-name=x"),
            "GET",
            "repos/{}/actions/runs?head_sha={}&{}={}",
            id="parameter-word-head-sha-kept-and-other-names-reduced",
        ),
    ],
)
def test_a_call_names_its_method_and_url_template(
    state_directory: Path, command: list[str], method: str, url_template: str
) -> None:
    """Spec: CALLS-10, CALLS-11, CALLS-13, CALLS-16."""
    with github_calls.recording(state_directory, "item"):
        call(command)

    assert [
        (line["method"], line["url_template"], line["uncached"])
        for line in lines_of(state_directory)
    ] == [(method, url_template, False)]


def test_the_second_read_of_a_full_last_page_is_marked_uncached(
    gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-12 -- the re-read has the first read's URL, so the flag alone
    tells them apart."""
    gh_server.serve("issues?state=open&per_page=100", Resource(open_issues(range(1, 101))))
    client = github.GitHubForge(github.repository_id(REPOSITORY))

    with github_calls.recording(state_directory, "board"):
        client.list_open_board_issues()

    assert [
        (line["method"], line["url_template"], line["uncached"])
        for line in lines_of(state_directory)
    ] == [
        ("GET", "repos/{}/issues?per_page={}&state={}", False),
        ("GET", "repos/{}/issues?per_page={}&state={}", True),
    ]


def test_a_call_names_the_repository_of_the_component_that_made_it(
    gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-03 -- a forge, a probe and a search."""
    forge_client = github.GitHubForge(github.repository_id(REPOSITORY))
    probe = github_probe.GitHubBoardProbe(github.response_command)
    gh_answers(gh_server, b"main", 0)

    with github_calls.recording(state_directory, "wait"):
        forge_client.default_branch()
        gh_answers(gh_server, b'HTTP/2.0 200 OK\r\nEtag: W/"1"\r\n\r\n[]', 0)
        probe.changed_since(forge.ProbeTarget(ANOTHER_REPOSITORY), None)
        gh_answers(gh_server, REST_REFUSAL.encode(), 1)
        with pytest.raises(forge.ForgeRateLimitedError):
            probe.changed_since(forge.ProbeTarget(ANOTHER_REPOSITORY), None)
        gh_answers(gh_server, b"{}", 0)
        github.bounded_command(["gh", "api", "search/issues?q=x"], purpose="a search")

    assert [line["repository"] for line in lines_of(state_directory)] == [
        REPOSITORY,
        ANOTHER_REPOSITORY,
        ANOTHER_REPOSITORY,
        None,
    ]


def test_every_call_leaves_exactly_one_line_of_the_declared_keys_and_no_secret(
    gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-01, CALLS-02, CALLS-06, CALLS-09, CALLS-15 -- one line per round trip, so the
    lines equal the forge's own `requests`; no value of the call or answer reaches the file."""
    secret = "ghp_secretmarker"
    gh_answers(gh_server, f'{{"token":"{secret}"}}'.encode(), 0)
    client = github.GitHubForge(github.repository_id(REPOSITORY))
    gh_answers(gh_server, f"gh: {secret} (HTTP 404)".encode(), 1)
    leaking = [
        "gh",
        "api",
        f"repos/{REPOSITORY}/contents/{secret}/{secret}.md?ref={secret}&{secret}=1",
        "-f",
        f"field={secret}",
        "-H",
        f"Authorization: token {secret}",
    ]

    with github_calls.recording(state_directory, "item"):
        github.response_command(leaking, purpose="a test call", repository=None)
        with pytest.raises(forge.ForgeNotFoundError):
            client.default_branch()

    lines = lines_of(state_directory)
    first = lines[0]
    assert (len(lines), {tuple(line) for line in lines}) == (
        client.requests + 1,
        {DECLARED_KEYS},
    )
    assert (state_directory / github_calls.RECORD_FILE).read_text().count(secret) == 0
    assert (first["command"], first["pid"]) == ("item", os.getpid())
    for moment in (first["at"], first["started"]):
        assert protocol.RFC3339_TIMESTAMP_PATTERN.fullmatch(str(moment))


def test_a_call_outside_a_recording_leaves_no_file(state_directory: Path) -> None:
    """Spec: CALLS-01 -- library use records nothing."""
    call()

    assert not state_directory.exists()


def test_the_record_is_private_and_made_with_its_missing_directories(
    state_directory: Path,
) -> None:
    """Spec: CALLS-14 -- the file is 0600, a directory it had to create 0700."""
    with github_calls.recording(state_directory, "item"):
        call()

    record = state_directory / github_calls.RECORD_FILE
    assert (record.stat().st_mode & 0o777, state_directory.stat().st_mode & 0o777) == (0o600, 0o700)


def test_a_record_that_cannot_be_written_warns_once_and_costs_the_command_nothing(
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Spec: CALLS-08."""
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the state directory should be")
    gh_answers(gh_server, b"main", 0)

    with github_calls.recording(blocked, "item"):
        answers = [
            github.response_command(READ, purpose="a test call", repository=REPOSITORY)
            for _ in range(3)
        ]

    warnings = capsys.readouterr().err.splitlines()
    assert (
        answers,
        len(warnings),
        warnings[0].startswith("warning: GitHub calls not recorded"),
    ) == (
        [("main", 0)] * 3,
        1,
        True,
    )


def test_a_record_past_the_bound_moves_aside_and_the_next_call_starts_a_fresh_one(
    state_directory: Path,
) -> None:
    """Spec: CALLS-07 -- the older generation is replaced, never kept beside two others."""
    state_directory.mkdir(parents=True)
    record = state_directory / github_calls.RECORD_FILE
    rotated = state_directory / github_calls.ROTATED_FILE
    record.touch()
    os.truncate(record, github_calls.ROTATION_BYTES)
    rotated.write_text("the older generation")

    with github_calls.recording(state_directory, "item"):
        call()
        call()

    fresh = lines_of(state_directory)
    assert (
        rotated.stat().st_size > github_calls.ROTATION_BYTES,
        len(fresh),
        sorted(path.name for path in state_directory.glob("github-calls*.jsonl")),
    ) == (True, 1, sorted([github_calls.RECORD_FILE, github_calls.ROTATED_FILE]))


def test_a_command_prints_the_same_with_a_record_it_can_write_and_one_it_cannot(
    monkeypatch: pytest.MonkeyPatch,
    gh_server: FakeGh,
    capsys: pytest.CaptureFixture[str],
    github_world: Path,
    tmp_path: Path,
) -> None:
    """Spec: CALLS-08, CALLS-09 -- the record changes no command's stdout."""
    gh_answers(gh_server, NO_RATE_LIMIT, 1)
    monkeypatch.chdir(github_world)
    command = ["--repo", REPOSITORY, "item", "show", "7", "--json"]
    writable = tmp_path / "writable"
    unwritable = tmp_path / "unwritable"
    unwritable.write_text("a file where the state directory should be")
    monkeypatch.setenv("XDG_STATE_HOME", str(writable))

    first = run_cli(command, capsys)
    monkeypatch.setenv("XDG_STATE_HOME", str(unwritable))
    second = run_cli(command, capsys)

    recorded = lines_of(writable / "aco")
    assert (first.stdout, first.status) == (second.stdout, second.status)
    assert {line["command"] for line in recorded} == {"item"}


@pytest.mark.parametrize(
    ("exit_status", "outcome"),
    [
        pytest.param(0, github_calls.Outcome.ANSWERED, id="answered"),
        pytest.param(1, github_calls.Outcome.FAILED, id="failed"),
    ],
)
def test_a_repository_discovery_records_a_graphql_call_without_a_repository(
    gh_server: FakeGh,
    state_directory: Path,
    exit_status: int,
    outcome: github_calls.Outcome,
) -> None:
    """Spec: CALLS-03, CALLS-04, CALLS-05 -- discovery is judged on its exit status alone."""
    gh_answers(gh_server, REPOSITORY.encode(), exit_status)

    with github_calls.recording(state_directory, "claim"), contextlib.suppress(protocol.ClaimError):
        github.discover_repository(remote_url="/not/a/github/remote")

    assert [
        (
            line["repository"],
            line["quota"],
            line["outcome"],
            line["method"],
            line["url_template"],
            line["uncached"],
        )
        for line in lines_of(state_directory)
    ] == [(None, github_failure.Quota.GRAPHQL, outcome, None, None, False)]


def test_a_repository_discovery_that_times_out_records_failed(
    monkeypatch: pytest.MonkeyPatch, gh_server: FakeGh, state_directory: Path
) -> None:
    """Spec: CALLS-04."""
    monkeypatch.setattr(github, "GH_TIMEOUT_SECONDS", 0.05)
    gh_server.serve("", Resource(sleep_seconds=30))

    with github_calls.recording(state_directory, "claim"), pytest.raises(protocol.ClaimError):
        github.discover_repository(remote_url="/not/a/github/remote")

    assert [line["outcome"] for line in lines_of(state_directory)] == [github_calls.Outcome.FAILED]


@pytest.fixture
def full_record_changed_under_the_lock(
    monkeypatch: pytest.MonkeyPatch, state_directory: Path
) -> Callable[[Callable[[Path], object]], None]:
    """Arranges a full record and makes `action` run on it once the rotation lock is held, as
    another process would."""
    state_directory.mkdir(parents=True)
    record = state_directory / github_calls.RECORD_FILE
    record.touch()
    os.truncate(record, github_calls.ROTATION_BYTES)
    held = file_lock.held

    def arrange(action: Callable[[Path], object]) -> None:
        @contextlib.contextmanager
        def held_after_another_process_acted(path: Path) -> Iterator[None]:
            with held(path):
                action(record)
                yield

        monkeypatch.setattr(file_lock, "held", held_after_another_process_acted)

    return arrange


def test_a_record_another_process_moved_aside_meanwhile_is_not_moved_again(
    full_record_changed_under_the_lock: Callable[[Callable[[Path], object]], None],
    state_directory: Path,
) -> None:
    """Spec: CALLS-07 -- the size is judged again under the lock, so one generation is never
    renamed twice and the older one lost."""
    full_record_changed_under_the_lock(lambda record: os.truncate(record, 0))

    with github_calls.recording(state_directory, "item"):
        call()

    assert not (state_directory / github_calls.ROTATED_FILE).exists()


def test_a_record_another_process_renamed_away_meanwhile_does_not_stop_recording(
    full_record_changed_under_the_lock: Callable[[Callable[[Path], object]], None],
    state_directory: Path,
) -> None:
    """Spec: CALLS-08 -- a rotation that finds the record already renamed away by another
    process is no failure, so this process keeps recording."""
    full_record_changed_under_the_lock(
        lambda record: record.replace(state_directory / github_calls.ROTATED_FILE)
    )

    with github_calls.recording(state_directory, "item"):
        call()
        call()

    assert len(lines_of(state_directory)) == 1
