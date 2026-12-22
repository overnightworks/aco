"""The board's address: the one place that builds the URL `aco serve` prints,
`aco board --url` prints and the `ask` and `step` tools of `aco mcp` return, and
that refuses a text which would publish that URL with its token.

The token and the optional selection ride in the fragment, which a browser
never sends back to the server, so the shell at `PAGE_PATH` needs no token to
answer it (`docs/specs/serve.spec.md` ABRD-10).

The refusal judges the shape alone (`docs/specs/output.spec.md` OUT-22): no
write reads the token file, and a token no longer in force is refused too.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote, urlunsplit

from . import protocol

# Plain HTTP: the board listens on the loopback interface only.
SCHEME = "http"
LOOPBACK_HOST = "127.0.0.1"
PAGE_PATH = "/"
TOKEN_FIELD = "t"  # noqa: S105 - names the fragment field that carries the token and holds no secret
CARD_FIELD = "c"
STEP_FIELD = "s"
# What `secrets.token_urlsafe(32)` writes, or longer.
TOKEN_SHAPE = r"[A-Za-z0-9_-]{43,}"

TOKENED_ADDRESS_REFUSAL = (
    "the text holds the local board's address with its access token; "
    "use the item's own GitHub link, and give the board link only in chat"
)
_TOKENED_ADDRESS = re.compile(
    rf"{SCHEME}://(?:{re.escape(LOOPBACK_HOST)}|localhost)(?::(?a:\d+))?/?#{TOKEN_FIELD}={TOKEN_SHAPE}"
)


@dataclass(frozen=True)
class CardLink:
    """One card of item `item` of `repository` (`owner/repo`), named by its `line`."""

    repository: str
    item: int
    line: int


@dataclass(frozen=True)
class StepLink:
    """The step waiting on item `item` of `repository` (`owner/repo`)."""

    repository: str
    item: int


def board_url(port: int, token: str, selection: CardLink | StepLink | None = None) -> str:
    """`http://127.0.0.1:<port>/#t=<token>`, with the card or step to open appended."""
    fragment = f"{TOKEN_FIELD}={token}"
    if isinstance(selection, CardLink):
        reference = f"{selection.repository}/{selection.item}/{selection.line}"
        fragment += f"&{CARD_FIELD}={quote(reference, safe='/')}"
    elif isinstance(selection, StepLink):
        reference = f"{selection.repository}/{selection.item}"
        fragment += f"&{STEP_FIELD}={quote(reference, safe='/')}"
    return urlunsplit((SCHEME, f"{LOOPBACK_HOST}:{port}", PAGE_PATH, "", fragment))


def holds_tokened_address(text: str) -> bool:
    """Whether `text` holds the board's address with a token."""
    return _TOKENED_ADDRESS.search(text) is not None


def refuse_tokened_address(text: str) -> None:
    """Refuses a `text` about to be written that holds the board's address with a token."""
    if holds_tokened_address(text):
        raise protocol.ClaimError(TOKENED_ADDRESS_REFUSAL)
