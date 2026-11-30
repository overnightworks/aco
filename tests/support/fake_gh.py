"""The one fake `gh`: a script on `PATH` that serves `gh api <path>` from answers a test sets, as
the GitHub CLI prints them; the answer of a path is the one whose key the path ends with, the
longest first. A resource with an ETag answers a request that sends it with a 304,
which `gh` prints as a status line and exits 1 on; a resource that names a next page is a listing
page. Every call's arguments are logged for the test to read."""

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote, unquote

import pytest
from github_pages import head_block

from aco import github_paging

_NOT_MODIFIED = head_block("304 Not Modified")
CUT_SHORT = "unexpected end of JSON input"
NOT_FOUND = "gh: Not Found (HTTP 404)"

_SCRIPT = """#!{python}
import json, os, subprocess, sys
from pathlib import Path
from urllib.parse import unquote

directory = Path(os.environ["FAKE_GH_DIRECTORY"])
arguments = sys.argv[1:]
with (directory / "calls.log").open("a") as log:
    log.write(json.dumps(arguments) + "\\n")
option_values = {{arguments[i + 1] for i, a in enumerate(arguments) if a in ("-H", "--jq")}}
path = next(a for a in arguments[1:] if not a.startswith("-") and a not in option_values)
asks_head = "-i" in arguments
jq = arguments[arguments.index("--jq") + 1] if "--jq" in arguments else None
conditions = [a.removeprefix("If-None-Match: ") for a in arguments if a.startswith("If-None-Match: ")]
served = [file for file in (directory / "answers").glob("*") if path.endswith(unquote(file.name))]
answer_file = max(served, key=lambda file: len(file.name), default=None)
if answer_file is None:
    if asks_head:
        sys.stdout.write({not_found_head!r})
        sys.stdout.flush()
    print({not_found!r}, file=sys.stderr)
    sys.exit(1)
answer = json.loads(answer_file.read_text())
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
body = answer["body"]
if jq is not None:
    body = subprocess.run(
        ["jq", "-cr", jq], input=body, capture_output=True, text=True, check=True
    ).stdout.strip()
if asks_head:
    lines = ["HTTP/2.0 200 OK", "Content-Type: application/json; charset=utf-8"]
    if answer["etag"]:
        lines.append("Etag: " + answer["etag"])
    if answer["next_path"]:
        lines.append('Link: <' + {origin!r} + answer["next_path"] + '>; rel="next"')
    sys.stdout.write("\\r\\n".join(lines) + "\\r\\n\\r\\n")
sys.stdout.write(body)
"""


@dataclass(frozen=True)
class Resource:
    """What the forge answers for one path: a body behind an ETag, the next page when it is a
    listing page, or the head and the closing text of a refused call."""

    body: str = "[]"
    etag: str = ""
    next_path: str | None = None
    failure: tuple[str, str] | None = None


@dataclass(frozen=True)
class FakeGh:
    """A `gh` on `PATH` over the resources a test serves."""

    directory: Path

    def serve(self, path: str, resource: Resource) -> None:
        answers = self.directory / "answers"
        answers.mkdir(exist_ok=True)
        (answers / quote(path, safe="")).write_text(json.dumps(asdict(resource)))

    def refuse(self, path: str, status: str, text: str) -> None:
        """`path` answered with `status` and the closing `text` of `gh`'s message."""
        self.serve(path, Resource(failure=(head_block(status), text)))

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
            origin=github_paging.API_ORIGIN,
        )
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_DIRECTORY", str(directory))
    return FakeGh(directory)


@pytest.fixture
def gh_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeGh:
    return install(monkeypatch, tmp_path)
