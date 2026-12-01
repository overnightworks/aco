"""The response store (`specs/github-responses.spec.md`): the answer of every plain GitHub REST
read is kept on this machine and asked for again with its ETag, through the real `gh` boundary
over the one fake `gh`. The store never answers without asking GitHub."""

import json
import os
import stat
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fake_gh import FakeGh, Resource
from github_pages import head_block
from rate_limit_fixtures import REST_REFUSAL

from aco import forge, github, github_calls, github_probe, github_responses

REPOSITORY = github.repository_id("example/agent-coordination")
DEFAULT_BRANCH_READ = f"repos/{REPOSITORY}"
SIBLING_READ = f"repos/{REPOSITORY}/issues/7"
CONDITION = "If-None-Match: {}"
TOKEN = "ghp_sentinel_token_value"
DAY = 24 * 3600


def main_branch(name: str = "main", etag: str = "E1") -> Resource:
    return Resource(json.dumps({"default_branch": name}), etag=etag)


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    return tmp_path / "cache"


@pytest.fixture
def store(cache: Path) -> Iterator[Path]:
    """The directory of the kept answers while the store is on."""
    with github_responses.keeping(cache):
        yield cache / github_responses.STORE_DIRECTORY


def entries_of(store: Path) -> list[Path]:
    return sorted(store.glob(f"*{github_responses.ENTRY_SUFFIX}")) if store.exists() else []


def default_branch() -> str:
    return github.GitHubForge(REPOSITORY).default_branch()


def conditions_of(calls: list[list[str]]) -> list[bool]:
    """Whether each call sent a condition of one of the test's tags."""
    return [any(argument.startswith("If-None-Match: ") for argument in call) for call in calls]


def test_a_read_is_kept_privately_and_the_next_asks_with_its_etag(
    gh_server: FakeGh, store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec: RESPONSES-01, RESPONSES-02, RESPONSES-09."""
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())

    branches = [default_branch(), default_branch()]

    kept = entries_of(store)
    assert branches == ["main", "main"]
    assert [CONDITION.format("E1") in call for call in gh_server.calls()] == [False, True]
    assert len(kept) == 1
    assert (stat.S_IMODE(store.stat().st_mode), stat.S_IMODE(kept[0].stat().st_mode)) == (
        0o700,
        0o600,
    )
    assert TOKEN not in kept[0].read_text()


def test_an_existing_store_directory_keeps_its_mode(gh_server: FakeGh, cache: Path) -> None:
    """Spec: RESPONSES-09."""
    directory = cache / github_responses.STORE_DIRECTORY
    directory.mkdir(parents=True)
    directory.chmod(0o755)
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())

    with github_responses.keeping(cache):
        default_branch()

    (kept,) = entries_of(directory)
    assert (stat.S_IMODE(directory.stat().st_mode), stat.S_IMODE(kept.stat().st_mode)) == (
        0o755,
        0o600,
    )


def test_a_changed_answer_replaces_the_kept_one(gh_server: FakeGh, store: Path) -> None:
    """Spec: RESPONSES-03."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch("trunk", "E2"))

    branches = [default_branch(), default_branch()]

    assert branches == ["trunk", "trunk"]
    assert [CONDITION.format("E2") in call for call in gh_server.calls()[1:]] == [False, True]
    assert len(entries_of(store)) == 1


def test_a_read_without_the_store_asks_unconditionally_and_answers_the_same(
    gh_server: FakeGh,
) -> None:
    """Spec: RESPONSES-04 -- the store only changes which calls GitHub bills; the head the call
    asked for on the caller's behalf is not part of the answer."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())

    branch = default_branch()

    assert branch == "main"
    assert conditions_of(gh_server.calls()) == [False]
    assert gh_server.calls()[0].count("-i") == 1


def test_every_round_trip_counts_as_a_request(gh_server: FakeGh, store: Path) -> None:
    """Spec: RESPONSES-16."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    client = github.GitHubForge(REPOSITORY)

    branches = [client.default_branch(), client.default_branch()]

    assert (branches, client.requests) == (["main", "main"], 2)


def test_a_304_is_recorded_as_not_modified(gh_server: FakeGh, store: Path, tmp_path: Path) -> None:
    """Spec: RESPONSES-17."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    client = github.GitHubForge(REPOSITORY)
    record = tmp_path / "record"

    with github_calls.recording(record, "test"):
        client.default_branch()
        client.default_branch()

    outcomes = [
        json.loads(line)["outcome"]
        for line in (record / github_calls.RECORD_FILE).read_text().splitlines()
    ]
    assert outcomes == [github_calls.Outcome.ANSWERED, github_calls.Outcome.NOT_MODIFIED]


def rewritten(**changes: object) -> Callable[[Path], None]:
    def damage(entry: Path) -> None:
        fields = json.loads(entry.read_text())
        entry.write_text(json.dumps({**fields, **changes}))

    return damage


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda entry: entry.write_text("{"), id="cut-short"),
        pytest.param(lambda entry: entry.write_text("[]"), id="not-an-object"),
        pytest.param(rewritten(key="another/key"), id="foreign-key"),
        pytest.param(rewritten(version=0), id="old-format"),
        pytest.param(rewritten(digest="0" * 64), id="wrong-digest"),
        pytest.param(rewritten(output=7), id="wrong-type"),
    ],
)
def test_a_damaged_entry_is_read_again_unconditionally_replaced_and_warned_about_once(
    gh_server: FakeGh,
    store: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], None],
) -> None:
    """Spec: RESPONSES-05."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()
    damage(entries_of(store)[0])

    branches = [default_branch(), default_branch(), default_branch()]

    assert branches == ["main", "main", "main"]
    assert conditions_of(gh_server.calls()) == [False, False, True, True]
    assert capsys.readouterr().err.count("damaged") == 1


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["api", "-X", "POST", SIBLING_READ], id="method"),
        pytest.param(["api", SIBLING_READ, "-f", "title=x"], id="field"),
        pytest.param(
            ["api", SIBLING_READ, "-H", "Accept: application/vnd.github+json"], id="header"
        ),
        pytest.param(["api", SIBLING_READ, "--input", "-"], id="input"),
        pytest.param(["api", SIBLING_READ, "--paginate"], id="paginate"),
        pytest.param(["api", SIBLING_READ, "-i", "-i"], id="repeated-head-option"),
        pytest.param(["api", SIBLING_READ, DEFAULT_BRANCH_READ], id="two-paths"),
        pytest.param(["api", "graphql", "-f", "query=x"], id="graphql"),
        pytest.param(["api", "graphql", "-i", "-f", "query=x"], id="graphql-asking-for-the-head"),
        pytest.param(["api", "search/issues?q=x"], id="search"),
        pytest.param(["api", SIBLING_READ, "--jq"], id="filter-without-a-value"),
    ],
)
def test_only_a_plain_read_of_one_path_is_kept(
    gh_server: FakeGh, store: Path, arguments: list[str]
) -> None:
    """Spec: RESPONSES-06 -- any other call keeps nothing and runs as it was given, with the
    one `-i` every `gh api` call carries."""
    for path in (SIBLING_READ, DEFAULT_BRANCH_READ, "graphql", "search/issues?q=x"):
        gh_server.serve(path, main_branch())

    for _ in range(2):
        github.response_command(["gh", *arguments], purpose="a test call")

    without_head = [argument for argument in arguments if argument != "-i"]
    assert [[a for a in sent if a != "-i"] for sent in gh_server.calls()] == [without_head] * 2
    assert [sent.count("-i") for sent in gh_server.calls()] == [max(arguments.count("-i"), 1)] * 2
    assert entries_of(store) == []


def test_an_unusable_store_runs_the_command_unchanged_and_warns_once(
    gh_server: FakeGh, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: RESPONSES-07."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    blocked = tmp_path / "a-file"
    blocked.write_text("")

    with github_responses.keeping(blocked):
        branches = [default_branch(), default_branch()]

    assert branches == ["main", "main"]
    assert conditions_of(gh_server.calls()) == [False, False]
    assert capsys.readouterr().err.count("not kept") == 1


def age(path: Path, seconds: float) -> None:
    moment = time.time() - seconds
    os.utime(path, (moment, moment))


@pytest.mark.parametrize(
    ("marker_age_days", "unread_entry_is_removed"),
    [
        pytest.param(2, True, id="the-day-has-passed"),
        pytest.param(0.5, False, id="pruned-within-the-day"),
    ],
)
def test_an_entry_unread_for_a_week_and_a_stale_temporary_file_are_pruned_once_a_day(
    gh_server: FakeGh,
    cache: Path,
    marker_age_days: float,
    unread_entry_is_removed: bool,
) -> None:
    """Spec: RESPONSES-10."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    gh_server.serve(SIBLING_READ, main_branch())
    directory = cache / github_responses.STORE_DIRECTORY
    with github_responses.keeping(cache):
        default_branch()
    (unread,) = entries_of(directory)
    stale = directory / f"{github_responses.whole_file.TEMPORARY_PREFIX}old"
    fresh = directory / f"{github_responses.whole_file.TEMPORARY_PREFIX}new"
    stale.write_text("")
    fresh.write_text("")
    for path, days in (
        (unread, 8),
        (stale, 1 / 12),
        (directory / github_responses.PRUNE_MARKER, marker_age_days),
    ):
        age(path, days * DAY)

    with github_responses.keeping(cache):
        github.response_command(["gh", "api", SIBLING_READ, "--jq", ".default_branch"], purpose="x")

    assert unread.exists() is not unread_entry_is_removed
    assert (stale.exists(), fresh.exists()) == (not unread_entry_is_removed, True)


def test_a_304_renews_the_entry_so_that_a_read_entry_is_not_pruned(
    gh_server: FakeGh, store: Path
) -> None:
    """Spec: RESPONSES-10."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()
    (entry,) = entries_of(store)
    age(entry, 6 * DAY)

    default_branch()

    assert time.time() - entry.stat().st_mtime < DAY


@pytest.mark.parametrize(
    ("failure", "warnings"),
    [
        pytest.param(FileNotFoundError, 0, id="an-entry-a-concurrent-prune-removed-counts-as-cold"),
        pytest.param(PermissionError, 1, id="a-refused-renewal-leaves-the-store-unusable"),
    ],
)
def test_a_failed_renewal_never_changes_the_answer(
    gh_server: FakeGh,
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: type[OSError],
    warnings: int,
) -> None:
    """Spec: RESPONSES-07, RESPONSES-11."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()

    def fail(*_arguments: object) -> None:
        raise failure

    monkeypatch.setattr(os, "utime", fail)

    branches = [default_branch(), default_branch()]

    assert branches == ["main", "main"]
    assert capsys.readouterr().err.count("not kept") == warnings


def test_an_entry_that_cannot_be_read_leaves_the_store_unusable_and_the_answer_unchanged(
    gh_server: FakeGh, store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: RESPONSES-07."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()
    (entry,) = entries_of(store)
    entry.unlink()
    entry.mkdir()

    branches = [default_branch(), default_branch()]

    assert branches == ["main", "main"]
    assert conditions_of(gh_server.calls()) == [False, False, False]
    assert capsys.readouterr().err.count("not kept") == 1


def test_an_answer_that_cannot_be_kept_leaves_the_store_unusable_and_the_answer_unchanged(
    gh_server: FakeGh,
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: RESPONSES-07."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())

    def fail(*_arguments: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)

    branches = [default_branch(), default_branch()]

    assert branches == ["main", "main"]
    assert (entries_of(store), capsys.readouterr().err.count("disk full")) == ([], 1)


def test_two_damaged_entries_are_warned_about_once(
    gh_server: FakeGh, store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: RESPONSES-05."""
    for path in (DEFAULT_BRANCH_READ, SIBLING_READ):
        gh_server.serve(path, main_branch())
        github.response_command(["gh", "api", path], purpose="a test call")
    for entry in entries_of(store):
        entry.write_text("{")

    for path in (DEFAULT_BRANCH_READ, SIBLING_READ):
        github.response_command(["gh", "api", path], purpose="a test call")

    assert capsys.readouterr().err.count("damaged") == 1


def test_an_answer_that_is_not_text_is_left_to_the_caller_s_own_refusal(store: Path) -> None:
    """Spec: RESPONSES-04."""
    exchange = github_responses.begin(["gh", "api", DEFAULT_BRANCH_READ])

    assert exchange.finish(0, b"\xff\xfe") == (0, b"\xff\xfe")


@pytest.mark.parametrize("asks_head", [True, False], ids=["with-head", "without-head"])
def test_a_refused_read_returns_what_gh_printed_with_its_head_whether_it_was_asked_or_not(
    gh_server: FakeGh, store: Path, asks_head: bool
) -> None:
    """Spec: RESPONSES-04 -- a refusal keeps its head, which names a limit's reset."""
    gh_server.refuse(DEFAULT_BRANCH_READ, "404 Not Found", "gh: Not Found (HTTP 404)")
    command = ["gh", "api", DEFAULT_BRANCH_READ, *(["-i"] if asks_head else [])]

    printed, exit_status = github.response_command(command, purpose="a test call")

    assert (printed.startswith("HTTP/"), exit_status) == (True, 1)
    assert "gh: Not Found (HTTP 404)" in printed


@pytest.mark.parametrize(
    ("closing", "status", "error"),
    [
        pytest.param(
            "gh: Not Found (HTTP 404)", "404 Not Found", forge.ForgeNotFoundError, id="404"
        ),
        pytest.param(
            "gh: Server Error (HTTP 502)", "502 Bad Gateway", forge.ForgeTransientError, id="5xx"
        ),
        pytest.param(REST_REFUSAL, "403 Forbidden", forge.ForgeRateLimitedError, id="rate-limited"),
    ],
)
def test_a_refusal_of_a_conditional_read_is_the_refusal_the_read_has_without_the_store(
    gh_server: FakeGh, store: Path, closing: str, status: str, error: type[forge.ForgeError]
) -> None:
    """Spec: RESPONSES-04, RESPONSES-12 -- a kept answer never stands in for a refused ask."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    default_branch()
    gh_server.serve(DEFAULT_BRANCH_READ, Resource(failure=(head_block(status), closing)))

    with pytest.raises(error):
        default_branch()

    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    assert (default_branch(), len(entries_of(store))) == ("main", 1)


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["--jq", ".default_branch"], id="a-filtered-read"),
        pytest.param([], id="a-whole-body-read"),
        pytest.param(["-i", "--jq", ".default_branch"], id="a-filtered-read-with-its-head"),
        pytest.param(["-i"], id="a-whole-body-read-with-its-head"),
    ],
)
def test_a_304_answers_a_caller_as_the_200_did_and_one_without_head_gets_the_body_alone(
    gh_server: FakeGh, store: Path, arguments: list[str]
) -> None:
    """Spec: RESPONSES-02, RESPONSES-04."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())
    command = ["gh", "api", DEFAULT_BRANCH_READ, *arguments]

    answers = [github.response_command(command, purpose="a test call") for _ in range(3)]

    first, second, third = answers
    assert first == second == third
    assert first[1] == 0
    assert first[0].startswith("HTTP/") is ("-i" in arguments)
    assert conditions_of(gh_server.calls()) == [False, True, True]


def test_an_answer_asked_with_its_head_but_without_a_status_line_fails_loud(
    store: Path,
) -> None:
    """Spec: RESPONSES-13."""
    exchange = github_responses.begin(["gh", "api", DEFAULT_BRANCH_READ, "-i"])

    with pytest.raises(forge.ForgeMalformedResponseError, match="without a header"):
        exchange.finish(0, b'{"default_branch":"main"}')


def test_two_readers_of_one_key_leave_one_whole_entry(gh_server: FakeGh, store: Path) -> None:
    """Spec: RESPONSES-08."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch())

    with ThreadPoolExecutor(max_workers=8) as pool:
        branches = list(pool.map(lambda _: default_branch(), range(8)))

    kept_again = default_branch()

    assert (branches, kept_again) == (["main"] * 8, "main")
    leftovers = [path for path in store.iterdir() if path.name != github_responses.PRUNE_MARKER]
    assert leftovers == entries_of(store)
    assert len(leftovers) == 1
    assert conditions_of(gh_server.calls())[-1] is True


def test_the_probe_s_first_read_may_be_kept_and_its_later_reads_carry_their_own_condition(
    gh_server: FakeGh, store: Path
) -> None:
    """Spec: RESPONSES-06 -- the probe's reads that carry a header of their own pass through."""
    gh_server.serve("per_page=1", Resource("[]", etag="E1"))
    probe = github_probe.GitHubBoardProbe(github.response_command)
    target = forge.ProbeTarget(REPOSITORY.path)

    answers = [
        probe.changed_since(target, None),
        probe.changed_since(target, None),
        probe.changed_since(target, "E1"),
    ]

    calls = gh_server.calls()
    assert [(answer.changed, answer.token) for answer in answers] == [
        (True, "E1"),
        (True, "E1"),
        (False, "E1"),
    ]
    assert conditions_of(calls) == [False, True, True]
    assert [call.count("-H") for call in calls] == [0, 1, 1]


def sub_issues(numbers: range) -> str:
    rows = [
        {
            "number": number,
            "repository_url": f"https://api.github.com/repos/{REPOSITORY}",
            "state": "open",
            "title": "T",
        }
        for number in numbers
    ]
    return json.dumps(rows)


def test_a_full_last_page_that_gained_a_row_is_found_and_its_re_read_answer_is_kept(
    gh_server: FakeGh, store: Path
) -> None:
    """Spec: RESPONSES-14 -- the matrix row "a full last page gains a row, and the walk returns
    it"; the kept head of the full page names no next page."""
    first, second = "sub_issues?per_page=100", "sub_issues?per_page=100&page=2"
    next_path = f"repos/{REPOSITORY}/issues/79/{second}"
    gh_server.serve(first, Resource(sub_issues(range(1, 101)), etag="P1"))
    client = github.GitHubForge(REPOSITORY)
    walk = client.list_children(79)
    gh_server.serve(first, Resource(sub_issues(range(1, 101)), etag="P1", next_path=next_path))
    gh_server.serve(second, Resource(sub_issues(range(101, 102)), etag="P2"))

    again = client.list_children(79)
    calls_before = len(gh_server.calls_to(first))
    third = client.list_children(79)

    assert (len(walk), len(again), len(third)) == (100, 101, 101)
    assert len(gh_server.calls_to(first)) - calls_before == 1


def test_an_answer_without_an_etag_is_not_kept(gh_server: FakeGh, store: Path) -> None:
    """Spec: RESPONSES-01 -- a kept answer needs the tag that lets GitHub confirm it."""
    gh_server.serve(DEFAULT_BRANCH_READ, main_branch(etag=""))

    branches = [default_branch(), default_branch()]

    assert (branches, entries_of(store)) == (["main", "main"], [])
