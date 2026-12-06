# `aco outcome`

`aco outcome ITEM OUTCOME --why TEXT --evidence TEXT [--evidence TEXT …] --reopens-when TEXT [--ended-on DATE] [--shown-line N] [--json]`
records how an item's attempt ended: the outcome of the experiment an item's `[attempt]` table records,
never a lane's outcome (`lane_outcome`, `docs/specs/lane-record.spec.md`). It writes the table's five ending keys
(BODY-132..BODY-136) and, for `kept`, `shown` (BODY-170) in the item's turn (RULE-40), under both storages,
and prints one line. The forge closes
the item, never aco: the command neither closes nor reopens it. `--help` lists `--why`, `--evidence`,
`--reopens-when`, `--ended-on`, `--shown-line` and `--json`, each with a help line. This file owns the `ENDED` line, the
command's refusals and its `reason` vocabulary; `docs/specs/body-block.spec.md` owns the table's grammar,
`docs/specs/item.spec.md` the forge label `attempt` the other writes set (ITEM-83..ITEM-86), `docs/specs/output.spec.md`
the `--json` envelope (OUT-nn) and `docs/specs/storage-pin.spec.md` the state-ref forge gate (PIN-04). `<n>` is the
item's own number, a printed `#<n>` its `storage = "github"` form and the item id under
`storage = "state-ref"` (PIN-30); `<today>` is the run's UTC date, the clock RULE-38 reads.

## Behavior table

Decided by the head.

| state \ trigger | `aco outcome ITEM OUTCOME …` | `--json` |
|---|---|---|
| an open attempt, `OUTCOME` one of `taken_back`, `dropped`, `replaced` | OUTCOME-01, OUTCOME-03, OUTCOME-10, OUTCOME-14 | OUTCOME-12 |
| an open attempt, `kept` with the line he ruled on the board | OUTCOME-18 | OUTCOME-12 |
| `kept` without `--shown-line`, or `--shown-line` beside another outcome | OUTCOME-16, OUTCOME-17 | OUTCOME-13 |
| `--shown-line` names a line he did not rule on the board | OUTCOME-19 | OUTCOME-13 |
| `github`, the label after the write | OUTCOME-08 | OUTCOME-12 |
| `github`, the label cannot be set | OUTCOME-09 | OUTCOME-09 |
| `state-ref`, no label | OUTCOME-08 | OUTCOME-12 |
| a closed item | OUTCOME-07 | OUTCOME-12 |
| `OUTCOME` any other word | OUTCOME-02 | OUTCOME-13 |
| `--why`, `--evidence` or `--reopens-when` missing | OUTCOME-04 | OUTCOME-13 |
| `--evidence`, `--why` or `--reopens-when` the grammar refuses | OUTCOME-04 | OUTCOME-13 |
| `--ended-on` after today | OUTCOME-03 | OUTCOME-13 |
| an item with no `[attempt]` table | OUTCOME-05 | OUTCOME-13 |
| an attempt that already ended | OUTCOME-06 | OUTCOME-13 |
| item missing, a pull request or malformed; `--repo` under `state-ref` | OUTCOME-11 | OUTCOME-13 |
| a forge failure, the item's lock, the body check | OUTCOME-11 | OUTCOME-13 |
| `--help` | OUTCOME-15 | — |

- OUTCOME-01: On an open attempt it writes `outcome`, `ended_on`, `why`, `evidence` and `reopens_when`, every other key kept, and prints `ENDED <label> <outcome> <date>`, exit `0` (see E-OUTCOME-01).
- OUTCOME-02: `OUTCOME` is `kept`, `taken_back`, `dropped` or `replaced`; any other word refuses as the parser does, naming the four, before the item is read or written (see E-OUTCOME-02).
- OUTCOME-03: `--ended-on` is `YYYY-MM-DD` (else the parser refuses), default `<today>`; a later date refuses `--ended-on <date> is after today's UTC date <today>; an attempt cannot end later than today`.
- OUTCOME-04: `--why`, `--evidence` (repeatable, kept in order) and `--reopens-when` are required; a value the table's grammar refuses (BODY-135, BODY-136) refuses with its sentence, exit `2`.
- OUTCOME-05: An item whose block holds no `[attempt]` table refuses `<label> is no attempt: its block holds no attempt table`, `exit 2`, its bytes unchanged (see E-OUTCOME-03).
- OUTCOME-06: An attempt that already ended refuses `<label> already ended as <outcome> on <date>`, exit `2`, nothing written; only the five ending keys count; S5's form adds words to it.
- OUTCOME-07: Under `github` a closed item takes its outcome like an open one and stays closed, which repairs a close on the forge's page; under `state-ref` no closed item runs (BODY-160).
- OUTCOME-08: Under `github` the label `attempt` is set after the body write (ITEM-83); under `state-ref` no label is called.
- OUTCOME-09: A label the forge will not set keeps the ending: exit `2`, `partial_write` with `written` and `failed` (ITEM-85), naming `gh issue edit <n> --add-label attempt` (see E-OUTCOME-04).
- OUTCOME-10: The ending is written in the item's turn (RULE-40), the item read afresh under its lock; the command answers no card, so it leaves the item's wait signal (WAIT-12) alone.
- OUTCOME-11: A missing item, a pull request, a malformed body, `--repo` under `state-ref`, a forge failure, a held lock and the body check's answer refuse as RULE-07..RULE-11, RULE-41, RULE-43 do.
- OUTCOME-12: `--json` on success prints `reason: "ended"`, then `"item": <n>`, `"outcome": "<outcome>"`, `"ended_on": "<date>"`.
- OUTCOME-13: `--json` on a refusal prints the envelope with the table's `reason` and the sentence as `message`, `exit 2`.
- OUTCOME-14: The body written passes `aco check -`, its table in its place after `[step]` (BODY-137).
- OUTCOME-15: `aco --help` lists `outcome` among the commands, and `aco outcome --help` each of its flags with a help line.
- OUTCOME-16: `kept` without `--shown-line` refuses `kept needs --shown-line N, the line of this item he ruled on the board`, exit `2`, before the item is read.
- OUTCOME-17: `--shown-line` beside any other outcome refuses `--shown-line belongs only to the outcome kept`, exit `2`, before the item is read. An `N` that is no integer is refused by the parser.
- OUTCOME-18: `kept --shown-line N` on an open attempt writes the five ending keys and `shown = { line = N }` and prints `ENDED <label> kept <date>`, under both storages (see E-OUTCOME-05).
- OUTCOME-19: A line that BODY-173, BODY-174 or BODY-175 refuses refuses with that sentence, exit `2`, nothing written (see E-OUTCOME-05).

`reason`, by which refusal fired:

| refusal | `reason` |
|---|---|
| OUTCOME-05 (no table) | `not_an_attempt` |
| OUTCOME-06 (already ended) | `already_ended` |
| OUTCOME-11 (missing item, pull request, malformed body) | `invalid_item` |
| OUTCOME-02, OUTCOME-03, OUTCOME-04, OUTCOME-11 (`--repo` under `state-ref`), OUTCOME-16, OUTCOME-17, OUTCOME-19, the parser's own refusals | `invalid_usage` |
| OUTCOME-09 (the label) | `partial_write` |
| OUTCOME-11 (a forge failure, the item's lock) | `unavailable` |
| OUTCOME-11 (the body check answers the write) | `overwritten` (with `kept`), `not_verified`, `changed` (with `recorded`) or `not_written`, as OUT-11, OUT-16 and OUT-17 |

## Never

- `aco outcome` never closes, reopens or retypes an item, and never writes a key beside the five ending keys and kept's `shown`.
- `aco outcome` never ends an attempt twice: it refuses an ended one (OUTCOME-06), so an ending is written once and stays as written.
- `aco outcome` never dates an attempt's end after today (OUTCOME-03).
- `aco outcome` never calls a label under `state-ref` (OUTCOME-08).
- `aco outcome` never answers a card or touches an expectation line.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare repository with `main` at
one commit and a git identity; `<item-id>` is a state-ref id, `<n>` the item's number.

### E-OUTCOME-01 — an open attempt ends, text and `--json`

Setup: bare-remote, `storage = "state-ref"` tracked, `<item-id>` open with an `[attempt]` table of `tried` and `before`

```console
$ aco outcome <item-id> dropped --why "It drifted." --evidence "commit 89c3f5041" --reopens-when "The record is trusted again."
ENDED <item-id> dropped <today>
exit 0
$ aco outcome <item-id> replaced --why "Again." --evidence "x" --reopens-when "y" --json
2> ERROR: <item-id> already ended as dropped on <today>
{"ok": false, "reason": "already_ended", "message": "<item-id> already ended as dropped on <today>"}
exit 2
```

`aco item show <item-id>` reads the ended table back; the state ref gains one commit.

### E-OUTCOME-02 — a misspelling refuses before any read

Setup: bare-remote, `storage = "state-ref"` tracked

```console
$ aco outcome <item-id> kepts --why "w" --evidence "e" --reopens-when "r"
2> usage: aco outcome [-h] --why TEXT --evidence TEXT --reopens-when TEXT
2>                    [--ended-on DATE] [--shown-line N] [--json]
2>                    item {kept,taken_back,dropped,replaced}
2> aco outcome: error: argument outcome: invalid choice: 'kepts' (choose from kept, taken_back, dropped, replaced)
exit 2
```

### E-OUTCOME-03 — a later day and an item with no table refuse

Setup: bare-remote, `storage = "state-ref"` tracked, `<item-id>` open with no `[attempt]` table

```console
$ aco outcome <item-id> dropped --why "w" --evidence "e" --reopens-when "r" --ended-on 9999-01-01 --json
2> ERROR: --ended-on 9999-01-01 is after today's UTC date <today>; an attempt cannot end later than today
{"ok": false, "reason": "invalid_usage", "message": "--ended-on 9999-01-01 is after today's UTC date <today>; an attempt cannot end later than today"}
exit 2
$ aco outcome <item-id> dropped --why "w" --evidence "e" --reopens-when "r" --json
2> ERROR: <item-id> is no attempt: its block holds no attempt table
{"ok": false, "reason": "not_an_attempt", "message": "<item-id> is no attempt: its block holds no attempt table"}
exit 2
```

The stored item is unchanged after each refusal.

### E-OUTCOME-04 — the forge will not set the label

Setup: bare-remote, `storage = "github"`, fake `gh` whose label call fails with `label refused`, `#<n>` open with an `[attempt]` table

```console
$ aco outcome <n> dropped --why "w" --evidence "e" --reopens-when "r" --json
2> ERROR: #<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt
{"ok": false, "reason": "partial_write", "written": <n>, "failed": "set the label attempt on #<n>", "message": "#<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt"}
exit 2
```

Forge requests of the call: read `#<n>`, write its body, add the label `attempt`.

### E-OUTCOME-05 — a kept attempt names the line he ruled on the board

Setup: bare-remote, `storage = "state-ref"`, `<item-id>` open with an `[attempt]` table, line 1 ruled through `aco rule --via chat`, line 2 ruled on the board

```console
$ aco outcome <item-id> kept --why "w" --evidence "e" --reopens-when "r" --shown-line 1 --json
2> ERROR: attempt.shown.line 1 names no line of this item ruled on the board
{"ok": false, "reason": "invalid_usage", "message": "attempt.shown.line 1 names no line of this item ruled on the board"}
exit 2
$ aco outcome <item-id> kept --why "w" --evidence "e" --reopens-when "r" --shown-line 2
ENDED <item-id> kept <today>
exit 0
```

The stored item is unchanged after the refusal; `aco item show <item-id>` reads `shown = { line = 2 }` after the success.
