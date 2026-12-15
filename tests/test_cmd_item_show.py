"""`aco item show` under `storage = "state-ref"`: the parent in its header
(docs/specs/item.spec.md)."""

import json
from pathlib import Path

import pytest
from board_fixtures import block_body
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import forge

pytestmark = pytest.mark.integration


PARENT_ID = "aco-000001"
CHILD_ID = "aco-000002"
MISSING_ID = "aco-ffffff"


@pytest.fixture(autouse=True)
def commit_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    set_git_identity(monkeypatch)


def _item_file(parent: str | None) -> bytes:
    return state_ref_body("Prose.", parent=parent).encode()


@pytest.mark.parametrize(
    ("parent", "refusal"),
    [
        pytest.param(PARENT_ID, None, id="a-parent-items-holds"),
        pytest.param(
            MISSING_ID,
            f"ERROR: item {MISSING_ID} is referenced as a parent but does not exist\n",
            id="a-parent-items-lacks",
        ),
    ],
)
def test_show_names_the_recorded_parent_or_refuses_one_items_lacks(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    parent: str,
    refusal: str | None,
) -> None:
    """ITEM-82, PIN-16."""
    files = {f"{PARENT_ID}.md": _item_file(None), f"{CHILD_ID}.md": _item_file(parent)}
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)

    shown = run_cli(["item", "show", CHILD_ID], capsys)

    header = shown.stdout.split(" · ")[3:4]
    assert (shown.status, shown.stderr, header) == (
        (0, "", [f"parent {PARENT_ID}"]) if refusal is None else (2, refusal, [])
    )


@pytest.mark.parametrize(
    ("block_toml", "now", "next_step"),
    [
        pytest.param(
            'version = 1\nnow = \'Literal.\'\nnext = """\nFirst\nSecond\n"""\ndone_when = \'x\'\n',
            "Literal.",
            "First\nSecond",
            id="a-literal-and-a-multi-line-string",
        ),
        pytest.param(
            'version = 1\nnow = "Basic."\nnext = "Step."\ndone_when = \'x\'\n',
            "Basic.",
            "Step.",
            id="basic-strings",
        ),
    ],
)
def test_show_json_carries_the_blocks_now_and_next(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    block_toml: str,
    now: str | None,
    next_step: str | None,
) -> None:
    """ITEM-09, ITEM-101."""
    files = {
        f"{CHILD_ID}.md": state_ref_body("Prose.", block_toml=block_toml, parent=None).encode()
    }
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)

    shown = run_cli(["item", "show", CHILD_ID, "--json"], capsys)

    payload = json.loads(shown.stdout)
    assert (shown.status, payload["now"], payload["next"]) == (0, now, next_step)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    "item_body",
    [
        pytest.param("Prose without a block.\n", id="a-body-without-a-block"),
        pytest.param(block_body("version = 1\nnow = "), id="a-block-that-fails-to-parse"),
    ],
)
def test_show_json_serves_the_body_with_null_now_and_next(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], item_body: str
) -> None:
    """ITEM-09, ITEM-101."""
    reference = forge.ItemReference(forge.ItemState.OPEN, "Claims", item_body)
    serve_forge(monkeypatch, FakeForge(issue_references={7: reference}))

    shown = run_cli(["item", "show", "7", "--json"], capsys)

    payload = json.loads(shown.stdout)
    assert (shown.status, payload["body"], payload["now"], payload["next"]) == (
        0,
        item_body,
        None,
        None,
    )
