# The `--json` envelope

Every migrated command's `--json` object is built and printed through one
shared, nameless envelope. This file owns the envelope's own
shape -- key order, when `ok` is `true`, and what `reason` and `message`
may and may not carry -- and applies to every command whose own spec cites
`OUT-nn`; `rule`, `brief`, `release`, `cut`, `item` and `fleet-plans` each name their
own `reason` vocabulary with examples (`docs/specs/rule.spec.md`,
`docs/specs/brief.spec.md`, `docs/specs/release.spec.md`, `docs/specs/cut.spec.md`,
`docs/specs/item.spec.md`, `docs/specs/fleet-plans.spec.md`). Every `--json` command's
own spec cites this file, including the refusals that fire
before the
named command starts (OUT-05) and the ones the argument parser itself
raises on the way into a command that declares `--json` (OUT-06). It also
owns the sentences and the four `reason` tokens, `overwritten`, `not_verified`, `changed` and
`not_written`, of a body write the forge's check answers (OUT-10, OUT-11, OUT-15 to OUT-19), shared
by every writer that answers it, and the `reason` token `unreachable` of a refusal
whose cause is a forge aco could not reach or a GitHub rate limit (OUT-12), shared by every
command that gives it, and the sentence of a GitHub rate limit (OUT-13).

## Behavior table

| state \ trigger | `--json` |
|---|---|
| a migrated command's own success | OUT-01, OUT-02 |
| a migrated command's own refusal | OUT-01, OUT-03 |
| a refusal before the named command starts | OUT-01, OUT-05 |
| a refusal the argument parser itself raises | OUT-01, OUT-06 |
| `--repo` given a value not shaped OWNER/REPO | OUT-08 |
| a long option spelled short of its full name | OUT-09 |
| a body write the forge's check finds overwritten or not verified | OUT-10, OUT-11 |
| a body write the forge's check refuses before writing | OUT-15 to OUT-19 |
| a refusal whose cause is a forge aco could not reach | OUT-12 |
| standard output failing at the command's final flush | OUT-20 |
| `gh` writing to standard error | OUT-21 |
| a write that would publish the board's access token | OUT-22 |
| a failed `gh` call whose answer had an error status | OUT-23 |
| a GitHub call refused under a rate limit | OUT-12, OUT-13, OUT-14 |

## The envelope

Decided by the head.

- OUT-01: Every migrated command's `--json` object prints `ok` first and `reason` second, in that order, before any of the command's own payload keys.
- OUT-02: `ok` is `true` only for that command's own success outcome; `reason` is always one stable token from that command's own enum or a shared one this file owns (OUT-11), never a free sentence.
- OUT-03: A refusal's `reason` names its enum member, never an `error` object; an optional `message` -- the refusal's own sentence, as its text form prints it -- is always the last key.
- OUT-05: A refusal raised before the named command starts -- a missing identity, `release`'s branch checks -- prints this envelope, `reason` `precondition_failed`, its sentence as `message`.
- OUT-06: A parser refusal on a command declaring `--json` -- an unknown flag, a missing required one, an unreadable positional -- prints this envelope, `invalid_usage`, exit `2` (see E-OUT-04).
- OUT-07: The exit code answers before the object does: a refusal is never exit `0`, so a caller reads the code, then `ok` and `reason`, then the payload keys.
- OUT-08: On every command, `--repo` not shaped OWNER/REPO refuses `repository must be OWNER/REPO, not '<value>'`, exit `2`, before any git or forge call; with `--json` as OUT-06 (see E-OUT-05).
- OUT-09: On every command, a long option spelled short of its full name is never read as that option: it is a parser refusal, exit `2`, with `--json` as OUT-06 (see E-OUT-06).
- OUT-10: A body write the check finds overwritten, written over an unread change (`kept`: it stands only in the edit history) or not verified refuses with the check's sentence, exit `2`; the body was written.
- OUT-11: Under `--json`, OUT-10 gives `reason: "overwritten"` with `kept` (true: it stands; false: a later one replaced it) after the payload, or `"not_verified"` without `kept`; `message` is last (E-OUT-07).
- OUT-12: Under `--json`, a refusal from an unreachable forge (a timeout, an HTTP 5xx, a DNS or connect failure) or a GitHub rate limit carries `reason: "unreachable"` where its command gives it, exit `2`.
- OUT-13: A GitHub call refused under a rate limit is told by one sentence, alone as `ERROR: <sentence>` or as the cause inside a command's own sentence, exit `2`, never as a permission refusal (see E-OUT-07).
- OUT-14: In OUT-13's sentence `<time>` is the refused response's `X-RateLimit-Reset`; a response naming none, or one more than two hours ahead, gives the could-not-be-read form. No further call reads a reset.
- OUT-15: Before a GitHub issue-body write aco reads the issue's body, newest revision and last transfer once; a body changed since aco read it refuses with the check's sentence, exit `2`, nothing written.
- OUT-16: Under `--json`, OUT-15 gives `reason: "changed"` with `recorded` (true: a revision aco had not read; false: a change GitHub made without a revision) after the payload; `message` stays last.
- OUT-17: When OUT-15's read fails the write refuses `#<n> body not written: its edit history could not be read (<cause>)`, exit `2`, nothing written; under `--json` `reason: "not_written"`, `message` last.
- OUT-18: A body that differs from its newest revision with no transfer after that revision refuses as OUT-15 says, with the check's other sentence.
- OUT-19: A body equal to the newest revision, an issue with no revision or a deleted newest revision, and an issue transferred after its newest revision are written.
- OUT-20: A failing final flush of standard output keeps the exit status and prints no `Exception ignored`; a closed pipe adds nothing, else stderr gets `WARNING: standard output failed: <error>`.
- OUT-21: What `gh` writes to standard error while it exits 0 changes no aco answer, kept answer or call record; a `gh` call that fails is reported with its error text as before.
- OUT-22: A text bound for GitHub, or an item body for the state-ref store, that holds the board's address with its token refuses, exit `2`, and is not written (see E-OUT-09).
- OUT-23: A failed `gh` call answered HTTP 400 or above, whose text does not name that status, is told as `GitHub answered HTTP <status>: <text>`; a rate limit keeps OUT-13's sentence.
- OUT-04 (retired).
- The check's sentence is `#<n> body written, but overwritten in the meantime by <editor> at <time>`, `#<n> body written over a change by <editor> at <time> aco had not read; that change is only in the edit history` (`kept` true) or `#<n> body written, not verified (<cause>)`.
- In OUT-10 and its sentence, a change aco had not read is one saved between OUT-15's read and the PATCH.
- OUT-15's sentence is `#<n> body not written: changed by <editor> at <time> after aco read it; read it again and repeat the change` (`recorded` true), OUT-18's `#<n> body not written: it differs from its newest revision by <editor> at <time> without a revision of its own; restore that revision first: aco item edit <n> --restore-revision` (`recorded` false); `<editor>` and `<time>` are the newest revision's, `an unknown editor` and `an unknown time` when it has none.
- In OUT-22 that address is `http://127.0.0.1` or `http://localhost`, any port or none, with `#t=` and 43 or more of `A-Z a-z 0-9 _ -`, and the sentence is `the text holds the local board's address with its access token; use the item's own GitHub link, and give the board link only in chat`.
- In OUT-22 a state-ref close or retype of an item that already holds such an address writes it unchanged and is not refused.
- The rate-limit sentence is `GitHub's <GraphQL|REST|search> rate limit is reached; it resets at <time>`, with `<time>` in UTC as `YYYY-MM-DDTHH:MM:SSZ` also when it is already past, `GitHub's <GraphQL|REST|search> rate limit is reached; its reset time could not be read`, or `GitHub's secondary rate limit is reached; try again in a minute`.
- A forge that answered and refused (a 404, a 403 that names no rate limit) is not unreachable: it keeps its command's own token, and the text form keeps its sentence either way.

## Never

- This file never lists a command's own vocabulary: `rule` and `brief` each document their own `reason` members, with examples, in their own spec.
- `ok`/`reason` never reorder around a command's payload: `reason` is always the second key, never last, never interleaved with structured detail keys.
- `message` never carries structured data: every structured detail (`item`, `index`, `claim`, `checks`, and the like) is its own sibling key, never packed into the prose.
- `message` never promises a stderr line beside the object: `rule`'s refusal prints `ERROR: <sentence>` there (E-OUT-02), `check <sha> --json` prints the object alone (`docs/specs/check.spec.md`).
- A parser refusal without `--json` never changes shape: stdout stays empty and stderr carries argparse's own usage block and sentence, exactly as it did before the envelope reached this refusal at all.
- A command that declares no `--json` never answers in this envelope: `aco bootstrap --json` stays argparse's own text, and so does `aco release 42 --merged --jso`, an abbreviation OUT-09 refuses.
- An abbreviation never stands for a destructive flag: `aco reset --conf --f` refuses before any read, never acting as `--confirm --force-unreadable`.
- The board-address check of OUT-22 never reads the token file and never prints the address. It is an aid for cooperative agents, its cases are OUT-22's; `gh` used directly passes it by, and replacing the token is the remedy for a published one.
- A `--repo` path, bare owner, third segment, or `.`/`..` name is never dropped for the checkout's own remote: it refuses by name (OUT-08).
- Only the GitHub CLI's own closing message of a rate limit, or an HTTP 429, marks a rate limit: the same words inside a body, a diff or a JSON answer, and a 403 that names no rate limit, never do.
- A non-zero exit never means a refusal on its own: a command may name a further code for an answer it did give, and its own spec owns that code.
- `bootstrap`, `reset`, `start`, and `adopt` never gain a `--json` mode of their own (each command's own product decision, not a pending migration): each names it in its own `## Never` (`docs/specs/bootstrap.spec.md`, `docs/specs/reset.spec.md`, `docs/specs/start.spec.md`, `docs/specs/adopt.spec.md`).

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local
bare repository with `main` at one commit, a git identity, `origin/HEAD`,
and `ACO_AGENT` set to `Ada`; `<item-id>` is the state-ref id a session
itself minted, `<n>` that same item's own bare number.

### E-OUT-01 -- a success envelope, `ok`/`reason` first

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open with one open option line, `<hash>` its `card_hash`

```console
$ aco rule <item-id> --line 1 --option A --via chat --card-hash <hash> --json
{"ok": true, "reason": "ruled", "item": <n>, "index": 1, "ruling": "A", "ruled_on": "<ruled-on>", "open": 0}
exit 0
```

### E-OUT-02 -- a refusal envelope, `reason` and `message`

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `items/aco-000001.md` hand-written with no `aco` block

```console
$ aco rule aco-000001 --line 1 --option A --via chat --card-hash sha256:0 --json
2> ERROR: item aco-000001 has a malformed aco block (body malformed: aco: no aco block); repair it with aco item edit aco-000001 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-000001 --json prints the body_hash
{"ok": false, "reason": "invalid_item", "message": "item aco-000001 has a malformed aco block (body malformed: aco: no aco block); repair it with aco item edit aco-000001 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-000001 --json prints the body_hash"}
exit 2
```

### E-OUT-03 -- a refusal before the named command starts

Setup: bare-remote, bootstrapped, `ACO_AGENT`, `GROK_SESSION_ID` and `CLAUDE_CODE_SESSION_ID` all unset

```console
$ aco claim 42 --scope src --json
2> ERROR: agent identity is required: pass --agent or set ACO_AGENT, GROK_SESSION_ID, or CLAUDE_CODE_SESSION_ID
{"ok": false, "reason": "precondition_failed", "message": "agent identity is required: pass --agent or set ACO_AGENT, GROK_SESSION_ID, or CLAUDE_CODE_SESSION_ID"}
exit 2
```

### E-OUT-04 -- a usage error the parser itself raises

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

```console
$ aco release --json
2> ERROR: one of the arguments --merged --abandoned is required
{"ok": false, "reason": "invalid_usage", "message": "one of the arguments --merged --abandoned is required"}
exit 2
```

Without `--json` the same invocation prints no object at all, only argparse's
own usage block and `aco release: error: one of the arguments --merged
--abandoned is required` on stderr, exit `2`.

### E-OUT-05 -- a `--repo` that names no OWNER/REPO

Setup: bare-remote, `storage = "state-ref"` tracked, no `refs/aco/state` yet

```console
$ aco --repo /tmp/x bootstrap
2> ERROR: repository must be OWNER/REPO, not '/tmp/x'
exit 2
$ aco --repo a/b/c next --json
2> ERROR: repository must be OWNER/REPO, not 'a/b/c'
{"ok": false, "reason": "invalid_usage", "message": "repository must be OWNER/REPO, not 'a/b/c'"}
exit 2
```

Neither call reaches git: `origin` still carries no `refs/aco/state`.

### E-OUT-06 -- an abbreviated option

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

```console
$ aco reset --conf --f
2> usage: aco [-h] [--version] [--repo REPO] ...
2> aco: error: unrecognized arguments: --conf --f
exit 2
$ aco status --js --json
2> ERROR: unrecognized arguments: --js
{"ok": false, "reason": "invalid_usage", "message": "unrecognized arguments: --js"}
exit 2
```

`refs/aco/state` is unchanged after the first call: no export, no delete.

### E-OUT-07 -- the check finds a write overwritten, then not verified

Setup: bare-remote, `storage = "github"`, fake `gh`, item `#90` open with one open option line, `ghost` editing `#90`'s body by hand right after `aco rule` wrote it

```console
$ aco rule 90 --line 1 --option A --via chat --card-hash <hash> --json
2> ERROR: #90 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z
{"ok": false, "reason": "overwritten", "kept": false, "message": "#90 body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z"}
exit 2
```

With the edit history unreadable instead, `ERROR: #90 body written, not verified (<cause>)` and `{"ok": false, "reason": "not_verified", "message": "#90 body written, not verified (<cause>)"}`.

With GraphQL's rate limit reached instead, the cause is OUT-13's sentence: `ERROR: #90 body written, not verified (GitHub's GraphQL rate limit is reached; it resets at 2026-11-19T20:15:27Z)` and `reason: "not_verified"`.

### E-OUT-08 -- the check refuses a body GitHub changed without a revision

Setup: bare-remote, `storage = "github"`, fake `gh`, item `#90` whose live body differs from its newest revision by `ghost` and was never transferred

```console
$ aco item edit 90 --caller operator --json
2> ERROR: #90 body not written: it differs from its newest revision by ghost at 2026-12-05T09:00:00Z without a revision of its own; restore that revision first: aco item edit 90 --restore-revision
{"ok": false, "reason": "changed", "recorded": false, "message": "#90 body not written: it differs from its newest revision by ghost at 2026-12-05T09:00:00Z without a revision of its own; restore that revision first: aco item edit 90 --restore-revision"}
exit 2
```

No PATCH is sent. A body that a revision by `ghost` changed after aco read it prints the first sentence of OUT-15 with `recorded: true`; with the edit history unreadable instead, `ERROR: #90 body not written: its edit history could not be read (<cause>)` and `reason: "not_written"`.

### E-OUT-09 -- a body holding the board's address with its token

Setup: bare-remote, `storage = "state-ref"`, the piped body holding `http://127.0.0.1:8765/#t=<board token>` with a real token in place of `<board token>`

```console
$ aco item new --title Friction --kind task --json
2> ERROR: the text holds the local board's address with its access token; use the item's own GitHub link, and give the board link only in chat
{"ok": false, "reason": "precondition_failed", "message": "the text holds the local board's address with its access token; use the item's own GitHub link, and give the board link only in chat"}
exit 2
```

Nothing is written.

### E-OUT-23 -- a body write GitHub answers with an error and no readable body names the status

Setup: bare-remote, `storage = "github"`, fake `gh`, item `#90`, its body PATCH answered HTTP 502 with an empty body

```console
$ aco item edit 90 --base <hash> < body.md
2> ERROR: GitHub answered HTTP 502: unexpected end of JSON input
exit 2
```
