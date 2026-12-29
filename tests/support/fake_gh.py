"""The one fake `gh`: a script on `PATH` that serves `gh api <path>` from answers a test sets, as
the GitHub CLI prints them; the answer of a call is the one whose key its arguments contain, the
longest first, and the key "" answers every call. A resource with an ETag answers a request that
sends it with a 304, which `gh` prints as a status line and exits 1 on; a resource that names
a next page is a listing page. A test may give `gh` a notice it writes to standard error on every
call, after what it prints on standard output and before its own closing message. Every call's
arguments are logged for the test to read."""

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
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


def end(status, message=None):
    sys.stdout.flush()
    notice = directory / "notice"
    if notice.exists():
        sys.stderr.write(notice.read_text())
    if message is not None:
        print(message, file=sys.stderr)
    sys.exit(status)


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
    end(1, {not_found!r})
for name, following in answer["then"].items():
    (directory / "answers" / name).write_text(json.dumps(following))
time.sleep(answer["sleep_seconds"])
if answer["failure"] is not None:
    head, text = answer["failure"]
    if asks_head:
        sys.stdout.write(head)
    end(1, text)
if answer["etag"] in conditions:
    if asks_head:
        sys.stdout.write({not_modified!r})
    end(1, {cut_short!r} if jq else "gh: HTTP 304")
if answer["output"] is not None:
    sys.stdout.buffer.write(bytes.fromhex(answer["output"]))
    end(answer["exit_status"])
if answer["flood_bytes"]:
    sys.stdout.buffer.write(b"x" * answer["flood_bytes"])
    end(answer["exit_status"])
body = answer["body"]
if jq is not None:
    body = subprocess.run(
        ["jq", "-cr", jq], input=body, capture_output=True, text=True, check=True
    ).stdout.strip()
if asks_head:
    sys.stdout.write(answer["head"])
sys.stdout.write(body)
end(answer["exit_status"])
"""


@dataclass(frozen=True)
class Resource:
    """What the forge answers for one key: a body behind an ETag, the next page when it is a
    listing page, or the head and the closing text of a refused call. `output` is printed as it is
    and `sleep_seconds` delays every answer; an answer that is neither a refusal nor a 304 exits
    with `exit_status`. Once a call was given this answer, the forge answers each key of `then`
    with its resource, as after a write."""

    body: str = "[]"
    etag: str = ""
    next_path: str | None = None
    failure: tuple[str, str] | None = None
    output: bytes | None = None
    exit_status: int = 0
    flood_bytes: int = 0
    sleep_seconds: float = 0
    then: Mapping[str, Resource] = field(default_factory=dict[str, "Resource"])


def _file_name(path: str) -> str:
    return quote(path, safe="") or "%"


def _answer(path: str, resource: Resource) -> dict[str, object]:
    """The answer file the script reads for `path`."""
    etag = [f"Etag: {resource.etag}"] if resource.etag else []
    return {
        **asdict(resource),
        "path": path,
        "head": listing_head(*etag, next_path=resource.next_path),
        "output": None if resource.output is None else resource.output.hex(),
        "then": {_file_name(key): _answer(key, value) for key, value in resource.then.items()},
    }


@dataclass(frozen=True)
class FakeGh:
    """A `gh` on `PATH` over the resources a test serves."""

    directory: Path

    def serve(self, path: str, resource: Resource) -> None:
        answers = self.directory / "answers"
        answers.mkdir(exist_ok=True)
        (answers / _file_name(path)).write_text(json.dumps(_answer(path, resource)))

    def refuse(self, path: str, status: str, text: str, *headers: str) -> None:
        """`path` answered with `status`, the response `headers` and the closing `text` of
        `gh`'s message."""
        self.serve(path, Resource(failure=(head_block(status, *headers), text)))

    def add_notice(self, text: str) -> None:
        """Every later call writes `text` to standard error, as `gh` writes a hint."""
        (self.directory / "notice").write_text(text)

    def calls(self) -> list[list[str]]:
        log = self.directory / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def calls_to(self, path_end: str) -> list[list[str]]:
        """The calls whose arguments name a path that ends with `path_end`."""
        return [call for call in self.calls() if any(a.endswith(path_end) for a in call)]


def conditions_of(calls: list[list[str]]) -> list[bool]:
    """Whether each call asked with the ETag of a kept answer."""
    return [any(argument.startswith("If-None-Match: ") for argument in call) for call in calls]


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
