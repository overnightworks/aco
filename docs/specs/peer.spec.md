# `aco peer`

`aco peer send ADDRESS [--json]` leaves the message on stdin in the mailbox of one head on this machine; `aco peer read [--json]` prints this session's messages once and removes them. A message is a short piece of text from one session to another: it carries no meaning, consent, ruling, grant, verdict or change of scope, and a request that must last goes onto the board. `aco wait` ends when a message is waiting (`docs/specs/wait.spec.md`, WAIT-32 to WAIT-46). `<state>` is aco's state directory, `$XDG_STATE_HOME/aco` when that is absolute, else `~/.local/state/aco`; the mailboxes live under `<state>/peer/` and belong to the machine, not to a board. `docs/specs/output.spec.md` owns the `--json` envelope; this file owns the `reason` vocabulary of the command.

## Behavior table

Decided by the head.

| state \ trigger | `aco peer send ADDRESS` | `aco peer read` | `--json` |
|---|---|---|---|
| `--repo` given | PEER-01 | PEER-01 | PEER-23 |
| the session has no address, its root cannot be scanned, or git fails in its checkout | PEER-02, PEER-03, PEER-04, PEER-05 | PEER-02, PEER-03, PEER-04, PEER-05 | PEER-23 |
| a body that is blank, not UTF-8 or over 4096 bytes | PEER-06, PEER-07 | — | PEER-23 |
| a target that is no head | PEER-08, PEER-09, PEER-10, PEER-25 | — | PEER-23 |
| 64 unread messages in the target's mailbox | PEER-12 | — | PEER-23 |
| a message sent | PEER-11, PEER-13, PEER-16 | — | PEER-14 |
| messages waiting | — | PEER-17, PEER-19, PEER-24 | PEER-18 |
| no message waiting | — | PEER-17 | PEER-18 |
| an entry of the mailbox that is no message | — | PEER-22 | PEER-23 |
| a mailbox that cannot be listed or removed from, messages that cannot be printed | PEER-15 | PEER-15, PEER-19, PEER-20, PEER-21 | PEER-23 |

- PEER-01: `--repo` before `peer` refuses `peer takes no --repo: a mailbox belongs to the session`, exit `2`, `reason: "invalid_usage"` (see E-PEER-02).
- PEER-02: `ACO_AGENT` of up to 64 letters, digits, `.`, `_` and `-`, starting alphanumeric, is the address; another value refuses `ACO_AGENT <value> is no peer address: use <that rule>`, `reason: "no_address"`.
- PEER-03: Without `ACO_AGENT`, a session that names itself by `CLAUDE_CODE_SESSION_ID` or `GROK_SESSION_ID` and stands in a main checkout under the configured root has that checkout's `owner/name`.
- PEER-04: Any other session refuses `this session has no peer address: set ACO_AGENT to your head's name`, `reason: "no_address"`: a lane worktree, the root itself, no identity (see E-PEER-02).
- PEER-05: A root that cannot be read, or a git read that fails in the session's checkout, refuses with the scan's or git's own sentence, `reason: "unavailable"`.
- PEER-06: A blank or absent stdin refuses `the body is empty: pipe the message on stdin`, a non-UTF-8 one `stdin is not valid UTF-8: <error>; pipe the body as UTF-8 text`, `reason: "invalid_usage"`.
- PEER-07: A body over 4096 bytes refuses `the body is <n> bytes; at most 4096 are sent`, `reason: "too_large"`.
- PEER-08: `ADDRESS` with a `/` is the `owner/name` of a repository found under the root, else `no repository <label> found`, `reason: "not_found"`.
- PEER-09: An address without a `/` follows PEER-02's shape rule, else `<address> is no peer address: use <that rule>, or the owner/name of a repository`, `reason: "invalid_usage"`.
- PEER-10: An address equal to a found repository's short name in any case refuses `address the head of <label> as <label>`, `reason: "invalid_usage"`.
- PEER-11: The sender is the session's own address; no flag names it.
- PEER-12: A mailbox holds at most 64 unread messages; the 65th refuses `<address>'s mailbox holds 64 unread messages; send again once its head has read them`, `reason: "mailbox_full"`, writing nothing.
- PEER-13: A message is written as `<state>/peer/<digest>/<id>.json`, `<digest>` the SHA-256 of the lowercased address, modes `0700` and `0600`; it prints `SENT <id> to <address>`, exit `0` (see E-PEER-01).
- PEER-14: `send --json` prints `reason: "sent"`, `"id": "<id>"` and `"to": "<address>"`.
- PEER-15: A mailbox that cannot be written or listed refuses `cannot use the mailbox at <path>: <detail>`, `reason: "unavailable"`, and writes nothing.
- PEER-16: A record is a JSON object with `version` `1`, `id`, `from`, `to`, `sent_at` and `body`; `<id>` is thirteen digits of epoch milliseconds, `-` and eight hex characters.
- PEER-17: `read` prints per message in id order `PEER <id> from <from> at <sent_at>` and the body as PEER-24 shows it; none prints `NO PEER MESSAGES for <address>`.
- PEER-18: `read --json` prints `reason: "read"` and `"messages": [{"id", "from", "sent_at", "body"}, …]`, `[]` when none (see E-PEER-03).
- PEER-19: `read` prints, then removes; a mailbox that does not allow removal refuses `cannot use the mailbox at <path>: it is not writable`, `reason: "unavailable"`, before printing, and the message stays.
- PEER-20: A print or flush that fails removes nothing: `cannot print the messages: <detail>; none was removed`, `reason: "unavailable"`.
- PEER-21: A removal that fails after printing prints `WARNING: <id> stays in the mailbox and shows again on the next read: <detail>` to stderr per message; the exit stays `0`.
- PEER-22: A non-record entry refuses `<path> is no peer message: <detail>; remove it by hand`, `reason: "unreadable_message"`, before printing or removing; `.incoming-` files are no entries (see E-PEER-04).
- PEER-23: `--json` on a refusal prints the envelope with the `reason` named above and the sentence as `message`, exit `2`.
- PEER-24: A body prints with each line indented two spaces and each display control but the line feed and TAB shown as its escape (NEXT-37).
- PEER-25: An empty or blank address refuses `the address is empty: use <that rule>, or the owner/name of a repository`, `reason: "invalid_usage"` (see E-PEER-05).

## Never

- `aco peer` never calls a forge and never reads a board.
- Only `aco peer read` removes a message; no wait does, and nothing deletes by age.
- A message never gets meaning from aco: it is not a claim, a ruling, a grant or a scope change.
- The sender is never taken from an argument; the address is a tripwire for cooperative agents, not a boundary: every process of the operator's OS user can read and write any mailbox.

## Examples

Setup: the configured root holds two checkouts, `example/alpha` and `example/beta`; the sending session is a Claude session standing in the first, the receiving one in the second; the time is `2026-12-07T09:30:15+00:00`.

### E-PEER-01 -- a message is sent and read once

Setup: `note.txt` holds the line `Review is ready.`

```console
$ aco peer send example/beta < note.txt
SENT 1796635815000-0a1b2c3d to example/beta
exit 0
```

In the second checkout:

```console
$ aco peer read
PEER 1796635815000-0a1b2c3d from example/alpha at 2026-12-07T09:30:15+00:00
  Review is ready.
exit 0
$ aco peer read
NO PEER MESSAGES for example/beta
exit 0
```

### E-PEER-02 -- a session without an address, and `--repo`

Setup: a Claude session in a lane worktree, `ACO_AGENT` unset

```console
$ aco peer read
2> ERROR: this session has no peer address: set ACO_AGENT to your head's name
exit 2
$ aco --repo example/beta peer read --json
2> ERROR: peer takes no --repo: a mailbox belongs to the session
{"ok": false, "reason": "invalid_usage", "message": "peer takes no --repo: a mailbox belongs to the session"}
exit 2
```

### E-PEER-03 -- a message read as `--json`

Setup: the mailbox of `example/beta` holds the message of E-PEER-01

```console
$ aco peer read --json
{"ok": true, "reason": "read", "messages": [{"id": "1796635815000-0a1b2c3d", "from": "example/alpha", "sent_at": "2026-12-07T09:30:15+00:00", "body": "Review is ready.\n"}]}
exit 0
```

### E-PEER-04 -- an entry that is no message

Setup: the mailbox holds a valid message and a file `junk.json` with the text `not json`

```console
$ aco peer read
2> ERROR: <state>/peer/<digest>/junk.json is no peer message: Expecting value: line 1 column 1 (char 0); remove it by hand
exit 2
```

Nothing was printed and both files are still there.

### E-PEER-05 -- an empty address

Setup: `ACO_AGENT` is `probe`, so the session has an address.

```console
$ echo hello | aco peer send ''
2> ERROR: the address is empty: use letters, digits, '.', '_' and '-', starting with a letter or a digit, at most 64 characters, or the owner/name of a repository
exit 2
```
