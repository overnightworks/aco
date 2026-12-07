# `aco wait`

`aco wait ITEM --line N [--line N …] [--json]` waits on option lines of one
item and ends, exit `0`, as soon as one of the named lines is no longer open:
ruled, returned to its head or withdrawn. A session that has asked the
operator a card runs it in the background; the session wakes when the command
ends and reads the answer. `aco wait [--json]` with no item waits on the
repository's board and ends when `aco next` names an action or a line that
waited on the operator no longer does; a head with nothing to do runs it in the
background and wakes to pull; it also ends when a message is waiting for the
session in its peer mailbox, and `aco wait --peer [--json]` waits on that
mailbox alone, also outside a checkout. `--help` lists `--line`, `--peer` and
`--json`, each with a help line. This file owns the command, its `reason`
vocabulary and the signal that wakes it; `docs/specs/output.spec.md` owns the
`--json` envelope itself (OUT-01), `docs/specs/storage-pin.spec.md` the
state-ref forge gate (PIN-04), `docs/specs/peer.spec.md` the mailbox, its
address and its records (PEER-02, PEER-07). `<n>`
is the item's own number, a printed `#<n>` its `storage = "github"` form and
the item id under `storage = "state-ref"` (PIN-30); `<k>` the 1-based line
index `--line` names, the same index `rulings` prints. An open line is an
option line neither ruled nor returned to its head (RUL-02's `open`).

## Behavior table

Ruled by the operator.

| state \ trigger | `aco wait ITEM --line N` or `aco wait` | `--json` |
|---|---|---|
| every named line open | WAIT-01, WAIT-07, WAIT-08, WAIT-09 | WAIT-02 |
| a named line not open at the start | WAIT-03 | WAIT-02 |
| a named line ruled, returned or withdrawn while it waits | WAIT-01 | WAIT-02 |
| `N` out of range | WAIT-05, WAIT-22 | WAIT-11 |
| item does not exist, is a pull request, is closed, or its body is malformed | WAIT-04, WAIT-22 | WAIT-11 |
| `--repo` given, `storage = "state-ref"` | WAIT-06 | WAIT-11 |
| a forge failure at the start other than a rate limit, a forge failure that is not transient while it waits, or a signal that cannot be read | WAIT-10 | WAIT-10 |
| a transient forge failure other than a rate limit while it waits | WAIT-10, WAIT-29, WAIT-30 | — |
| a rate limit, at the start or while it waits, with or without an item | WAIT-22 | — |
| a ruling, return or withdrawal written by aco | WAIT-12 | — |
| the signal cannot be touched | WAIT-13 | — |
| no item, `aco next` names an action at the start or while it waits | WAIT-14, WAIT-15 | WAIT-16 |
| no item, a line that waited on the operator is no longer open | WAIT-14, WAIT-15 | WAIT-16 |
| no item, the only item has open option lines, none sent back | WAIT-26 | WAIT-14 |
| no item, a ruling written by aco, a closed blocker, a released claim or an `until` date that arrives | WAIT-17, WAIT-18, WAIT-19, WAIT-27, WAIT-28 | — |
| no item, the repository's probe moved and its open listings did not change | WAIT-27 | — |
| no item, a message in the session's mailbox | WAIT-32, WAIT-33 | WAIT-32 |
| no item, a recurring audit is due | WAIT-23, WAIT-25 | WAIT-25 |
| no item, an audit is not due or unavailable, or none is configured | WAIT-23, WAIT-24 | WAIT-25 |
| no item, a transient failure other than a rate limit while it waits | WAIT-20, WAIT-27, WAIT-29, WAIT-30 | — |
| no item, a failure that is not transient | WAIT-20 | WAIT-20 |
| `--line` without an item, or an item without `--line` | WAIT-21 | WAIT-21 |

The mailbox row records the operator's later word that the one `aco wait` a head runs wakes on a new message; every other row stands as it was.

- WAIT-01: `aco wait ITEM --line N` ends, exit `0`, as soon as one named line is no longer open, printing `CHANGED <label> line <k>: <state>` for each such named line (see E-WAIT-01).
  - The lines come in the item's order; a line named twice counts once.
  - `<state>` is the text `aco rulings` prints after the index (RUL-02, RUL-18, RUL-22): `ruled <ruling> <date>`, `with head <date>` or `withdrawn <date>`.
- WAIT-02: `--json` on the same call prints the envelope with `reason: "changed"`, then `"item": <n>, "lines": [{"index": <k>, "state": "<state>"}, …]`, the lines as WAIT-01 names them (see E-WAIT-01).
- WAIT-03: A named line that is not open when the command starts ends it at once, the same way as WAIT-01; a yes/no line is never open (see E-WAIT-02).
- WAIT-04: A missing item, a pull request, a closed item or a MALFORMED body refuses, exit `2`, before any waiting, once the first read answers (WAIT-22) (see E-WAIT-03):
  - a missing item: `<label> does not exist`; a pull request: `#<n> is a pull request, not an issue; wait needs an issue`
  - a closed item: `<label> is closed; there is nothing to wait for`
  - a MALFORMED body: `<label> <body defect sentence>; wait needs a valid aco block`; PIN-14/PIN-15's sentence replaces it under `state-ref`
- WAIT-05: `--line N` beyond the item's lines refuses `line <k> out of range: this item has <m> expectation line(s)`, exit `2`, before any waiting but a rate limit's (WAIT-22).
  - `<m>` counts withdrawn lines (see E-WAIT-03)
- WAIT-06: Under `storage = "state-ref"` it resolves the state-ref forge like `rule` (PIN-30's label); `--repo` there refuses the same as PIN-04.
- WAIT-07: The command reads the item once at its start (again under a rate limit, WAIT-22), then only the modification time of the signal file (WAIT-12), every two seconds; waiting costs no forge read.
  - It reads the item again when that time has moved, and ends or goes on waiting by WAIT-01; every read is fresh from the store, under `state-ref` a new fetch of the state ref.
- WAIT-08: Every ten minutes it reads the item again whether or not the signal moved, so a line changed outside aco (a hand edit, another machine) ends it too; after a rate limit the next read is WAIT-22's.
- WAIT-09: The command has no timeout and no other end of its own; the session that started it stops it.
- WAIT-10: A forge failure at the start, other than a rate limit (WAIT-22), refuses `ERROR: <sentence>`, exit `2`, `--json` `reason: "unavailable"`, as do an unreadable signal and a later non-transient failure:
  - `cannot watch the item's signal at <signal path>: <detail>`, before the item is read
  - a later read that fails transiently prints one `WARNING: the item could not be read, still waiting: <sentence>` to stderr for a run of failed reads; the wait goes on and the next read that answers decides (WAIT-01, WAIT-04)
- WAIT-11: `--json` on a refusal prints the envelope with the table's `reason` and the refusal sentence as `message`, exit `2` (see E-WAIT-03).
- WAIT-12: Every write of a ruled, returned or withdrawn line that aco makes touches one file per item, after the write has been verified (see E-WAIT-04):
  - the writers are `aco rule`, `aco withdraw --line`, the board's decision and the `record_answer` tool
  - the file is `item-signals/<digest>` under aco's state directory, `<digest>` the one that names the item's lock file (RULE-40)
  - `ask`, `step`, the board's step answer, `aco withdraw --step`, `aco rescope` and `aco item edit` never touch it
- WAIT-13: A signal that cannot be created or touched leaves the write standing, its result and exit status unchanged, and prints one warning line to stderr (see E-WAIT-04):
  - `WARNING: the ruling stands, but its signal at <signal path> could not be touched: <detail>`
  - a waiting session then learns the answer by WAIT-08
- WAIT-14: `aco wait [--json]` without an item ends, exit `0`, when `aco next` names an action or a line that waited on the operator at its previous read no longer does (see E-WAIT-05, E-WAIT-06).
  - It ends at once when `aco next` names an action at its start; it has no timeout (WAIT-09).
  - A line of an item that is no longer open is not reported.
- WAIT-26: An item that waits on the operator by NEXT-70 is no action: `aco wait` without an item does not end on it, and ends once one of its lines is ruled or sent back.
- WAIT-15: It prints `ACTIONABLE <label>` for the item `aco next` names, then `CHANGED <label> line <k>: <state>` (the WAIT-01 shape) for each changed line, in board order (see E-WAIT-05, E-WAIT-06).
- WAIT-16: `--json` prints `reason: "actionable"` with `"item": <n>` when an action is named, else `reason: "changed"`, and `"lines": [{"item": <n>, "index": <k>, "state": "<state>"}, …]` (see E-WAIT-05).
  - An `actionable` envelope carries `lines` only when lines changed too; a `changed` one always does (see E-WAIT-06).
- WAIT-17: Every two seconds it looks at the signal (WAIT-12) of each item with a line that waited on the operator at its last read, and reads only that item again when its signal moved (see E-WAIT-05).
  - A ruling through the board, `record_answer` or `aco rule` thus ends it in about two seconds, with the lines of that item that no longer wait; the board read is not needed and `aco next` is not asked.
  - A signal is first looked at after the read that found its item, so the item is read once more then: a ruling in between is not lost.
  - An item that is closed is not reported; one that no longer reads as an item is left to the next board read.
- WAIT-18: Every minute it checks whether the board may have changed; a check that finds a change asks for a read (WAIT-27, WAIT-28), and the state ref's tip asks for one outright:
  - under `storage = "github"`: one conditional request each for the repository's most recently updated issue and for each open blocker in another repository
  - under either storage: a read of the state ref's tip; under `state-ref` it is the only check
- WAIT-27: A probe hit on the repository's own issues makes it list the open issues and open pull requests, and it reads the board only if they differ from the last read's rows, update times aside.
  - a check that fails stays owed until one answers (WAIT-20, WAIT-22); it never replaces the hourly read (WAIT-19)
- WAIT-28: A hit on a blocker in another repository makes it read the board only when the probe's own answer shows that blocker closed, whether or not it was probed before.
- WAIT-29: An answer cut short or not JSON (`unexpected end of JSON input`, a 200 body that does not parse) is a transient failure: WAIT-10's or WAIT-20's warning once per run, and the wait goes on.
- WAIT-30: A warning or refusal of the wait holds no header line of the forge's answer.
- WAIT-19: It reads the board every hour, and on the first tick on or after 00:00 UTC of the earliest `until` date still ahead; the date is compared on each tick and found again after each read.
- WAIT-20: A forge answer "not modified" means unchanged, whatever the exit status of the call; "modified" means changed and its tag is sent back as it came (see E-WAIT-08):
  - a transient forge failure, or a failed read of the state ref's tip, prints one `WARNING: the board could not be read, still waiting: <sentence>` to stderr per run of failures; the wait goes on
  - a failure at the start other than a rate limit (WAIT-22), or any other failure, refuses `ERROR: <sentence>`, exit `2`, `--json` `reason: "unavailable"`
- WAIT-21: `--line` without an item, or an item without `--line`, refuses `wait needs an item together with --line, or neither of them`, exit `2`, `--json` `reason: "invalid_usage"` (see E-WAIT-07).
  - `aco wait ITEM --line N` is WAIT-01 to WAIT-13 unchanged.
- WAIT-22: A read or check refused under a rate limit (OUT-13), at the start or while it waits, prints the WAIT-10 or WAIT-20 warning with its sentence once per run of failures and goes on (see E-WAIT-09):
  - the next call to GitHub's REST API, a probe included, comes no earlier than the reset the sentence names and at least a minute later; a minute later when no reset was read
  - a run that began with another failure prints the warning once more when it meets the rate limit
  - a later failure without a reset never moves that time earlier; a moved signal causes no read before it; the state ref's own check goes on
  - the first read of the board stays owed to that time; the item's own first read answers before WAIT-04 and WAIT-05 apply
- WAIT-23: `aco wait` without an item also ends, exit `0`, when a recurring audit of `.aco/board.toml` is due as `aco next` names it (NEXT-62; see E-WAIT-10).
  - an audit that is not due or unavailable (NEXT-67) does not end it
  - `aco wait ITEM --line N` is unchanged.
- WAIT-24: Each board read lists an entry's anchor (NEXT-65) only when the newest trunk landing's commit or the day differs from the last complete listing's.
  - the due audits stay under that key
  - a listing with an unavailable audit is not kept, so the next read lists again; without an `audit` entry nothing is listed
- WAIT-25: It prints `AUDIT <name>` per due audit, in entry order, before `ACTIONABLE` and `CHANGED` (see E-WAIT-10).
  - `--json` always carries `"audits": [<name>, …]` last, `[]` when none is due
  - `--json` prints `reason: "audit_due"` when an audit is due and no action is named
  - `lines` follows WAIT-16 under every reason, so a due audit beside changed lines and no action prints `AUDIT` before `CHANGED`, with `reason: "audit_due"` and the `lines`; without an `audit` entry the output is WAIT-15's and WAIT-16's with the empty `audits` key only.

`reason`, by which refusal fired:

| refusal | `reason` |
|---|---|
| (the success) | `changed` |
| (the success, with an item) | `actionable` |
| (the success, a due audit and no item named) | `audit_due` |
| WAIT-04 (missing item, pull request, closed item, malformed body) | `invalid_item` |
| WAIT-05 (out of range) | `line_out_of_range` |
| WAIT-06 (`--repo` under `storage = state-ref`), WAIT-21, the parser's own refusals | `invalid_usage` |
| WAIT-10 and WAIT-20 (a forge failure at the start other than a rate limit or that is not transient, a signal that cannot be read) | `unavailable` |

## Audit notice

Decided by the head.

- WAIT-31: An audit made due by its distributor's close ends the wait at the next landing or day change, while `aco next` names it at once (see WAIT-24).

## Peer mail

Decided by the head.

- WAIT-32: `aco wait` without an item also ends, exit `0`, when a message is waiting in the session's peer mailbox (`docs/specs/peer.spec.md`), printing `PEER <id> from <from>` per message in id order before `AUDIT`, `ACTIONABLE` and `CHANGED` (see E-WAIT-11).
  - `--json` prints `reason: "peer"` when messages alone ended it, with `"messages": [{"id": "<id>", "from": "<from>"}, …]` and `"audits"` last.
  - When the board ended it in the same check, `reason` is the board's and `messages` comes before `audits`.
  - Without a message the output is WAIT-14 to WAIT-25's, byte for byte.
- WAIT-33: The mailbox is looked at before the board's first read and at every tick of two seconds; a message held at the start ends the wait at once, with no forge read.
- WAIT-34: A session with no address (PEER-02) waits on the board alone and says nothing: no identity, a lane worktree, a Claude or Grok session at the root, no config file.
  - Any other trouble with finding the address prints one `WARNING: peer mail is not watched: <sentence>` to stderr and the wait goes on; bare `aco wait` never newly refuses because of mail.
  - At the root bare `aco wait` is as before.
- WAIT-35: `aco wait --peer [--json]` waits on the session's mailbox alone, also outside a checkout, and ends at once or within two seconds of a message; it reads no item, board, board configuration or forge, and prints WAIT-32's lines (see E-WAIT-12).
  - `--json` prints `reason: "peer"` and `messages`, without `audits`.
- WAIT-36: `--peer` with an item, `--line` or `--repo` refuses `--peer waits on this session's mailbox alone: drop the item, --line and --repo`, exit `2`, `reason: "invalid_usage"`.
  - Bare `aco wait` with `--repo` still watches the session's own mailbox, for the address belongs to the session.
- WAIT-37: `aco wait --peer` without an address refuses PEER-02's sentence, `reason: "no_address"`; a mailbox that cannot be listed refuses `cannot use the mailbox at <path>: <detail>`, `reason: "unavailable"`; both exit `2`.
  - Bare `aco wait` prints the WARNING of WAIT-34 once instead and goes on.
- WAIT-38: `aco wait --peer` ends on an entry that is no message with PEER-10's sentence, exit `2`, `reason: "unreadable_message"`.
  - Bare `aco wait` prints that sentence once as `WARNING: <sentence>`, skips the entry and goes on; a later valid message still ends it.
- WAIT-39: No wait removes or changes a message; `aco peer read` does. `aco wait ITEM --line N` never looks at the mailbox.

`reason` of the mailbox wait, beside the table above:

| refusal | `reason` |
|---|---|
| (the success, messages alone) | `peer` |
| WAIT-36 | `invalid_usage` |
| WAIT-37 (no address) | `no_address` |
| WAIT-37 (a mailbox that cannot be listed) | `unavailable` |
| WAIT-38 | `unreadable_message` |

## Never

- `aco wait` never writes: it reads the item or the board, the signals' modification times, the forge's answers and the session's peer mailbox, nothing else.
- `aco wait` never ends on its own: no timeout, no limit of reads (WAIT-09).
- `aco wait` never reports a change it did not read: a signal or an answer only makes it read sooner, the item's lines and `aco next` decide (WAIT-07, WAIT-14).
- `aco wait` never pushes into a session: the head that ran it wakes when the command ends.
- A failed signal never fails a ruling, a return or a withdrawal (WAIT-13).
- The signal records nothing about who asked or who waits: a session that restarts starts `aco wait` again.
- `aco wait` never tells who changed the line.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local
bare repository with `main` at one commit, a git identity and `origin/HEAD`;
`<item-id>` is the state-ref id a session itself minted, `<today>` the
runner's own UTC date. Each example starts from the same item: line 1 a ruled
yes/no line, lines 2 and 3 open option lines.

### E-WAIT-01 — a line ruled while the command waits, text and `--json`

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with the three lines above

Started in one shell while nobody has ruled either line, then
`aco rule <item-id> --line 3 --option A --via chat` run in another:

```console
$ aco wait <item-id> --line 2 --line 3
CHANGED <item-id> line 3: ruled A <today>
exit 0
```

With `--json`, the same run ends with:

```console
$ aco wait <item-id> --line 2 --line 3 --json
{"ok": true, "reason": "changed", "item": <n>, "lines": [{"index": 3, "state": "ruled A <today>"}]}
exit 0
```

Each `aco wait` ends within a few seconds of the ruling; it read the item once
at its start and once more when the signal moved.

### E-WAIT-02 — a line that is not open at the start ends the command at once

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with the three lines above, line 2 withdrawn

```console
$ aco wait <item-id> --line 1 --line 2 --line 3
CHANGED <item-id> line 1: ruled yes <today>
CHANGED <item-id> line 2: withdrawn <today>
exit 0
```

### E-WAIT-03 — refusals before any waiting

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with the three lines above

```console
$ aco wait <item-id> --line 4
2> ERROR: line 4 out of range: this item has 3 expectation line(s)
exit 2
$ aco wait <item-id> --line 4 --json
2> ERROR: line 4 out of range: this item has 3 expectation line(s)
{"ok": false, "reason": "line_out_of_range", "message": "line 4 out of range: this item has 3 expectation line(s)"}
exit 2
```

### E-WAIT-04 — the signal after a ruling, and a signal that cannot be touched

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with the three lines above, `XDG_STATE_HOME` naming a directory

```console
$ aco rule <item-id> --line 2 --option A --via chat
RULED <item-id> line 2 A; 1 line(s) still open
exit 0
```

`<state>/aco/item-signals/<digest>` exists, `<digest>` the name of the item's file under `<state>/aco/item-locks/`. The same call with `<state>/aco/item-signals` a regular file prints `RULED …` as above, exit `0`, and on stderr:

```console
2> WARNING: the ruling stands, but its signal at <state>/aco/item-signals/<digest> could not be touched: <detail>
```

### E-WAIT-05 — an idle head waits on the board and a card is ruled

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open, carrying a `wait` naming `operator`, with the three lines above and no other open item

Started in one shell, then `aco rule <item-id> --line 3 --option A --via chat` run in another:

```console
$ aco wait
CHANGED <item-id> line 3: ruled A <today>
exit 0
$ aco wait --json
{"ok": true, "reason": "changed", "lines": [{"item": "<item-id>", "index": 3, "state": "ruled A <today>"}], "audits": []}
exit 0
```

Each ends within a few seconds of the ruling.

### E-WAIT-06 — an action at the start

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open and unclaimed, with a complete `aco` block and no blocker

```console
$ aco wait
ACTIONABLE <item-id>
exit 0
$ aco wait --json
{"ok": true, "reason": "actionable", "item": "<item-id>", "audits": []}
exit 0
```

A blocker in another repository that closes, a claim that is released or an `until` date that arrives ends it the same way, within a minute, a minute and the day's first tick respectively.

### E-WAIT-07 — half a target

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

```console
$ aco wait <item-id>
2> ERROR: wait needs an item together with --line, or neither of them
exit 2
$ aco wait --line 2 --json
2> ERROR: wait needs an item together with --line, or neither of them
{"ok": false, "reason": "invalid_usage", "message": "wait needs an item together with --line, or neither of them"}
exit 2
```

### E-WAIT-08 — a failure while it waits

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, the remote unreachable for two minutes while `aco wait` runs

```console
$ aco wait
2> WARNING: the board could not be read, still waiting: <sentence>
exit 0
```

The warning appears once for the failed minutes; the wait goes on and ends by WAIT-14 once the remote answers.

### E-WAIT-09 — a rate limit at the start

Setup: bare-remote, bootstrapped, `storage = "github"`, fake `gh` answering REST with a rate limit that resets at 2026-11-19T20:15:27Z, `aco wait` started at 20:00:00Z, item `#50` open and claimable

```console
$ aco wait
2> WARNING: the board could not be read, still waiting: GitHub's REST rate limit is reached; it resets at 2026-11-19T20:15:27Z
ACTIONABLE #50
exit 0
```

The warning appears once; no call goes to GitHub before 20:15:27Z, where the board is read and the wait ends by WAIT-14.

### E-WAIT-10 — a recurring audit is due

Setup: bare-remote, bootstrapped, `storage = "github"`, an `audit` entry named `tests` in `.aco/board.toml` that is due by NEXT-62, no actionable item

```console
$ aco wait
AUDIT tests
exit 0
$ aco wait --json
{"ok": true, "reason": "audit_due", "audits": ["tests"]}
exit 0
```

With item `#50` actionable too, the text is `AUDIT tests` then `ACTIONABLE #50`, and `--json` has `reason: "actionable"`, `"item": 50` and `"audits": ["tests"]`.

### E-WAIT-11 — a message ends the wait of a head in its checkout

Setup: two checkouts under the configured root, `example/alpha` and `example/beta`, no actionable item in either; a Claude session in `example/beta` runs `aco wait`, and a Claude session in `example/alpha` runs `aco peer send example/beta` (PEER-06)

```console
$ aco wait
PEER 1796635815000-0a1b2c3d from example/alpha
exit 0
$ aco wait --json
{"ok": true, "reason": "peer", "messages": [{"id": "1796635815000-0a1b2c3d", "from": "example/alpha"}], "audits": []}
exit 0
```

Each ends within about two seconds of the send. `aco peer read` then prints the message once (PEER-08).

### E-WAIT-12 — a head at the root waits on its mailbox alone

Setup: the shell is in the configured root, `ACO_AGENT=probe-agy`, no checkout

```console
$ aco wait --peer
PEER 1796635815000-0a1b2c3d from example/alpha
exit 0
$ aco wait 7 --line 1 --peer
2> ERROR: --peer waits on this session's mailbox alone: drop the item, --line and --repo
exit 2
```

A session with no address refuses instead:

```console
$ aco wait --peer --json
2> ERROR: this session has no peer address: set ACO_AGENT to your head's name
{"ok": false, "reason": "no_address", "message": "this session has no peer address: set ACO_AGENT to your head's name"}
exit 2
```
