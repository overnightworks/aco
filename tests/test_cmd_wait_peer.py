"""`aco wait` and the peer mailbox (`docs/specs/wait.spec.md`, WAIT-32 to WAIT-46) through the
real entry, over two checkouts under a configured root, injecting only the forge, its probe and
the pause and clock the command takes."""

import json
import stat
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import FakeBoardProbe, serve_board_probe
from cli_fixtures import (
    CliRun,
    freeze_cli_now,
    inject_launch_failure,
    real_git,
    run_cli,
)
from discovery_fixtures import (
    ALPHA,
    Heads,
    arriving_peer_message,
    deliver_peer_message,
    peer_mailbox_of,
    peer_message,
    write_config,
)
from fixed_answers import FixedAnswer
from github_fixtures import FakeForge, serve_forge
from option_cards import group_body
from wait_fixtures import ITEM, OTHER_ITEM, Ticks, free_item, install, open_reference, reads_of

from aco import board_wait, cmd_wait, forge, peer_mailbox, whole_file

pytestmark = pytest.mark.integration

CLAUDE_SESSION = "CLAUDE_CODE_SESSION_ID"
POLLS_PER_PROBE = int(board_wait.PROBE_SECONDS / cmd_wait.SIGNAL_POLL_SECONDS)
SLOW_READS_PAUSES = int(cmd_wait.ITEM_READ_SECONDS / cmd_wait.SIGNAL_POLL_SECONDS)
ACTIONABLE = f"ACTIONABLE #{OTHER_ITEM}\n"
NOT_WATCHED = "WARNING: peer mail is not watched: "


@dataclass
class Waiting:
    """The forge, its probe and the pause of a wait, every one a test controls."""

    client: FakeForge
    probe: FakeBoardProbe
    ticks: Ticks

    def gain_an_action(self) -> None:
        """The board holds a free item from now on, and the forge says it changed."""
        self.client.board_issues = (free_item(),)
        self.probe.change(forge.ProbeTarget(ALPHA))


@pytest.fixture
def waiting(monkeypatch: pytest.MonkeyPatch, heads: Heads) -> Waiting:
    freeze_cli_now(monkeypatch)
    client = serve_forge(monkeypatch, FakeForge())
    probe = serve_board_probe(monkeypatch, FakeBoardProbe())
    return Waiting(client, probe, install(monkeypatch, reads_of(client)))


def as_session(
    monkeypatch: pytest.MonkeyPatch,
    directory: Path,
    *,
    claude: bool = True,
    agent: str | None = None,
) -> None:
    """The session runs in `directory`; a Claude session unless `claude` is off, with `agent` as
    its `ACO_AGENT`."""
    if claude:
        monkeypatch.setenv(CLAUDE_SESSION, "session-1")
    if agent is not None:
        monkeypatch.setenv("ACO_AGENT", agent)
    monkeypatch.chdir(directory)


def snapshot(directory: Path) -> dict[str, tuple[bytes, int]]:
    """Every file of `directory` with its bytes and its modification time."""
    return {
        entry.name: (entry.read_bytes(), entry.stat().st_mtime_ns) for entry in directory.iterdir()
    }


@contextmanager
def unreadable(directory: Path) -> Generator[None]:
    directory.chmod(0)
    try:
        yield
    finally:
        directory.chmod(stat.S_IRWXU)


def peer_line(message: peer_mailbox.Message) -> str:
    return f"PEER {message.id} from {message.sender}\n"


def peer_json(*messages: peer_mailbox.Message, **after: object) -> str:
    """The `--json` a wait that mail ended prints, `after` following the messages."""
    payload = {"messages": [{"id": message.id, "from": message.sender} for message in messages]}
    return json.dumps({"ok": True, "reason": "peer", **payload, **after}) + "\n"


def assert_said_once(result: CliRun, sentence: str) -> None:
    """The wait went on to the board's own end, and said `sentence` in one WARNING."""
    warnings = result.stderr.splitlines()
    assert (result.status, result.stdout, len(warnings)) == (0, ACTIONABLE, 1)
    assert warnings[0].startswith(NOT_WATCHED)
    assert sentence in warnings[0]


def _flags_and_end(flags: list[str], end: Callable[[peer_mailbox.Message], str], *, id: str):
    return pytest.param(flags, end, id=id)


class TestTheBareWait:
    @pytest.mark.parametrize(
        ("flags", "end"),
        [
            _flags_and_end([], peer_line, id="text"),
            _flags_and_end(["--json"], lambda message: peer_json(message, audits=[]), id="json"),
        ],
    )
    def test_a_message_that_arrives_ends_it_at_the_next_check(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        flags: list[str],
        end: Callable[[peer_mailbox.Message], str],
    ) -> None:
        """Spec: WAIT-32, WAIT-33 -- a message in the session's mailbox ends the board wait."""
        message, arrive = arriving_peer_message(ALPHA)
        waiting.ticks.afterwards[1] = arrive
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait", *flags], capsys)

        assert (result.status, result.stdout, result.stderr) == (0, end(message), "")
        assert waiting.ticks.pauses == [cmd_wait.SIGNAL_POLL_SECONDS]

    def test_a_message_held_at_the_start_ends_it_at_once_before_the_forge_is_read(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-35 -- the mailbox is looked at before the board's first read."""
        message = peer_message(ALPHA)
        deliver_peer_message(message)
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait"], capsys)

        assert (result.status, result.stdout, waiting.ticks.pauses, waiting.probe.asked) == (
            0,
            peer_line(message),
            [],
            [],
        )

    def test_messages_are_listed_in_the_order_they_were_sent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-32 -- one `PEER` line per message, in id order."""
        later = peer_message(ALPHA, token="ffffffff")
        earlier = peer_message(ALPHA, token="00000000")
        deliver_peer_message(later)
        deliver_peer_message(earlier)
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait"], capsys)

        assert result.stdout == peer_line(earlier) + peer_line(later)

    @pytest.mark.parametrize(
        ("flags", "end"),
        [
            _flags_and_end([], lambda message: peer_line(message) + ACTIONABLE, id="text"),
            _flags_and_end(
                ["--json"],
                lambda message: (
                    json.dumps(
                        {
                            "ok": True,
                            "reason": "actionable",
                            "item": OTHER_ITEM,
                            "messages": [{"id": message.id, "from": message.sender}],
                            "audits": [],
                        }
                    )
                    + "\n"
                ),
                id="json",
            ),
        ],
    )
    def test_a_message_and_an_action_in_one_check_end_it_with_both(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        flags: list[str],
        end: Callable[[peer_mailbox.Message], str],
    ) -> None:
        """Spec: WAIT-34 -- the message comes first, the board's own reason stays."""
        message, arrive = arriving_peer_message(ALPHA)

        def both() -> None:
            waiting.gain_an_action()
            arrive()

        waiting.ticks.afterwards[POLLS_PER_PROBE] = both
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait", *flags], capsys)

        assert (result.status, result.stdout) == (0, end(message))

    @pytest.mark.parametrize(
        ("claude", "drop_config"),
        [
            pytest.param(False, FixedAnswer(None), id="no-identity"),
            pytest.param(True, Path.unlink, id="no-config-file"),
        ],
    )
    def test_a_session_with_no_address_to_find_waits_on_the_board_alone_and_silently(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        config_file: Path,
        claude: bool,
        drop_config: Callable[[Path], None],
    ) -> None:
        """Spec: WAIT-36 -- no address, or no config file to find one by, is no mail watched
        and no word said."""
        _message, arrive = arriving_peer_message(ALPHA)
        waiting.ticks.afterwards[1] = arrive
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        drop_config(config_file)
        as_session(monkeypatch, heads.alpha, claude=claude)

        result = run_cli(["wait"], capsys)

        assert (result.status, result.stdout, result.stderr) == (0, ACTIONABLE, "")
        assert len(waiting.ticks.pauses) == POLLS_PER_PROBE

    def test_a_session_at_the_root_keeps_the_refusal_a_wait_outside_a_checkout_has_and_says_no_more(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-36, WAIT-37 -- a Claude session at the root has no address; mail adds no
        refusal and no warning to the wait's own."""
        as_session(monkeypatch, heads.alpha.parent)

        result = run_cli(["wait"], capsys)

        assert (result.status, result.stdout, "peer mail" in result.stderr) == (2, "", False)

    def test_a_session_in_a_lane_worktree_waits_on_the_board_alone_and_silently(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-36 -- a lane worktree is in no main checkout, so it has no address."""
        lane = tmp_path / "lane"
        real_git(heads.alpha, "worktree", "add", "-q", str(lane), "-b", "lane")
        _message, arrive = arriving_peer_message(ALPHA)
        waiting.ticks.afterwards[1] = arrive
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        as_session(monkeypatch, lane)

        result = run_cli(["wait"], capsys)

        assert (result.status, result.stdout, result.stderr) == (0, ACTIONABLE, "")

    def test_a_wait_that_names_a_repository_with_repo_still_watches_the_sessions_mailbox(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-42 -- the address belongs to the session, so `--repo` leaves it alone."""
        message = peer_message(ALPHA)
        deliver_peer_message(message)
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["--repo", ALPHA, "wait"], capsys)

        assert (result.status, result.stdout) == (0, peer_line(message))

    def test_an_agent_name_that_is_no_address_is_said_once_and_the_board_wait_goes_on(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-37 -- bare wait never newly refuses because of mail."""
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        as_session(monkeypatch, heads.alpha, agent="probe agy")

        assert_said_once(run_cli(["wait"], capsys), "is no peer address")

    def test_a_session_whose_git_cannot_launch_is_said_once_and_the_board_wait_goes_on(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-37 -- a git that fails in the session's checkout is no mail watched."""
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        as_session(monkeypatch, heads.alpha)
        inject_launch_failure(
            monkeypatch, ["rev-parse", "--path-format=absolute", "--show-toplevel"]
        )

        assert_said_once(run_cli(["wait"], capsys), "git failed to launch: denied")

    def test_an_unreadable_config_file_is_said_once_and_the_board_wait_goes_on(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        config_file: Path,
    ) -> None:
        """Spec: WAIT-37 -- a config file that exists but names no root is no mail watched."""
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        write_config(config_file, "root = ")
        as_session(monkeypatch, heads.alpha)

        assert_said_once(run_cli(["wait"], capsys), "is not valid TOML")

    def test_a_mailbox_that_cannot_be_listed_is_said_once_and_the_board_wait_goes_on(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-38 -- the message stays, and the exit is the board outcome's."""
        mailbox = deliver_peer_message(peer_message(ALPHA))
        waiting.ticks.afterwards[10] = waiting.gain_an_action
        as_session(monkeypatch, heads.alpha)

        with unreadable(mailbox):
            result = run_cli(["wait"], capsys)

        assert_said_once(result, "cannot use the mailbox")

    def test_an_entry_that_is_no_message_is_said_once_skipped_and_later_mail_still_ends_it(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-45 -- one junk file must not deafen the wait."""
        mailbox = peer_mailbox_of(ALPHA)
        mailbox.mkdir(parents=True)
        junk = mailbox / "junk.json"
        junk.write_text("not json", encoding="utf-8")
        later, arrive = arriving_peer_message(ALPHA)
        waiting.ticks.afterwards[3] = arrive
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait"], capsys)

        assert (result.status, result.stdout, junk.exists()) == (0, peer_line(later), True)
        assert [
            line.partition(" is no peer message")[0] for line in result.stderr.splitlines()
        ] == [f"WARNING: {junk}"]

    def test_a_wait_that_names_an_item_never_ends_on_mail(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-46 -- `aco wait ITEM --line N` looks at no mailbox."""
        deliver_peer_message(peer_message(ALPHA))
        waiting.client.issue_references[ITEM] = open_reference(group_body())
        closed = forge.ItemReference(forge.ItemState.CLOSED, "Karte", group_body())
        waiting.ticks.afterwards[SLOW_READS_PAUSES + 10] = lambda: (
            waiting.client.issue_references.update({ITEM: closed})
        )
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait", str(ITEM), "--line", "2"], capsys)

        assert (result.status, result.stdout) == (2, "")
        assert len(waiting.ticks.pauses) > SLOW_READS_PAUSES


class TestWaitingOnTheMailboxAlone:
    @pytest.mark.parametrize(
        ("flags", "end"),
        [
            _flags_and_end([], peer_line, id="text"),
            _flags_and_end(["--json"], peer_json, id="json"),
        ],
    )
    def test_a_shell_at_the_root_is_woken_by_a_message_without_reading_the_forge(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        flags: list[str],
        end: Callable[[peer_mailbox.Message], str],
    ) -> None:
        """Spec: WAIT-39, WAIT-40 -- no board, no board configuration and no forge are read."""
        message, arrive = arriving_peer_message("probe-agy", sender=ALPHA)
        waiting.ticks.afterwards[2] = arrive
        as_session(monkeypatch, heads.alpha.parent, claude=False, agent="probe-agy")

        result = run_cli(["wait", "--peer", *flags], capsys)

        assert (result.status, result.stdout, result.stderr) == (0, end(message), "")
        assert (waiting.ticks.pauses, waiting.probe.asked, waiting.ticks.reads_seen) == (
            [cmd_wait.SIGNAL_POLL_SECONDS] * 2,
            [],
            [0, 0],
        )

    @pytest.mark.parametrize(
        "arguments",
        [
            pytest.param(["wait"], id="the-bare-wait"),
            pytest.param(["wait", "--peer"], id="the-wait-on-the-mailbox-alone"),
        ],
    )
    def test_a_message_held_at_the_start_ends_it_without_a_pause_and_leaves_the_file_as_it_was(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        arguments: list[str],
    ) -> None:
        """Spec: WAIT-35, WAIT-39, WAIT-46 -- no wait removes or changes a message."""
        mailbox = deliver_peer_message(peer_message(ALPHA))
        before = snapshot(mailbox)
        as_session(monkeypatch, heads.alpha)

        result = run_cli(arguments, capsys)

        assert (result.status, waiting.ticks.pauses, snapshot(mailbox)) == (0, [], before)

    def test_a_temporary_file_of_an_unfinished_write_is_waited_past(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: PEER-22 -- an `.incoming-` file is no entry."""
        mailbox = peer_mailbox_of(ALPHA)
        mailbox.mkdir(parents=True)
        (mailbox / f"{whole_file.TEMPORARY_PREFIX}x").write_text("half", encoding="utf-8")
        message, arrive = arriving_peer_message(ALPHA)
        waiting.ticks.afterwards[2] = arrive
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait", "--peer"], capsys)

        assert (result.stdout, len(waiting.ticks.pauses)) == (peer_line(message), 2)

    @pytest.mark.parametrize(
        "arguments",
        [
            pytest.param(["wait", "7", "--line", "1", "--peer"], id="an-item"),
            pytest.param(["wait", "--line", "1", "--peer"], id="a-line"),
            pytest.param(["--repo", ALPHA, "wait", "--peer"], id="repo"),
        ],
    )
    def test_the_mailbox_alone_refuses_a_target(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
        arguments: list[str],
    ) -> None:
        """Spec: WAIT-41 -- `--peer` takes no item, no `--line` and no `--repo`."""
        as_session(monkeypatch, heads.alpha)

        result = run_cli([*arguments, "--json"], capsys)

        assert (result.status, json.loads(result.stdout)["reason"]) == (2, "invalid_usage")

    def test_a_session_without_an_address_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-43 -- a Claude session at the root has no address."""
        as_session(monkeypatch, heads.alpha.parent)

        result = run_cli(["wait", "--peer", "--json"], capsys)

        assert (result.status, json.loads(result.stdout)["reason"]) == (2, "no_address")

    def test_a_mailbox_that_cannot_be_listed_is_refused_as_unavailable(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-43 -- only `--peer` refuses on a mailbox failure."""
        mailbox = deliver_peer_message(peer_message(ALPHA))
        as_session(monkeypatch, heads.alpha)

        with unreadable(mailbox):
            result = run_cli(["wait", "--peer", "--json"], capsys)

        assert (result.status, json.loads(result.stdout)["reason"]) == (2, "unavailable")

    def test_an_entry_that_is_no_message_ends_it_refused_and_stays(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        waiting: Waiting,
        heads: Heads,
    ) -> None:
        """Spec: WAIT-44 -- only `--peer` refuses on a file that is no message."""
        mailbox = deliver_peer_message(peer_message(ALPHA))
        junk = mailbox / "junk.json"
        junk.write_text("not json", encoding="utf-8")
        as_session(monkeypatch, heads.alpha)

        result = run_cli(["wait", "--peer", "--json"], capsys)

        assert (result.status, json.loads(result.stdout)["reason"], junk.exists()) == (
            2,
            "unreadable_message",
            True,
        )
