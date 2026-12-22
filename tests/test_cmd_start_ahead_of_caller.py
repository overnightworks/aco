"""`aco start` and the list of code built ahead of its caller: the trunk's entries the
claim's scope meets, printed after the cost line (START-45..48, CLM-43). Real worktrees;
the forge is the only fake."""

from pathlib import Path

import pytest
from claim_worktrees import (
    ISSUE,
    StandIn,
    claim,
    make_stand_in,
    serve_item,
    standing_claims,
    start,
)
from cli_fixtures import real_git

pytestmark = pytest.mark.integration


SCOPE = ("src",)


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(
        monkeypatch, tmp_path, github_clone, bare_remote, ("src/widget.py", "src/work.py")
    )


def code(path: str, item: str, reason: str) -> str:
    return f'[[code]]\npath = "{path}"\nitem = "{item}"\nreason = "{reason}"\n'


def commit_list(clone: Path, text: str) -> None:
    (clone / ".aco").mkdir(exist_ok=True)
    (clone / ".aco" / "ahead-of-caller.toml").write_text(text)
    real_git(clone, "add", "-f", ".aco/ahead-of-caller.toml")
    real_git(clone, "commit", "-q", "-m", "list code built ahead of its caller")
    real_git(clone, "push", "-q", "origin", "main")


MET_AND_UNMET = (
    code("src/work.py", "#12", "first")
    + code("docs/guide.md", "#13", "elsewhere")
    + code("src/widget.py", "owner/other#5", "second")
)
MET_LINES = [
    "ahead of caller: src/work.py: item 12 (first)",
    "ahead of caller: src/widget.py: item owner/other#5 (second)",
]


def test_start_prints_each_entry_its_scope_meets_after_the_cost_line(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    github_clone: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: START-45, START-46"""
    commit_list(github_clone, MET_AND_UNMET)
    stand_in(at_main=True)
    serve_item(monkeypatch, SCOPE)

    status = start(monkeypatch)

    lines = capsys.readouterr().out.splitlines()
    assert status == 0
    assert "versioned files" in lines[-3]
    assert lines[-2:] == MET_LINES


def test_start_reads_no_listed_items_state(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, github_clone: Path
) -> None:
    """Spec: START-48"""
    commit_list(github_clone, MET_AND_UNMET)
    stand_in(at_main=True)
    served = serve_item(monkeypatch, SCOPE)

    status = start(monkeypatch)

    assert status == 0
    assert set(served.issue_reference_lookups) == {ISSUE}


def test_a_resumed_start_prints_the_same_entries(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    github_clone: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: START-45"""
    commit_list(github_clone, MET_AND_UNMET)
    stand_in(at_main=True)
    serve_item(monkeypatch, SCOPE)
    start(monkeypatch)
    capsys.readouterr()

    status = start(monkeypatch)

    lines = capsys.readouterr().out.splitlines()
    assert status == 0
    assert lines[-2:] == MET_LINES


def test_start_names_an_unavailable_list_and_still_claims(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    github_clone: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: START-47"""
    commit_list(github_clone, '[["cod\\u001b"]]\n')
    standpoint = stand_in(at_main=True)
    serve_item(monkeypatch, SCOPE)

    status = start(monkeypatch)

    lines = capsys.readouterr().out.splitlines()
    assert status == 0
    assert lines[-1] == (
        "ahead of caller: unavailable "
        "(.aco/ahead-of-caller.toml has the unknown top-level key 'cod\\x1b')"
    )
    assert [held.scope for held in standing_claims(standpoint)] == [SCOPE]


@pytest.mark.parametrize(
    "text",
    [None, "", code("docs/guide.md", "#13", "elsewhere")],
    ids=["no list", "empty list", "no entry met"],
)
def test_start_without_a_met_entry_ends_at_the_cost_line(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    github_clone: Path,
    capsys: pytest.CaptureFixture[str],
    text: str | None,
) -> None:
    """Spec: START-48"""
    if text is not None:
        commit_list(github_clone, text)
    stand_in(at_main=True)
    serve_item(monkeypatch, SCOPE)

    status = start(monkeypatch)

    assert status == 0
    assert "versioned files" in capsys.readouterr().out.splitlines()[-1]


@pytest.mark.parametrize(
    ("flags", "printed"),
    [((), MET_LINES), (("--json",), [])],
    ids=["text prints them", "json carries none"],
)
def test_a_claim_prints_the_met_entries_in_text_only(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    github_clone: Path,
    capsys: pytest.CaptureFixture[str],
    flags: tuple[str, ...],
    printed: list[str],
) -> None:
    """Spec: CLM-43"""
    commit_list(github_clone, MET_AND_UNMET)
    stand_in()
    serve_item(monkeypatch, SCOPE)

    status = claim(*flags)

    output = capsys.readouterr()
    assert status == 0
    named = [line for line in (output.out + output.err).splitlines() if "ahead" in line]
    assert named == printed
