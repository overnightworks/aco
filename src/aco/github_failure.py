"""What a failed `gh` call means: the one owner of its classification, a rate limit and the
reset time GitHub names for it included."""

import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from http import HTTPStatus

from . import forge, github_head

# For `HTTP 5xx`, gh's combined output names the status
# code but never its class, so any 5xx is matched by digit rather than by an
# enumerated list of codes that would need to grow with the API.
HTTP_SERVER_ERROR_PATTERN = re.compile(r"HTTP 5\d\d")
# gh words a DNS failure `error connecting to <host>` and any other connect failure `dial tcp`;
# an answer with no or a cut-short body ends in `unexpected end of JSON input`.
_TRANSIENT_PATTERN = re.compile(
    HTTP_SERVER_ERROR_PATTERN.pattern
    + r"|connection reset|timeout|error connecting to|dial tcp|unexpected end of JSON input"
)
# gh's own closing message of a rate limit. Anchored at the end of the output, with no quote
# and no line break after the phrase, so that the phrase inside a body, a diff or a JSON answer
# is never read as one.
_RATE_LIMIT_MESSAGE = re.compile(
    r"gh: (?:(?P<secondary>You have exceeded a secondary rate limit)"
    r'|API rate limit (?:already )?exceeded for )[^"\n]*\Z'
)
_TOO_MANY_REQUESTS = "(HTTP 429)"
# GitHub states a limit's reset within its window, an hour; a time further ahead is no reset.
_MAXIMUM_RESET_AHEAD = timedelta(hours=2)
_RESET_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_RESET_HEADER = "x-ratelimit-reset"


class RateLimit(StrEnum):
    """Which limit refused a call; the value is how the sentence names it."""

    GRAPHQL = "GraphQL"
    REST = "REST"
    SEARCH = "search"
    SECONDARY = "secondary"


class Quota(StrEnum):
    """The primary limit a `gh` call spends; the value is how a call record names it."""

    CORE = "core"
    GRAPHQL = "graphql"
    SEARCH = "search"


_REFUSED_LIMIT = {
    Quota.CORE: RateLimit.REST,
    Quota.GRAPHQL: RateLimit.GRAPHQL,
    Quota.SEARCH: RateLimit.SEARCH,
}


def quota_of(command: list[str]) -> Quota:
    """The quota the `gh` command line spends: a GraphQL query and `repo view` spend GraphQL's,
    a search page search's, every other call REST's core."""
    if command[1:3] in (["api", "graphql"], ["repo", "view"]):
        return Quota.GRAPHQL
    if any(argument.startswith("search/") for argument in command):
        return Quota.SEARCH
    return Quota.CORE


def _sentence(limit: RateLimit, resets_at: datetime | None) -> str:
    if limit is RateLimit.SECONDARY:
        tail = "try again in a minute"
    elif resets_at is None:
        tail = "its reset time could not be read"
    else:
        tail = f"it resets at {resets_at.astimezone(UTC).strftime(_RESET_TIME_FORMAT)}"
    return f"GitHub's {limit} rate limit is reached; {tail}"


class RateLimitedError(forge.ForgeRateLimitedError):
    """A call GitHub refused under `limit`, in the sentence of `docs/specs/output.spec.md`
    (OUT-13)."""

    def __init__(self, limit: RateLimit, resets_at: datetime | None = None) -> None:
        super().__init__(_sentence(limit, resets_at), resets_at)
        self.limit = limit


def _rate_limit(decoded: str, quota: Quota) -> RateLimit | None:
    """The limit `decoded` ends with: the secondary one when gh says so or when only an
    HTTP 429 is known, otherwise the limit of the quota the refused call spends."""
    closing = _RATE_LIMIT_MESSAGE.search(decoded)
    if closing is not None:
        return RateLimit.SECONDARY if closing.group("secondary") else _REFUSED_LIMIT[quota]
    return RateLimit.SECONDARY if decoded.endswith(_TOO_MANY_REQUESTS) else None


def is_rate_limited(decoded: str) -> bool:
    """Whether `decoded` ends with a refusal under any rate limit."""
    return _rate_limit(decoded, Quota.CORE) is not None


def nonzero_exit_failure(
    output: str,
    return_code: int,
    purpose: str,
    *,
    quota: Quota = Quota.CORE,
) -> forge.ForgeError:
    """Classify a nonzero `gh api -i` exit from its decoded combined output: the response head,
    when there is one, and the body with gh's own message.

    `gh`'s own exit code never carries the HTTP status, so this reads the
    same prose a human would; the fallback stays an unclassified `ForgeError`
    rather than guessing at retry safety. A rate limit is told first: gh words one
    as a 403 or a 429 too, and a primary limit's reset is the head's own `X-RateLimit-Reset`.
    `quota` is the one the call that failed spends. The type is read from gh's text alone;
    the head's status joins the sentence afterwards (OUT-23).
    """
    head, body = github_head.split_answer(output)
    status = github_head.status(head)
    decoded = body if status is not None else output
    limit = _rate_limit(decoded, quota)
    if limit is not None:
        return RateLimitedError(limit, _reset_time(head, limit))
    sentence = _naming_status(decoded or f"{purpose} failed with exit {return_code}", status)
    if "HTTP 404" in decoded:
        return forge.ForgeNotFoundError(sentence)
    if "HTTP 401" in decoded or "HTTP 403" in decoded:
        return forge.ForgePermissionDeniedError(sentence)
    if _TRANSIENT_PATTERN.search(decoded):
        return forge.ForgeTransientError(sentence)
    return forge.ForgeError(sentence)


def _naming_status(text: str, status: int | None) -> str:
    """`text` behind the error status of the response head, where `text` does not name it: for
    a cut-short answer gh prints only its parse error."""
    if status is None or status < HTTPStatus.BAD_REQUEST or f"HTTP {status}" in text:
        return text
    return f"GitHub answered HTTP {status}: {text}"


def _reset_time(head: list[str], limit: RateLimit) -> datetime | None:
    """The time of the refused response's own `X-RateLimit-Reset` (epoch seconds), `None` for a
    secondary limit, when the head names none, or when it lies more than two hours ahead."""
    answer = github_head.header(head, _RESET_HEADER)
    if limit is RateLimit.SECONDARY or answer is None:
        return None
    if not (answer.isascii() and answer.isdigit()):
        return None
    try:
        reset = datetime.fromtimestamp(int(answer), UTC)
    except OverflowError, OSError, ValueError:
        return None
    return reset if reset <= datetime.now(UTC) + _MAXIMUM_RESET_AHEAD else None
