# `aco peer`

`aco peer send ADDRESS [--json]` leaves the message on stdin in the mailbox of one head on this machine; `aco peer read [--json]` prints this session's messages once and removes them. A message is a short piece of text from one session to another: it carries no meaning, consent, ruling, grant, verdict or change of scope, and a request that must last goes onto the board. `aco wait` ends when a message is waiting (`docs/specs/wait.spec.md`, WAIT-32 to WAIT-39). `<state>` is aco's state directory, `$XDG_STATE_HOME/aco` when that is absolute, else `~/.local/state/aco`; the mailboxes live under `<state>/peer/` and belong to the machine, not to a board. `docs/specs/output.spec.md` owns the `--json` envelope; this file owns the `reason` vocabulary of the command.

## Behavior table

Decided by the head.

| state \ trigger | `aco peer send ADDRESS` | `aco peer read` | `--json` |
|---|---|---|---|
| `--repo` given | PEER-01 | PEER-01 | PEER-11 |
| the session has no address, or its root cannot be scanned | PEER-02 | PEER-02 | PEER-11 |
| a body that is blank, not UTF-8 or over 4096 bytes | PEER-03 | — | PEER-11 |
| a target that is no head | PEER-04 | — | PEER-11 |
| 64 unread messages in the target's mailbox | PEER-05 | — | PEER-11 |
| a message sent | PEER-06, PEER-07 | — | PEER-06 |
| messages waiting | — | PEER-08, PEER-09 | PEER-08 |
| no message waiting | — | PEER-08 | PEER-08 |
| an entry of the mailbox that is no message | — | PEER-10 | PEER-11 |
| a mailbox that cannot be listed or removed from, messages that cannot be printed | PEER-06 | PEER-09 | PEER-11 |

- PEER-01: `--repo` before `peer` refuses `peer takes no --repo: a mailbox belongs to the session`, exit `2`, `reason: "invalid_usage"` (see E-PEER-02).
- PEER-02: A set `ACO_AGENT` is the session's address when it is letters, digits, `.`, `_` and `-`, starting with a letter or a digit, at most 64 characters; any other value refuses `ACO_AGENT <value> is no peer address: <that rule>`, `reason: "no_address"`.
  - Without `ACO_AGENT`, a session that names itself by `CLAUDE_CODE_SESSION_ID` or `GROK_SESSION_ID` and stands in a main checkout under the configured root has that checkout's `owner/name`.
  - Any other session refuses `this session has no peer address: set ACO_AGENT to your head's name`, `reason: "no_address"`: a lane worktree, the root itself, no identity (see E-PEER-02).
  - A root that cannot be read refuses with the scan's own sentence, `reason: "unavailable"`.
  - `ACO_AGENT`'s validation for claims is unchanged; only an address is held to this shape.
- PEER-03: The body is the whole of stdin, UTF-8 text, not blank, at most 4096 bytes; a blank one or none refuses `the body is empty: pipe the message on stdin`, `reason: "invalid_usage"`, one over refuses `the body is <n> bytes; at most 4096 are sent`, `reason: "too_large"`.
- PEER-04: `ADDRESS` with a `/` is the `owner/name` of a repository found under the root, else `no repository <label> found`, `reason: "not_found"`.
  - An address without a `/` follows PEER-02's shape rule, else `<address> is no peer address: <that rule>, or the owner/name of a repository`, `reason: "invalid_usage"`.
  - One that equals a found repository's short name in any case refuses `address the head of <label> as <label>`, `reason: "invalid_usage"`.
  - The sender is the session's own address; there is no flag for it.
- PEER-05: A mailbox holds at most 64 unread messages; the 65th refuses `<address>'s mailbox holds 64 unread messages; send again once its head has read them`, `reason: "mailbox_full"`, writing nothing. Senders racing at the limit may pass it.
- PEER-06: A message is written whole as `<state>/peer/<digest>/<id>.json`, `<digest>` the SHA-256 of the lowercased address, directories `0700` and the file `0600`; it prints `SENT <id> to <address>`, exit `0` (see E-PEER-01).
  - `--json` prints `reason: "sent"`, `"id": "<id>"`, `"to": "<address>"`.
  - A mailbox that cannot be written refuses `cannot use the mailbox at <path>: <detail>`, `reason: "unavailable"`, writing nothing.
- PEER-07: A record is a JSON object with `version` `1`, `id`, `from`, `to`, `sent_at` and `body`. `<id>` is thirteen digits of epoch milliseconds, `-` and eight hex characters, so ids sort by time; a same-name record in the same millisecond is replaced.
- PEER-08: `aco peer read` prints, per message in id order, `PEER <id> from <from> at <sent_at>` and the body with each line indented by two spaces and control characters shown as escapes; no message prints `NO PEER MESSAGES for <address>` (see E-PEER-01, E-PEER-03).
  - `--json` prints `reason: "read"` and `"messages": [{"id", "from", "sent_at", "body"}, …]`, `[]` when none.
- PEER-09: `read` prints, then removes: before printing it checks the mailbox allows removal, else `cannot use the mailbox at <path>: it is not writable`, `reason: "unavailable"`, and a message stays.
  - A print or flush that fails removes nothing: `cannot print the messages: <detail>; none was removed`, `reason: "unavailable"`.
  - A removal that fails after printing prints `WARNING: <id> stays in the mailbox and shows again on the next read: <detail>` to stderr per message; the exit stays `0`, and the message shows again under the same id.
- PEER-10: An entry that is no record refuses `<path> is no peer message: <detail>; remove it by hand`, exit `2`, `reason: "unreadable_message"`, before anything is printed or removed (see E-PEER-04). Files of an unfinished write (`.incoming-…`) are no entries.
- PEER-11: `--json` on a refusal prints the envelope with the `reason` named above and the sentence as `message`, exit `2`; `reason`s are `invalid_usage`, `no_address`, `not_found`, `too_large`, `mailbox_full`, `unreadable_message` and `unavailable`.

## Never

- `aco peer` never calls a forge and never reads a board.
- Only `aco peer read` removes a message; no wait does, and nothing deletes by age.
- A message never gets meaning from aco: it is not a claim, a ruling, a grant or a scope change.
- The sender is never taken from an argument; the address is a tripwire for cooperative agents, not a boundary: every process of the operator's OS user can read and write any mailbox.

## Examples

Setup: the configured root holds two checkouts, `example/alpha` and `example/beta`; the sending session is a Claude session standing in the first, the receiving one in the second; the time is `2026-12-07T09:30:15+00:00`.

### E-PEER-01 -- a message is sent and read once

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
