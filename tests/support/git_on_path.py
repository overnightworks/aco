"""A `git` on PATH that runs the real git, logs its calls and fails the one a test names."""

import json
import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

GIT_ON_PATH = """#!{python}
import json, os, sys
arguments = sys.argv[1:]
with open(os.environ["GIT_ON_PATH_CALLS"], "a") as calls:
    calls.write(json.dumps(arguments) + "\\n")
failing = json.loads(os.environ["GIT_ON_PATH_FAILING"])
if failing and arguments[-len(failing):] == failing:
    sys.stderr.write(os.environ["GIT_ON_PATH_STDERR"] + "\\n")
    sys.exit(128)
os.execv({git!r}, [{git!r}, *arguments])
"""


def git_on_path(
    monkeypatch: pytest.MonkeyPatch,
    scratch: Path,
    *,
    failing: list[str] | None = None,
    stderr: str = "fatal: broken",
) -> Callable[[], list[list[str]]]:
    """Put a `git` on PATH that runs the real git, logs every call, and exits 128 with `stderr`
    for a call whose arguments end with `failing`. The returned reader lists the logged calls'
    arguments, so a test counts the reads it cares about and proves a failure was reached."""
    real_git_path = shutil.which("git")
    assert real_git_path is not None
    wrapper_directory = scratch / "git-on-path"
    wrapper_directory.mkdir()
    wrapper = wrapper_directory / "git"
    wrapper.write_text(GIT_ON_PATH.format(python=sys.executable, git=real_git_path))
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    calls = wrapper_directory / "calls"
    calls.touch()
    monkeypatch.setenv("GIT_ON_PATH_CALLS", str(calls))
    monkeypatch.setenv("GIT_ON_PATH_FAILING", json.dumps(failing or []))
    monkeypatch.setenv("GIT_ON_PATH_STDERR", stderr)
    monkeypatch.setenv("PATH", f"{wrapper_directory}{os.pathsep}{os.environ['PATH']}")
    return lambda: [json.loads(line) for line in calls.read_text().splitlines()]
