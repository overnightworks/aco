"""Every body rewrite keeps option lines value for value (BODY-88): the canonical
rendering itself, then each command that rewrites a block -- `rule`,
`cut`, `rescope`, `item new`/`edit` and the state-ref `[record]` write -- on
old-only, new-only and mixed items, LF and CRLF, `github` and `state-ref`."""

import dataclasses
from pathlib import Path

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body, container_issue
from claim_worktrees import (
    ISSUE,
    StandIn,
    held_by_ada,
    make_stand_in,
    rescope_arguments,
    serve_body,
)
from cli_fixtures import run_cli
from github_fixtures import FakeForge, serve_forge
from option_cards import (
    ATTACHMENT_DIGESTS,
    assert_rewritten_alike,
    attached_card,
    attached_keys,
    card,
    card_head,
    decide,
    recorded_keys,
    ruled_attached_card,
    ruled_card,
    with_role,
)
from store_fixtures import StateRefOperation, written_state_ref_body

from aco import body, cmd_item_edit, forge
from aco.decide import FreshItem

pytestmark = pytest.mark.imports_adapter


OLD_YES_NO_CARD = (
    '[[expectation]]\ntext = "Alte Frage?"\nruling = "later"\nruled_on = 2026-10-01\n'
    'question = "Alt?"\nexample = "Wie bisher."\npicture = """\n<svg xmlns="http://www.w3.org/2000/svg"/>"""\n'
)
RULED_YES_NO = '[[expectation]]\ntext = "Entschieden."\nruling = "no"\nruled_on = 2026-10-01\n'
RECORD = (
    '[record]\ntitle = "Karte"\nstate = "open"\nkind = "task"\nlabels = []\nblocked_by = []\n'
    'created_at = "2026-10-01T00:00:00Z"\nupdated_at = "2026-10-02T00:00:00Z"\n'
)
ITEMS = {
    "old-only": (OLD_YES_NO_CARD, RULED_YES_NO),
    "new-only": (card(card_head(with_role())), ruled_card(with_role())),
    "mixed": (
        OLD_YES_NO_CARD,
        card(card_head(with_role())),
        RULED_YES_NO,
        ruled_card(with_role()),
        attached_card(),
        ruled_attached_card(),
    ),
}


def item_body(item: str, *, newline: str = "\n", extra: str = "", record: bool = False) -> str:
    lines = "\n".join(ITEMS[item])
    toml_text = MINIMAL_BLOCK_TOML + extra + "\n" + lines + ("\n" + RECORD if record else "")
    return block_body(toml_text.rstrip("\n")).replace("\n", newline)


STORAGES = [
    pytest.param(body.Storage.GITHUB, id="github"),
    pytest.param(body.Storage.STATE_REF, id="state-ref"),
]
NEWLINES = [pytest.param("\n", id="lf"), pytest.param("\r\n", id="crlf")]


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("newline", NEWLINES)
@pytest.mark.parametrize("item", list(ITEMS))
def test_the_canonical_rendering_reads_back_every_value(
    item: str, newline: str, storage: body.Storage
) -> None:
    """Spec: BODY-88, BODY-143 -- parse(render(parse(body))) is parse(body); a no-op again."""
    raw = item_body(item, newline=newline, record=storage is body.Storage.STATE_REF)
    located = body.locate_block(raw)
    rewritten = body.replace_block(raw, located, located.data)
    assert body.locate_block(rewritten).data == located.data
    assert_rewritten_alike(raw, rewritten, storage)


def written_keys(raw: str) -> list[str]:
    """Each table header and key of `raw` in the order it is written."""
    return [
        line.split(" = ")[0]
        for line in raw.splitlines()
        if line.startswith("[") or (" = " in line and not line.startswith("<"))
    ]


def test_a_rewrite_writes_the_keys_in_the_order_the_card_names() -> None:
    """Spec: BODY-88 -- the item body's own key order is the order a rewrite writes."""
    attached = attached_card(keys=recorded_keys() + attached_keys(*ATTACHMENT_DIGESTS))
    lines = "\n".join((card(), ruled_card(), attached))
    raw = block_body((MINIMAL_BLOCK_TOML + "\n" + lines).rstrip("\n"))
    located = body.locate_block(raw)
    assert written_keys(body.replace_block(raw, located, located.data)) == written_keys(raw)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("newline", NEWLINES)
def test_rule_keeps_option_lines(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    newline: str,
) -> None:
    """Spec: BODY-88, RULE-12 -- `rule` on an option line rewrites only that line."""
    raw = item_body("mixed", newline=newline)
    reference = forge.ItemReference(forge.ItemState.OPEN, "Karte", raw)
    client = serve_forge(monkeypatch, FakeForge(issue_references={7: reference}))
    ruled = run_cli(["rule", "7", *decide("A", "chat", line=2)], capsys)
    assert ruled.status == 0, ruled.stderr
    written = client.item_bodies[7]
    expectations_before = body.block_expectation_dicts(body.locate_block(raw).data)
    expectations_after = body.block_expectation_dicts(body.locate_block(written).data)
    assert expectations_after[2:] == expectations_before[2:]
    assert expectations_after[0] == expectations_before[0]
    assert (expectations_after[1]["ruling"], ("\r\n" in written) is ("\r\n" in raw)) == ("A", True)


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("newline", NEWLINES)
@pytest.mark.parametrize("item", ["mixed", "new-only"])
class TestCommandRewrites:
    def test_cut_keeps_option_lines(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        item: str,
        newline: str,
    ) -> None:
        """Spec: BODY-88, CUT-11 -- removing a slice row re-renders the container's block."""
        row = '\n[[slice]]\nindex = 1\ntitle = "Slice A"\ndone_when = "D"\n'
        raw = item_body(item, newline=newline, extra=row)
        container = dataclasses.replace(container_issue(79, ""), body=raw)
        client = serve_forge(monkeypatch, FakeForge(board_issues=(container,)))
        result = run_cli(["cut", "79"], capsys)
        assert result.status == 0, result.stderr
        assert "[[slice]]" not in client.item_bodies[79]
        assert_rewritten_alike(raw, client.item_bodies[79], body.Storage.GITHUB)

    def test_item_new_keeps_option_lines(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        item: str,
        newline: str,
    ) -> None:
        """Spec: BODY-88, ITEM-62 -- a block flag re-renders the piped body's block."""
        raw = item_body(item, newline=newline)
        client = serve_forge(monkeypatch, FakeForge())
        command = ["item", "new", "--title", "Neue Karte", "--size", "S"]
        result = run_cli(command, capsys, stdin=raw)
        assert result.status == 0, result.stderr
        written = client.created_issues[0][1]
        assert 'size = "S"' in written
        assert_rewritten_alike(raw, written, body.Storage.GITHUB)


@pytest.mark.parametrize("newline", NEWLINES)
@pytest.mark.parametrize("item", list(ITEMS))
def test_item_edit_write_keeps_option_lines(item: str, newline: str) -> None:
    """Spec: BODY-88 -- the block write behind `item edit`."""
    raw = item_body(item, newline=newline)
    located = body.locate_block(raw)
    client = FakeForge()
    fresh = FreshItem(7, "", raw, body.Storage.GITHUB, forge.ItemState.OPEN, located, True)
    cmd_item_edit.write_block_data(client, fresh, {**located.data, "next": "Weiter."})
    assert_rewritten_alike(raw, client.item_bodies[7], body.Storage.GITHUB)


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, ("src/widget.py",))


@pytest.mark.parametrize("newline", NEWLINES)
@pytest.mark.parametrize("item", list(ITEMS))
def test_rescope_write_keeps_option_lines(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stand_in: StandIn,
    item: str,
    newline: str,
) -> None:
    """Spec: BODY-88 -- the block write behind `rescope`."""
    stand_in(standing=held_by_ada(("src/widget.py",)))
    raw = item_body(item, newline=newline)
    served = serve_body(monkeypatch, raw)
    flags = ("--add", "src/a.py", "--add", "src/b.py", "--whole", "Ein Grund.")

    result = run_cli(rescope_arguments(*flags), capsys)

    assert result.status == 0, result.stderr
    assert_rewritten_alike(raw, served.item_bodies[ISSUE], body.Storage.GITHUB)


@pytest.mark.parametrize("newline", NEWLINES)
@pytest.mark.parametrize("item", list(ITEMS))
@pytest.mark.parametrize(
    "operation",
    [
        pytest.param(StateRefOperation.CREATE, id="create"),
        pytest.param(StateRefOperation.UPDATE, id="update"),
        pytest.param(StateRefOperation.CLOSE, id="close"),
    ],
)
def test_the_state_ref_record_write_keeps_option_lines(
    item: str, newline: str, operation: StateRefOperation
) -> None:
    """Spec: BODY-88 -- the `[record]` write behind create, update and close."""
    stored = operation is not StateRefOperation.CREATE
    raw = item_body(item, newline=newline, record=stored)
    written = written_state_ref_body(raw, operation)
    assert_rewritten_alike(raw, written, body.Storage.STATE_REF)
    assert_rewritten_alike(
        raw, written_state_ref_body(written, StateRefOperation.UPDATE), body.Storage.STATE_REF
    )
