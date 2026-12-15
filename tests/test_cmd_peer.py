"""`aco peer` (`docs/specs/peer.spec.md`) through the real entry, over two checkouts under a
configured root, with the clock and the token an id is made of replaced."""

import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
from cli_fixtures import (
    GIT_FAILURE_INJECTIONS,
    CliRun,
    FailingStdout,
    closed_stdin,
    devnull_on_stdin,
    empty_harness_socket_on_stdin,
    real_git,
    run_cli,
    run_with_failing_stdout,
    terminal_on_stdin,
)
from discovery_fixtures import (
    ALPHA,
    BETA,
    PEER_SENT_AT,
    Heads,
    deliver_peer_message,
    peer_mailbox_of,
    peer_message,
)

import aco
from aco import peer_mailbox, terminal

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("peer_ids")]

CLAUDE_SESSION = "CLAUDE_CODE_SESSION_ID"
NO_PEER_MESSAGES = "NO PEER MESSAGES for {}\n"
NOT_AN_ADDRESS = "is no peer address"


def sent_id(milliseconds: int = 0) -> str:
    """The id of the message sent `milliseconds` after the first one of the test."""
    return peer_mailbox.message_id(PEER_SENT_AT + timedelta(milliseconds=milliseconds), "0a1b2c3d")


def as_head_of(
    monkeypatch: pytest.MonkeyPatch, checkout: Path, *, agent: str | None = None
) -> None:
    """The session is a Claude session standing in `checkout`; `agent` is its `ACO_AGENT`."""
    monkeypatch.setenv(CLAUDE_SESSION, "session-1")
    if agent is not None:
        monkeypatch.setenv("ACO_AGENT", agent)
    monkeypatch.chdir(checkout)


def run_json(
    arguments: list[str], capsys: pytest.CaptureFixture[str], *, stdin: str | bytes | None = None
) -> tuple[CliRun, dict[str, object]]:
    result = run_cli([*arguments, "--json"], capsys, stdin=stdin)
    return result, json.loads(result.stdout)


def bodies(payload: dict[str, object]) -> list[str]:
    """The bodies of the messages a `--json` read printed."""
    messages = cast("list[dict[str, str]]", payload["messages"])
    return [message["body"] for message in messages]


def mailbox_files(directory: Path) -> list[str]:
    return sorted(os.listdir(directory))


@contextmanager
def read_only(directory: Path) -> Iterator[None]:
    directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        yield
    finally:
        directory.chmod(stat.S_IRWXU)


class TestTheAddress:
    @pytest.mark.parametrize(
        ("agent", "mailbox", "other"),
        [
            pytest.param(None, ALPHA, "probe-agy", id="a-main-checkout-takes-its-repository-label"),
            pytest.param("probe-agy", "probe-agy", ALPHA, id="aco-agent-wins-over-the-checkout"),
        ],
    )
    def test_the_session_reads_the_mailbox_of_its_address_and_no_other(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        agent: str | None,
        mailbox: str,
        other: str,
    ) -> None:
        """Spec: PEER-02, PEER-03 -- a set `ACO_AGENT` is the address, else the checkout's label."""
        deliver_peer_message(peer_message(mailbox, "for this session"))
        other_directory = deliver_peer_message(peer_message(other, "for the other address"))
        as_head_of(monkeypatch, heads.alpha, agent=agent)

        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, bodies(payload), len(mailbox_files(other_directory))) == (
            0,
            ["for this session"],
            1,
        )

    def test_a_shell_at_the_root_with_an_agent_name_has_an_address(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-02 -- `ACO_AGENT` needs no checkout."""
        monkeypatch.setenv("ACO_AGENT", "probe-agy")
        monkeypatch.chdir(heads.alpha.parent)
        assert run_cli(["peer", "read"], capsys).stdout == NO_PEER_MESSAGES.format("probe-agy")

    @pytest.mark.parametrize(
        ("environment", "place", "reason", "sentence"),
        [
            pytest.param(
                {CLAUDE_SESSION: "s"},
                "root",
                "no_address",
                "has no peer address",
                id="a-session-at-the-root",
            ),
            pytest.param(
                {CLAUDE_SESSION: "s"},
                "lane",
                "no_address",
                "has no peer address",
                id="a-lane-worktree",
            ),
            pytest.param(
                {CLAUDE_SESSION: "s"},
                "nested",
                "no_address",
                "has no peer address",
                id="a-worktree-nested-in-the-main-checkout",
            ),
            pytest.param(
                {CLAUDE_SESSION: "s"},
                "git",
                "no_address",
                "has no peer address",
                id="the-git-directory-of-the-main-checkout",
            ),
            pytest.param({}, "alpha", "no_address", "has no peer address", id="no-identity"),
            pytest.param(
                {"ACO_AGENT": "probe agy"},
                "alpha",
                "no_address",
                NOT_AN_ADDRESS,
                id="a-name-with-a-space",
            ),
            pytest.param(
                {"ACO_AGENT": "Claude head (coordinator)"},
                "root",
                "no_address",
                NOT_AN_ADDRESS,
                id="a-name-with-parentheses",
            ),
        ],
    )
    def test_a_session_without_an_address_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
        heads: Heads,
        environment: dict[str, str],
        place: str,
        reason: str,
        sentence: str,
    ) -> None:
        """Spec: PEER-04 -- no address is refused as `no_address`."""
        lane = tmp_path / "lane"
        nested = heads.alpha / ".claude" / "worktrees" / "nested"
        real_git(heads.alpha, "worktree", "add", "-q", str(lane), "-b", "lane")
        real_git(heads.alpha, "worktree", "add", "-q", str(nested), "-b", "nested")
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        places = {"root": heads.alpha.parent, "lane": lane, "nested": nested, "alpha": heads.alpha}
        places["git"] = heads.alpha / ".git"
        monkeypatch.chdir(places[place])

        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, payload["reason"], sentence in str(payload["message"])) == (
            2,
            reason,
            True,
        )

    @pytest.mark.parametrize(("inject", "detail"), GIT_FAILURE_INJECTIONS)
    def test_a_session_whose_git_read_fails_sees_git_s_error_not_no_address(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        inject: Callable[[pytest.MonkeyPatch, list[str]], list[list[str]]],
        detail: str,
    ) -> None:
        """Spec: PEER-05 -- a git read that fails in the session's checkout is git's own
        error, exit 128 of the discovery read included: inside a checkout it is no "outside"."""
        as_head_of(monkeypatch, heads.alpha)
        injected = inject(
            monkeypatch,
            [
                "rev-parse",
                "--path-format=absolute",
                "--show-toplevel",
                "--git-dir",
                "--git-common-dir",
            ],
        )

        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, payload["reason"], detail in str(payload["message"])) == (
            2,
            "unavailable",
            True,
        )
        assert injected

    def test_a_session_whose_root_has_no_config_file_is_refused_as_unavailable(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        config_file: Path,
    ) -> None:
        """Spec: PEER-05 -- a root that cannot be scanned refuses with the scan's sentence."""
        as_head_of(monkeypatch, heads.alpha)
        config_file.unlink()

        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, payload["reason"], "does not exist" in str(payload["message"])) == (
            2,
            "unavailable",
            True,
        )


class TestSending:
    @pytest.mark.parametrize(
        ("flags", "printed"),
        [
            pytest.param([], f"SENT {sent_id()} to {BETA}\n", id="text"),
            pytest.param(
                ["--json"],
                json.dumps({"ok": True, "reason": "sent", "id": sent_id(), "to": BETA}) + "\n",
                id="json",
            ),
        ],
    )
    def test_a_message_sent_to_another_checkouts_head_is_read_there_once(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        flags: list[str],
        printed: str,
    ) -> None:
        """Spec: PEER-11, PEER-13, PEER-14, PEER-17, PEER-19, PEER-24 -- the sender is the sender's
        address, the message shows once, and the second read finds the mailbox empty."""
        as_head_of(monkeypatch, heads.alpha)
        sent = run_cli(["peer", "send", BETA, *flags], capsys, stdin="Hallo\nzweite Zeile\n")
        as_head_of(monkeypatch, heads.beta)
        first = run_cli(["peer", "read"], capsys)
        second = run_cli(["peer", "read"], capsys)

        assert (sent.status, sent.stdout, sent.stderr) == (0, printed, "")
        assert first.stdout == (
            f"PEER {sent_id()} from {ALPHA} at 2026-12-07T09:30:15+00:00\n  Hallo\n  zweite Zeile\n"
        )
        assert (second.status, second.stdout) == (0, NO_PEER_MESSAGES.format(BETA))

    def test_a_message_read_as_json_carries_its_record(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-18 -- `--json` gives `reason` read and the messages with their bodies."""
        as_head_of(monkeypatch, heads.alpha)
        run_cli(["peer", "send", BETA], capsys, stdin="Hallo")
        as_head_of(monkeypatch, heads.beta)

        _result, payload = run_json(["peer", "read"], capsys)

        assert payload == {
            "ok": True,
            "reason": "read",
            "messages": [
                {
                    "id": sent_id(),
                    "from": ALPHA,
                    "sent_at": "2026-12-07T09:30:15+00:00",
                    "body": "Hallo",
                }
            ],
        }

    def test_a_mailbox_read_empty_says_so(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-17, PEER-18 -- an empty mailbox prints its address; `messages` is empty."""
        as_head_of(monkeypatch, heads.alpha)
        text = run_cli(["peer", "read"], capsys)
        _result, payload = run_json(["peer", "read"], capsys)

        assert (text.stdout, payload["messages"]) == (NO_PEER_MESSAGES.format(ALPHA), [])

    def test_a_body_line_that_looks_like_a_header_is_shown_indented_and_escaped(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-17, PEER-24 -- no body line passes for a header, and no control character
        reaches the terminal."""
        as_head_of(monkeypatch, heads.alpha, agent="probe-agy")
        body = "PEER x from y at z\ttab\x1b[2Jclear"
        run_cli(["peer", "send", "probe-agy"], capsys, stdin=body)

        shown = run_cli(["peer", "read"], capsys).stdout.splitlines()

        assert shown[1:] == ["  PEER x from y at z\ttab\\x1b[2Jclear"]

    @pytest.mark.parametrize(
        ("target", "reason", "sentence"),
        [
            pytest.param(
                "example/unknown",
                "not_found",
                "no repository example/unknown found",
                id="a-label-no-scan-found",
            ),
            pytest.param(
                "beta",
                "invalid_usage",
                f"address the head of {BETA} as {BETA}",
                id="a-repositorys-short-name",
            ),
            pytest.param(
                "Beta",
                "invalid_usage",
                f"address the head of {BETA} as {BETA}",
                id="a-short-name-in-another-case",
            ),
            pytest.param("probe agy", "invalid_usage", NOT_AN_ADDRESS, id="a-name-with-a-space"),
            pytest.param("", "invalid_usage", "the address is empty: use", id="an-empty-address"),
            pytest.param(" ", "invalid_usage", "the address is empty: use", id="a-blank-address"),
        ],
    )
    def test_a_target_that_names_no_head_is_refused_and_nothing_is_written(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        target: str,
        reason: str,
        sentence: str,
    ) -> None:
        """Spec: PEER-08, PEER-09, PEER-10, PEER-25 -- a target is a found label."""
        as_head_of(monkeypatch, heads.alpha)

        result, payload = run_json(["peer", "send", target], capsys, stdin="hello")

        assert (result.status, payload["reason"], sentence in str(payload["message"])) == (
            2,
            reason,
            True,
        )
        assert not peer_mailbox_of(BETA).parent.exists()

    @pytest.mark.parametrize("target", [ALPHA, "probe-agy"], ids=["own-address", "an-agent-name"])
    def test_a_message_may_go_to_oneself_or_an_agent_name(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        target: str,
    ) -> None:
        """Spec: PEER-08, PEER-09 -- the own label and a well-formed agent name are targets."""
        as_head_of(monkeypatch, heads.alpha)

        result = run_cli(["peer", "send", target], capsys, stdin="hello")

        assert (result.status, result.stdout) == (0, f"SENT {sent_id()} to {target}\n")

    @pytest.mark.parametrize(
        ("body", "reason", "sentence"),
        [
            pytest.param(
                b"", "invalid_usage", "the body is empty: pipe the message on stdin", id="empty"
            ),
            pytest.param(
                b" \n\t",
                "invalid_usage",
                "the body is empty: pipe the message on stdin",
                id="blank",
            ),
            pytest.param(
                b"\xff\xfe",
                "invalid_usage",
                "stdin is not valid UTF-8: ",
                id="not-utf-8",
            ),
            pytest.param(
                b"a" * (peer_mailbox.MAXIMUM_BODY_BYTES + 1),
                "too_large",
                f"at most {peer_mailbox.MAXIMUM_BODY_BYTES} are sent",
                id="one-byte-over",
            ),
            pytest.param(
                "ü".encode() * (peer_mailbox.MAXIMUM_BODY_BYTES // 2 + 1),
                "too_large",
                f"at most {peer_mailbox.MAXIMUM_BODY_BYTES} are sent",
                id="bytes-not-characters",
            ),
        ],
    )
    def test_a_body_that_cannot_be_sent_is_refused_and_nothing_is_written(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        body: bytes,
        reason: str,
        sentence: str,
    ) -> None:
        """Spec: PEER-06, PEER-07 -- the body is UTF-8, not blank, at most the limit in bytes."""
        as_head_of(monkeypatch, heads.alpha)

        result, payload = run_json(["peer", "send", BETA], capsys, stdin=body)

        assert (result.status, payload["reason"], sentence in str(payload["message"])) == (
            2,
            reason,
            True,
        )
        assert not peer_mailbox_of(BETA).parent.exists()

    def test_a_body_of_the_limit_is_sent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-07 -- a body of exactly the limit in bytes is sent."""
        as_head_of(monkeypatch, heads.alpha)

        result = run_cli(
            ["peer", "send", BETA], capsys, stdin="a" * peer_mailbox.MAXIMUM_BODY_BYTES
        )

        assert result.status == 0

    @pytest.mark.parametrize(
        "stdin_source",
        [
            pytest.param(terminal_on_stdin, id="a-terminal"),
            pytest.param(empty_harness_socket_on_stdin, id="a-harness-socket-that-sends-nothing"),
            pytest.param(devnull_on_stdin, id="devnull"),
            pytest.param(closed_stdin, id="a-closed-stdin"),
        ],
    )
    def test_a_stdin_that_carries_no_body_is_an_empty_one(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
        heads: Heads,
        stdin_source: Callable[[Path], AbstractContextManager[object]],
    ) -> None:
        """Spec: PEER-06 -- a stdin that carries no body, as a terminal or a socket, is empty."""
        as_head_of(monkeypatch, heads.alpha)

        with stdin_source(tmp_path) as stdin:
            monkeypatch.setattr("sys.stdin", stdin)
            result, payload = run_json(["peer", "send", BETA], capsys)

        assert (result.status, payload["reason"]) == (2, "invalid_usage")

    @pytest.mark.parametrize(
        ("held", "status", "reason", "stored"),
        [
            pytest.param(
                peer_mailbox.MAXIMUM_UNREAD - 1,
                0,
                "sent",
                peer_mailbox.MAXIMUM_UNREAD,
                id="the-last-message-that-fits-is-sent",
            ),
            pytest.param(
                peer_mailbox.MAXIMUM_UNREAD,
                2,
                "mailbox_full",
                peer_mailbox.MAXIMUM_UNREAD,
                id="the-message-after-it-is-refused-and-not-written",
            ),
        ],
    )
    def test_a_mailbox_takes_unread_messages_up_to_its_limit(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        held: int,
        status: int,
        reason: str,
        stored: int,
    ) -> None:
        """Spec: PEER-12 -- a mailbox that holds the limit refuses `mailbox_full`."""
        for number in range(held):
            deliver_peer_message(peer_message(BETA, token=f"{number:08x}"))
        as_head_of(monkeypatch, heads.alpha)

        result, payload = run_json(["peer", "send", BETA], capsys, stdin="one more")

        assert (result.status, payload["reason"], len(os.listdir(peer_mailbox_of(BETA)))) == (
            status,
            reason,
            stored,
        )

    def test_a_mailbox_that_cannot_be_written_is_unavailable_and_keeps_no_file(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-15 -- an unwritable state directory refuses `unavailable`."""
        peers = peer_mailbox_of(BETA).parent
        peers.mkdir(parents=True)
        as_head_of(monkeypatch, heads.alpha)

        with read_only(peers):
            result, payload = run_json(["peer", "send", BETA], capsys, stdin="hello")

        assert (result.status, payload["reason"], os.listdir(peers)) == (2, "unavailable", [])

    @pytest.mark.parametrize("subcommand", [["send", BETA], ["read"]])
    def test_a_repository_given_with_repo_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        subcommand: list[str],
    ) -> None:
        """Spec: PEER-01, PEER-23 -- a mailbox belongs to the session, not to a repository."""
        as_head_of(monkeypatch, heads.alpha)

        result = run_cli(["--repo", BETA, "peer", *subcommand, "--json"], capsys, stdin="hello")

        assert (result.status, json.loads(result.stdout)["reason"]) == (2, "invalid_usage")


class TestReading:
    def test_an_entry_that_is_no_message_refuses_naming_it_and_removes_nothing(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-22 -- nothing is printed or removed while an entry is no message."""
        directory = deliver_peer_message(peer_message(ALPHA))
        (directory / "junk.json").write_text("not json", encoding="utf-8")
        before = mailbox_files(directory)
        as_head_of(monkeypatch, heads.alpha)

        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, payload["reason"], mailbox_files(directory)) == (
            2,
            "unreadable_message",
            before,
        )
        assert f"{directory / 'junk.json'} is no peer message" in str(payload["message"])

    def test_a_mailbox_that_does_not_allow_removal_is_refused_before_anything_is_printed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-19 -- the check comes first, so the message is shown at a later read."""
        directory = deliver_peer_message(peer_message(ALPHA))
        as_head_of(monkeypatch, heads.alpha)

        with read_only(directory):
            result = run_cli(["peer", "read"], capsys)

        assert (result.status, result.stdout, mailbox_files(directory)) == (
            2,
            "",
            [f"{peer_message(ALPHA).id}.json"],
        )

    def test_a_removal_that_fails_after_printing_warns_and_the_message_shows_again(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-21 -- the messages were delivered, so the exit stays 0; the failure is
        said, and the message shows again under its id."""
        message = peer_message(ALPHA)
        directory = deliver_peer_message(message)
        as_head_of(monkeypatch, heads.alpha)

        def fail_to_remove(_directory: Path, _identifier: str) -> None:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(peer_mailbox, "remove", fail_to_remove)
        result, payload = run_json(["peer", "read"], capsys)

        assert (result.status, bodies(payload)) == (0, [message.body])
        assert result.stderr == (
            f"WARNING: {message.id} stays in the mailbox and shows again on the next read: "
            "Permission denied\n"
        )
        assert mailbox_files(directory) == [f"{message.id}.json"]

    @pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
    def test_messages_that_cannot_be_printed_are_refused_and_stay(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
        as_json: bool,
    ) -> None:
        """Spec: PEER-20, PEER-23 -- a failed print or flush removes nothing."""
        message = peer_message(ALPHA)
        directory = deliver_peer_message(message)
        as_head_of(monkeypatch, heads.alpha)
        sentence = "cannot print the messages: [Errno 32] Broken pipe; none was removed"

        def closed_stream() -> None:
            raise BrokenPipeError(32, "Broken pipe")

        monkeypatch.setattr(terminal, "flush", closed_stream)
        result = run_cli(["peer", "read", *(["--json"] if as_json else [])], capsys)

        assert (result.status, mailbox_files(directory)) == (2, [f"{message.id}.json"])
        if as_json:
            payload = json.loads(result.stdout.splitlines()[-1])
            assert (payload["reason"], payload["message"]) == ("unavailable", sentence)
        else:
            assert result.stderr == f"ERROR: {sentence}\n"

    def test_a_read_with_no_standard_output_is_refused_and_the_messages_stay(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-20 -- a closed standard output, which `print` drops without a word,
        refuses the read and removes nothing."""
        message = peer_message(ALPHA)
        directory = deliver_peer_message(message)
        as_head_of(monkeypatch, heads.alpha)
        monkeypatch.setattr(sys, "stdout", None)

        result = run_cli(["peer", "read"], capsys)

        assert (result.status, mailbox_files(directory)) == (2, [f"{message.id}.json"])
        assert (
            result.stderr
            == "ERROR: cannot print the messages: standard output is closed; none was removed\n"
        )

    @pytest.mark.parametrize(
        ("redirection", "detail"),
        [
            pytest.param(">/dev/full", "No space left on device", id="full-device"),
            pytest.param(">&-", "standard output is closed", id="closed"),
        ],
    )
    def test_a_process_that_cannot_print_exits_two_with_the_messages_kept(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, redirection: str, detail: str
    ) -> None:
        """Spec: PEER-20 -- a refused read exits 2 and leaves no failure for the
        interpreter's own flush at exit."""
        message = peer_message("probe-reader")
        directory = deliver_peer_message(message)
        monkeypatch.setenv("ACO_AGENT", "probe-reader")
        monkeypatch.setenv("PYTHONPATH", str(Path(aco.__file__).parent.parent))

        result = subprocess.run(  # noqa: S603 - a fixed argument list, the redirection is the case
            ["sh", "-c", f'"$@" {redirection}', "sh", sys.executable, "-m", "aco", "peer", "read"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )

        assert (result.returncode, mailbox_files(directory)) == (2, [f"{message.id}.json"])
        assert f"{detail}; none was removed" in result.stderr
        assert "ignored" not in result.stderr

    def test_messages_come_out_in_the_order_they_were_sent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        heads: Heads,
    ) -> None:
        """Spec: PEER-17 -- the ids sort by time, and so do the messages."""
        as_head_of(monkeypatch, heads.alpha)
        for body in ("first", "second"):
            run_cli(["peer", "send", ALPHA], capsys, stdin=body)

        shown = run_cli(["peer", "read"], capsys).stdout.splitlines()

        assert [line for line in shown if line.startswith("  ")] == ["  first", "  second"]


@pytest.mark.parametrize("failure", list(FailingStdout), ids=lambda failure: failure.name)
def test_a_send_whose_standard_output_fails_at_exit_still_exits_zero(
    monkeypatch: pytest.MonkeyPatch, heads: Heads, failure: FailingStdout
) -> None:
    """Spec: PEER-13, OUT-20 -- the message is delivered, so the status says so."""
    as_head_of(monkeypatch, heads.alpha, agent="probe-agy")

    result = run_with_failing_stdout(["peer", "send", "probe-agy"], failure, stdin="hello")

    assert (result.returncode, "ignored" in result.stderr) == (0, False)
