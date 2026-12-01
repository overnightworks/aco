"""A board under either storage that the `--caller` tests of `aco item new` and `aco item edit`
and the `--now-append` tests of `aco item edit` share: the checkout, the one open item they seed,
and the bodies the board stores, read back
through the world's own door (the fake forge's stores, or `aco item show`)."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import block_body
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import body, forge, store

GITHUB_ITEM = 72
STATE_REF_ITEM = "aco-000001"


@dataclass(frozen=True)
class CallerWorld:
    """What a test drives: `seed` stores the open item `item` holding the given prose above a
    valid block, its `[caller]` kind and its `now` when given; `stored` is the body `item` holds and
    `created` the body of the item an `item new` printed the id for; `item_count` counts the
    items the board holds."""

    storage: body.Storage
    item: str
    label: str
    seed: Callable[..., None]
    stored: Callable[[], str]
    created: Callable[[str], str]
    item_count: Callable[[], int]


def _caller_table(kind: str | None) -> str:
    return "" if kind is None else f'\n[caller]\nkind = "{kind}"\n'


def _block_toml(now: str) -> str:
    entries = {"version": 1, "now": now, "next": "X", "done_when": "D"}
    return "".join(f"{key} = {json.dumps(value)}\n" for key, value in entries.items())


def _github_world(monkeypatch: pytest.MonkeyPatch) -> CallerWorld:
    client = serve_forge(monkeypatch, FakeForge())

    def seed(prose: str, kind: str | None = None, now: str = "N") -> None:
        held = block_body(_block_toml(now) + _caller_table(kind), before=f"{prose}\n\n")
        client.issue_references[GITHUB_ITEM] = forge.ItemReference(
            forge.ItemState.OPEN, "Claims", held
        )

    return CallerWorld(
        body.Storage.GITHUB,
        str(GITHUB_ITEM),
        f"#{GITHUB_ITEM}",
        seed,
        lambda: (
            client.item_bodies.get(GITHUB_ITEM) or client.issue_references[GITHUB_ITEM].body or ""
        ),
        lambda _item_id: client.created_issues[0][1],
        lambda: len(client.created_issues),
    )


def _state_ref_world(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
) -> CallerWorld:
    def shown(item_id: str) -> str:
        return json.loads(run_cli(["item", "show", item_id, "--json"], capsys).stdout)["body"]

    def seed(prose: str, kind: str | None = None, now: str = "N") -> None:
        held = state_ref_body(prose, _caller_table(kind), block_toml=_block_toml(now))
        seed_state_ref_checkout(
            monkeypatch, tmp_path, bare_remote, worktree, {f"{STATE_REF_ITEM}.md": held.encode()}
        )

    def item_count() -> int:
        state = store.fetch_state(worktree=worktree, remote=f"file://{bare_remote}")
        return 0 if state.tip is None else len(store.read_item_files(worktree, state.tip))

    return CallerWorld(
        body.Storage.STATE_REF,
        STATE_REF_ITEM,
        STATE_REF_ITEM,
        seed,
        lambda: shown(STATE_REF_ITEM),
        shown,
        item_count,
    )


@pytest.fixture(params=[body.Storage.GITHUB, body.Storage.STATE_REF], ids=["github", "state-ref"])
def caller_world(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> CallerWorld:
    set_git_identity(monkeypatch)
    if request.param is body.Storage.GITHUB:
        request.getfixturevalue("github_world")
        return _github_world(monkeypatch)
    bare_remote = request.getfixturevalue("bare_remote")
    worktree = request.getfixturevalue("worktree")
    return _state_ref_world(monkeypatch, tmp_path, bare_remote, worktree, capsys)


def updated_at(stored: str) -> object:
    """The `record.updated_at` a stored body holds, none for a body without a `[record]`."""
    record = body.locate_block(stored).data.get("record")
    return None if record is None else record["updated_at"]  # type: ignore[index]
