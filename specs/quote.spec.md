# `aco quote`

`aco quote ITEM --text TEXT --source SOURCE [--json]` records his words on an item's attempt: it appends one
`[[attempt.words]]` entry (BODY-178), stamped with the hash of its `text` and `source` (BODY-169), to the
`[attempt]` table of an item whose attempt runs or has ended, in the item's turn (RULE-40), under both
storages, and prints one line. The hash is what makes an edit of the quote in place detectable (BODY-177); a
mistyped quote is never changed in place but removed with `aco item edit` and recorded anew. This file owns
the `QUOTED` line, the command's refusals and its `reason` vocabulary; `specs/body-block.spec.md` owns the
entry's grammar, `specs/item.spec.md` the forge label `attempt` the other writes set (ITEM-83..ITEM-86),
`specs/outcome.spec.md` the refusal of an item with no attempt (OUTCOME-05), `specs/output.spec.md` the
`--json` envelope (OUT-nn) and `specs/storage-pin.spec.md` the state-ref forge gate (PIN-04). `<n>` is the
item's own number, a printed `#<n>` its `storage = "github"` form and the item id under
`storage = "state-ref"` (PIN-30).

## Behavior table

| state \ trigger | `aco quote ITEM --text TEXT --source SOURCE` | `--json` |
|---|---|---|
| a running or an ended attempt | QUOTE-01, QUOTE-04, QUOTE-08 | QUOTE-07 |
| `github`, the label after the write | QUOTE-05 | QUOTE-07 |
| `github`, the label cannot be set | QUOTE-05 | QUOTE-05 |
| `state-ref`, no label | QUOTE-05 | QUOTE-07 |
| `--text` or `--source` missing | QUOTE-02 | QUOTE-07 |
| a `--text` or `--source` the grammar refuses | QUOTE-02 | QUOTE-07 |
| an item with no `[attempt]` table | QUOTE-03 | QUOTE-07 |
| item missing, a pull request or malformed; `--repo` under `state-ref` | QUOTE-06 | QUOTE-07 |
| a forge failure, the item's lock, the body check | QUOTE-06 | QUOTE-07 |
| `--help` | QUOTE-09 | — |

- QUOTE-01: On a running or ended attempt it appends one `[[attempt.words]]` entry (`text` as given, `source`, `hash`) last, keeps every other key, prints `QUOTED <label> <hash>`, exit `0` (see E-QUOTE-01).
- QUOTE-02: `--text` and `--source` are required, else the parser refuses; a value BODY-154 refuses refuses with its sentence for `attempt.words[<i>]`, exit `2`, nothing written (see E-QUOTE-02).
- QUOTE-03: An item whose block holds no `[attempt]` table refuses `<label> is no attempt: its block holds no attempt table`, exit `2`, nothing written (see E-QUOTE-02).
- QUOTE-04: The entry is written in the item's turn (RULE-40), open or closed, under both storages; it answers no card and leaves the item's wait signal (WAIT-12) alone.
- QUOTE-05: Under `github` the label `attempt` follows the write (ITEM-83); a label the forge refuses keeps the entry, exit `2`, `partial_write` (ITEM-85). Under `state-ref` no label is called (see E-QUOTE-03).
- QUOTE-06: A missing item, a pull request, a malformed body (BODY-177's included), `--repo` under `state-ref`, a forge failure, a held lock and the body check's answer refuse as OUTCOME-11 does.
- QUOTE-07: `--json` on success prints `reason: "quoted"`, then `"item": <n>` and `"hash": "<hash>"`; on a refusal it prints the envelope with the table's `reason` and the sentence as `message`, exit `2`.
- QUOTE-08: The body written passes `aco check -`, every entry in its place after the `[attempt]` keys (BODY-180).
- QUOTE-09: `aco --help` lists `quote` among the commands, and `aco quote --help` lists `--text`, `--source` and `--json`, each with a help line.

`reason`, by which refusal fired:

| refusal | `reason` |
|---|---|
| QUOTE-03 (no table) | `not_an_attempt` |
| QUOTE-06 (missing item, pull request, malformed body) | `invalid_item` |
| QUOTE-02, QUOTE-06 (`--repo` under `state-ref`), the parser's own refusals | `invalid_usage` |
| QUOTE-05 (the label) | `partial_write` |
| QUOTE-06 (a forge failure, the item's lock) | `unavailable` |
| QUOTE-06 (the body check answers the write) | `overwritten` or `not_verified`, as OUT-11 |

## Never

- `aco quote` never changes, reorders or removes an entry, and never writes a key beside its one new entry.
- `aco quote` never closes, reopens or retypes an item, and never answers a card.
- `aco quote` never strips or rewrites `--text`: it is stored as given.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare repository with `main` at
one commit and a git identity; `<item-id>` is a state-ref id, `<n>` the item's number.

### E-QUOTE-01 — an ended attempt takes his words, and an edit of them is refused

Setup: bare-remote, `storage = "state-ref"` tracked, `<item-id>` closed with an ended `[attempt]` table

````console
$ aco quote <item-id> --text $'two\nlines ' --source "chat of today"
QUOTED <item-id> sha256:<64 hex digits>
exit 0
$ aco item edit <item-id> --base <body_hash> < BODY
2> ERROR: body malformed: attempt.words[0].hash: attempt.words[0] was edited after it was recorded; a corrected quote is recorded anew
exit 2
````

`aco item show <item-id> --json` reads the `text` back as `two\nlines `, unchanged; the state ref gains one
commit for the quote and none for the refused edit. `BODY` is the shown body with one word of `text` changed.

### E-QUOTE-02 — an item with no attempt and a blank text refuse

Setup: bare-remote, `storage = "github"`, fake `gh`, `#<n>` open with no `[attempt]` table, `#<m>` open with one

````console
$ aco quote <n> --text "words" --source "chat" --json
2> ERROR: #<n> is no attempt: its block holds no attempt table
{"ok": false, "reason": "not_an_attempt", "message": "#<n> is no attempt: its block holds no attempt table"}
exit 2
$ aco quote <m> --text " " --source "chat"
2> ERROR: attempt.words[0].text must be a non-empty string
exit 2
````

The stored item is unchanged after each refusal.

### E-QUOTE-03 — the forge will not set the label

Setup: bare-remote, `storage = "github"`, fake `gh` whose label call fails with `label refused`, `#<n>` open with an `[attempt]` table

````console
$ aco quote <n> --text "words" --source "chat" --json
2> ERROR: #<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt
{"ok": false, "reason": "partial_write", "written": <n>, "failed": "set the label attempt on #<n>", "message": "#<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt"}
exit 2
````

Forge requests of the call: read `#<n>`, write its body, add the label `attempt`.
