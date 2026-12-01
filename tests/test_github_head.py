"""The head of a `gh api -i` answer: its status, its header fields and the body behind it."""

import pytest

from aco import github_head

STATUS_AND_HEADERS: str = 'HTTP/2.0 403 Forbidden\r\nETag: W/"abc"\r\nX-RateLimit-Reset: 1700000000'


def test_an_answer_splits_into_its_head_lines_and_its_body() -> None:
    head, body = github_head.split_answer(f"{STATUS_AND_HEADERS}\r\n\r\n{{}}\n\nclosing")

    assert head == STATUS_AND_HEADERS.split("\r\n")
    assert body == "{}\n\nclosing"


def test_an_answer_without_a_body_is_all_head() -> None:
    head, body = github_head.split_answer(STATUS_AND_HEADERS)

    assert (len(head), body) == (3, "")


@pytest.mark.parametrize(
    ("first_line", "code"),
    [("HTTP/2.0 304 Not Modified", 304), ("HTTP/1.1 429", 429), ("gh: Not Found", None)],
    ids=["http2", "no reason phrase", "no status line"],
)
def test_the_status_is_read_from_the_first_line(first_line: str, code: int | None) -> None:
    assert github_head.status([first_line]) == code


def test_an_empty_head_has_no_status() -> None:
    assert github_head.status([]) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [("etag", 'W/"abc"'), ("x-ratelimit-reset", "1700000000"), ("link", None)],
    ids=["case-insensitive key", "value trimmed", "absent"],
)
def test_a_header_value_is_found_by_its_lowercase_name(name: str, value: str | None) -> None:
    assert github_head.header(STATUS_AND_HEADERS.split("\r\n"), name) == value


def test_the_first_non_empty_value_of_a_repeated_header_wins() -> None:
    assert github_head.header(["HTTP/2.0 200 OK", "Link:", "Link: <x>"], "link") == "<x>"


def test_a_head_block_is_dropped_and_other_output_stays() -> None:
    assert (
        github_head.without_head("HTTP/2.0 404 Not Found\n\nbody\ngh: closing")
        == "body\ngh: closing"
    )
    assert github_head.without_head("gh: no head\n\nrest") == "gh: no head\n\nrest"
