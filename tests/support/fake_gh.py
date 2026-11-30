"""The one fake `gh`: a script on `PATH` that serves `gh api <path>` from answers a test sets, as
the GitHub CLI prints them; the answer of a call is the one whose key its arguments contain, the
longest first, and the key "" answers every call. A resource with an ETag answers a request that
sends it with a 304, which `gh` prints as a status line and exits 1 on; a resource that names
a next page is a listing page. Every call's arguments are logged for the test to read."""

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

import pytest
from github_pages import head_block, listing_head

_NOT_MODIFIED = head_block("304 Not Modified")
CUT_SHORT = "unexpected end of JSON input"
NOT_FOUND = "gh: Not Found (HTTP 404)"

_SCRIPT = """#!{python}
import json, os, subprocess, sys, time
from pathlib import Path

directory = Path(os.environ["FAKE_GH_DIRECTORY"])
arguments = sys.argv[1:]
with (directory / "calls.log").open("a") as log:
    log.write(json.dumps(arguments) + "\\n")
asks_head = "-i" in arguments
jq = arguments[arguments.index("--jq") + 1] if "--jq" in arguments else None
prefix = "If-None-Match: "
conditions = [a.removeprefix(prefix) for a in arguments if a.startswith(prefix)]
answers = [json.loads(file.read_text()) for file in (directory / "answers").glob("*")]
sought = " ".join(arguments)
answer = max(
    (candidate for candidate in answers if candidate["path"] in sought),
    key=lambda candidate: len(candidate["path"]),
    default=None,
)
if answer is None:
    if asks_head:
        sys.stdout.write({not_found_head!r})
        sys.stdout.flush()
    print({not_found!r}, file=sys.stderr)
    sys.exit(1)
time.sleep(answer["sleep_seconds"])
if answer["failure"] is not None:
    head, text = answer["failure"]
    if asks_head:
        sys.stdout.write(head)
        sys.stdout.flush()
    print(text, file=sys.stderr)
    sys.exit(1)
if answer["etag"] in conditions:
    if asks_head:
        sys.stdout.write({not_modified!r})
        sys.stdout.flush()
    print({cut_short!r} if jq else "gh: HTTP 304", file=sys.stderr)
    sys.exit(1)
if answer["output"] is not None:
    sys.stdout.buffer.write(bytes.fromhex(answer["output"]))
    sys.exit(answer["exit_status"])
if answer["flood_bytes"]:
    sys.stdout.buffer.write(b"x" * answer["flood_bytes"])
    sys.exit(answer["exit_status"])
body = answer["body"]
if jq is not None:
    body = subprocess.run(
        ["jq", "-cr", jq], input=body, capture_output=True, text=True, check=True
    ).stdout.strip()
if asks_head:
    sys.stdout.write(answer["head"])
sys.stdout.write(body)
sys.exit(answer["exit_status"])
"""


@dataclass(frozen=True)
class Resource:
    """What the forge answers for one key: a body behind an ETag, the next page when it is a
    listing page, or the head and the closing text of a refused call. `output` is printed as it is
    and `sleep_seconds` delays every answer; an answer that is neither a refusal nor a 304 exits
    with `exit_status`."""

    body: str = "[]"
    etag: str = ""
    next_path: str | None = None
    failure: tuple[str, str] | None = None
    output: bytes | None = None
    exit_status: int = 0
    flood_bytes: int = 0
    sleep_seconds: float = 0


@dataclass(frozen=True)
class FakeGh:
    """A `gh` on `PATH` over the resources a test serves."""

    directory: Path

    def serve(self, path: str, resource: Resource) -> None:
        answers = self.directory / "answers"
        answers.mkdir(exist_ok=True)
        etag = [f"Etag: {resource.etag}"] if resource.etag else []
        head = listing_head(*etag, next_path=resource.next_path)
        answer = {**asdict(resource), "path": path, "head": head}
        answer["output"] = None if resource.output is None else resource.output.hex()
        (answers / (quote(path, safe="") or "%")).write_text(json.dumps(answer))

    def refuse(self, path: str, status: str, text: str) -> None:
        """`path` answered with `status` and the closing `text` of `gh`'s message."""
        self.serve(path, Resource(failure=(head_block(status), text)))

    def serve_reset(self, reset: str | int) -> None:
        """REST's `rate_limit` read answered with `reset` as the core limit's reset."""
        self.serve("rate_limit", Resource(json.dumps({"resources": {"core": {"reset": reset}}})))

    def serve_graphql_reset(self, reset: str) -> None:
        """GraphQL's `rateLimit` query answered with `reset` as its `resetAt`."""
        answer = {"data": {"rateLimit": {"resetAt": reset}}}
        self.serve("rateLimit", Resource(json.dumps(answer)))

    def calls(self) -> list[list[str]]:
        log = self.directory / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def calls_to(self, path_end: str) -> list[list[str]]:
        """The calls whose arguments name a path that ends with `path_end`."""
        return [call for call in self.calls() if any(a.endswith(path_end) for a in call)]


def install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeGh:
    shims = tmp_path / "gh-bin"
    shims.mkdir()
    directory = tmp_path / "gh-world"
    directory.mkdir()
    script = shims / "gh"
    script.write_text(
        _SCRIPT.format(
            python=sys.executable,
            not_found_head=head_block("404 Not Found"),
            not_found=NOT_FOUND,
            not_modified=_NOT_MODIFIED,
            cut_short=CUT_SHORT,
        )
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_DIRECTORY", str(directory))
    return FakeGh(directory)


@pytest.fixture
def gh_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeGh:
    return install(monkeypatch, tmp_path)
