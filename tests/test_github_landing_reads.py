"""The adapter reads one pull request as a landing: the same request whether it asks if the
number is a pull request, reads it for its facts or re-reads it after a file listing. The GitHub
CLI is the only fake."""

import json

import pytest
from board_fixtures import REPOSITORY
from github_pages import api_head, api_pull_request, paged_listing

from aco import forge, github, github_pull_requests

pytestmark = pytest.mark.integration


NUMBER = 12
MOVED_HEAD = "b" * 40
REPOSITORY_ID = github.repository_id(REPOSITORY)
LANDING_REQUEST = github_pull_requests.landing_request(REPOSITORY_ID, NUMBER)


def pull_request_client(
    *answers: object, files: list[object] | None = None
) -> tuple[github.GitHubForge, list[list[str]]]:
    """An adapter whose `gh` answers each landing request with the next of `answers`, raising an
    answer that is a failure, and the files listing with `files`; every request is recorded."""
    calls: list[list[str]] = []
    pending = iter(answers)

    def run(arguments: list[str], *, input_data: bytes | None = None) -> str:
        calls.append(arguments)
        if arguments != LANDING_REQUEST:
            return paged_listing(arguments, files or [])
        answer = next(pending)
        if isinstance(answer, forge.ForgeError):
            raise answer
        return json.dumps(answer)

    return github.GitHubForge(REPOSITORY_ID, run=run), calls


def test_a_number_that_is_a_pull_request_is_found_by_the_request_landing_sends() -> None:
    client, calls = pull_request_client(
        api_pull_request(changed_files=3), api_pull_request(changed_files=3)
    )

    found = client.find_landing(NUMBER)

    assert (found == client.landing(NUMBER), calls) == (True, [LANDING_REQUEST] * 2)


def test_a_number_that_is_no_pull_request_is_not_found() -> None:
    client, _ = pull_request_client(forge.ForgeNotFoundError("gh: Not Found (HTTP 404)"))

    assert client.find_landing(NUMBER) is None


def test_a_failed_search_for_a_pull_request_refuses_as_the_failure_it_is() -> None:
    client, _ = pull_request_client(forge.ForgeRateLimitedError("gh: rate limit exceeded"))

    with pytest.raises(forge.ForgeRateLimitedError):
        client.find_landing(NUMBER)


def test_a_malformed_pull_request_refuses_instead_of_reading_as_not_found() -> None:
    client, _ = pull_request_client(api_pull_request(changed_files=-1))

    with pytest.raises(forge.ForgeMalformedResponseError) as refusal:
        client.find_landing(NUMBER)

    assert str(refusal.value) == github.MALFORMED_PULL_REQUEST


def test_the_listing_is_bracketed_by_the_read_of_the_pull_request_and_a_re_read_of_it() -> None:
    client, calls = pull_request_client(
        api_pull_request(changed_files=1),
        api_pull_request(head=api_head(sha=MOVED_HEAD), changed_files=2),
        files=[{"filename": "uv.lock"}],
    )
    detail = client.landing(NUMBER)

    changes = client.pull_request_changes(detail)

    assert (changes.before, changes.after, calls[0], calls[-1]) == (
        forge.ListingReading(detail.head_sha, 1),
        forge.ListingReading(MOVED_HEAD, 2),
        LANDING_REQUEST,
        LANDING_REQUEST,
    )


@pytest.mark.parametrize(
    ("rows", "pages"),
    [
        pytest.param([{"filename": "uv.lock"}], 1, id="one-page"),
        pytest.param([{"filename": f"file-{index}"} for index in range(150)], 2, id="two-pages"),
        pytest.param([], 1, id="empty-listing"),
    ],
)
def test_the_listing_reads_every_page_between_the_two_pull_request_reads(
    rows: list[object], pages: int
) -> None:
    client, calls = pull_request_client(api_pull_request(), api_pull_request(), files=rows)
    detail = client.landing(NUMBER)

    changes = client.pull_request_changes(detail)

    assert (len(changes.files), calls[0], calls[-1]) == (
        len(rows),
        LANDING_REQUEST,
        LANDING_REQUEST,
    )
    assert LANDING_REQUEST not in calls[1:-1]
    assert len(calls[1:-1]) == pages


def test_a_renamed_file_names_its_previous_path() -> None:
    renamed = {"filename": "new.lock", "previous_filename": "old.lock", "status": "renamed"}
    client, _ = pull_request_client(api_pull_request(), api_pull_request(), files=[renamed])
    detail = client.landing(NUMBER)

    changes = client.pull_request_changes(detail)

    assert changes.files == (forge.ChangedFile("new.lock", "old.lock"),)


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([False], id="row-not-an-object"),
        pytest.param([{"filename": ""}], id="empty-filename"),
        pytest.param([dict[str, object]()], id="missing-filename"),
        pytest.param([{"filename": 1}], id="non-string-filename"),
        pytest.param([{"filename": "uv.lock", "status": "renamed"}], id="rename-without-previous"),
        pytest.param([{"filename": "uv.lock", "previous_filename": ""}], id="empty-previous"),
        pytest.param([{"filename": "uv.lock", "previous_filename": 1}], id="non-string-previous"),
        pytest.param([{"filename": "uv.lock"}] * 2, id="duplicate-files"),
    ],
)
def test_the_listing_refuses_a_file_it_cannot_read(rows: list[object]) -> None:
    client, _ = pull_request_client(api_pull_request(), api_pull_request(), files=rows)
    detail = client.landing(NUMBER)

    with pytest.raises(forge.ForgeMalformedResponseError):
        client.pull_request_changes(detail)
