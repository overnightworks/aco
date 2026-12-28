# Item: new, show, edit, close

`aco item new`/`show`/`edit`/`close`: the one straight-to-`refs/aco/state`
item lifecycle, plus `item new`
under `storage = "github"`, which opens the GitHub issue itself.
This file owns each command's own flags (`--title`, `--kind`, `--parent`,
`--origin`, `--scope`, `--size`, `--whole`, `--caller`, `--now`, `--next`, `--done-when`,
`--audit`, `--not-a-twin`, and `item edit`'s `--now-append` and `--restore-revision`), the body `item new` builds from
them, its printed and `--json` shapes, `item edit`'s record-merge rule and the `--base` hash a
whole-body `item edit` names (ITEM-70..ITEM-76); `docs/specs/cut.spec.md`
owns the twin search `item new` shares with `cut` (CUT-29..CUT-31). `docs/specs/body-block.spec.md` also owns the stored
`size` field's own schema (BODY-57..BODY-59), cited by ITEM-20 rather than
restated, and the stored `whole` field's own schema (BODY-60..BODY-62),
cited by ITEM-23/24, and the `[caller]` table's schema (BODY-164..BODY-168),
cited by ITEM-87; `docs/specs/claim.spec.md` owns what `claim`/`start` do
with a stored `whole` (CLM-21/22).
`docs/specs/storage-pin.spec.md` already owns the storage-pin refusals under
`storage = "github"` (PIN-11), the id-argument grammar (PIN-08), the
fresh-id mint and its collision refusal (PIN-06, PIN-07, PIN-19), the unknown-
parent and unknown-id refusals (PIN-18, PIN-23, PIN-28), the `--origin` write
and its header read (PIN-20), and `item close`'s live-claim and already-
closed refusals (PIN-25..PIN-28); `docs/specs/body-block.spec.md` owns a stored
`scope` field's own schema (BODY-53..BODY-56) and `item edit`'s malformed-
body refusal (BODY-01..BODY-50, cited by PIN-24); `docs/specs/claim-record.spec.md`
owns the scope canonicalization grammar (CLAIM-19..CLAIM-23) `item new
--scope` reuses -- never CLAIM-18's comma-versioned-file check, which only
`aco claim`/`rescope` apply; `docs/specs/ref-store-cas.spec.md` owns the stale-oid refusal
(CAS-20) a second `item edit`/`item close` from the same snapshot meets,
and `item close`'s live-claim re-check on every write attempt (CAS-52);
`docs/specs/output.spec.md` owns the `--json` envelope itself (key order, `ok`,
`message`); this file names only its own `reason` vocabulary (ITEM-17,
ITEM-25, ITEM-32) and cites the others by ID, the check's `overwritten` and
`not_verified` (ITEM-66) included. A refusal prints `ERROR: <sentence>`
on stderr, exit `2`, and with `--json` also that envelope.
`<item-id>` is a minted `aco-xxxxxx` id, `<n>` its number, `<oid>`/`<sha>` the
runner's own git object ids. A printed `#<n>` outside `item show`'s header
is its `storage = "github"` form; under `storage = "state-ref"` it prints
`<item-id>` (PIN-30).

## Behavior table

| state \ trigger | `item new` | `item show` | `item edit` | `item close` |
|---|---|---|---|---|
| state-ref pin, default `--kind` | ITEM-01 | — | — | — |
| state-ref pin, `--kind container` | ITEM-02 | — | — | — |
| state-ref pin, `--parent` given | ITEM-03 | — | — | — |
| state-ref pin, `--scope` given | ITEM-04 | — | — | — |
| state-ref pin, `--scope` invalid | ITEM-05 | — | — | — |
| state-ref pin, `--origin` given | ITEM-19 | — | — | — |
| `--origin` malformed | ITEM-06 | — | — | — |
| `--title` empty or whitespace only, either storage | ITEM-36 | — | — | — |
| `--size` given, valid or invalid | ITEM-20 | — | ITEM-21, ITEM-22, ITEM-49, ITEM-51 | — |
| `--whole` given, valid or invalid | ITEM-23 | — | ITEM-24, ITEM-49, ITEM-51 | — |
| `--caller` given, valid or invalid | ITEM-87 | — | ITEM-88, ITEM-49, ITEM-51 | — |
| `--audit` naming an `[[audit]]` entry, or none declared, either storage | ITEM-102..ITEM-106 | — | — | — |
| `--now-append` given, valid or invalid | — | — | ITEM-90, ITEM-91, ITEM-92, ITEM-49, ITEM-51 | — |
| `--now-append` on a body with no valid block under `github` | — | — | ITEM-93 | — |
| `--size`, `--whole`, `--caller` or `--kind` naming the value already set | — | — | ITEM-64 | — |
| `--now-append` naming a sentence the `now` already ends with | — | — | ITEM-94 | — |
| `--repo` names another repository, discovered or not | ITEM-67, ITEM-68 | — | — | — |
| `--repo` names a repository whose checkout cannot be read | — | — | ITEM-78 | — |
| `--repo` names this checkout's own repository | ITEM-69 | — | — | — |
| a parent in another repository | — | ITEM-107 | — | — |
| ITEM is `OWNER/REPO#<n>`: another repository, this one, beside `--repo`, malformed | — | ITEM-108..ITEM-110, ITEM-112, ITEM-68, ITEM-78 | ITEM-108..ITEM-112, ITEM-68, ITEM-78 | — |
| the item's lock is held, or cannot be taken | — | — | ITEM-65 | — |
| prose piped without a block, or nothing piped, either storage | ITEM-58, ITEM-60 | — | — | — |
| a piped block a flag agrees with or contradicts, either storage | ITEM-59, ITEM-62, ITEM-89 | — | — | — |
| state-ref pin, a stored body leaving a section empty | ITEM-61 | — | — | — |
| `--parent` an open Task, or `--kind` given, either storage | ITEM-45, ITEM-46 | — | ITEM-47..ITEM-51 | — |
| an item, open or closed | — | ITEM-07, ITEM-82, ITEM-08, ITEM-56 | — | — |
| an unknown id | PIN-18 | ITEM-10 | PIN-23 | PIN-28 |
| `storage = "github"` | ITEM-26..ITEM-31 | ITEM-11 | ITEM-71, ITEM-75, ITEM-76 | PIN-11 |
| `storage = "github"`, a written body carrying an `[attempt]` table | ITEM-83, ITEM-85 | — | ITEM-84, ITEM-85 | — |
| `storage = "state-ref"`, a written body carrying an `[attempt]` table | ITEM-86 | — | ITEM-86 | — |
| an item's body, read for a whole-body `item edit` | — | ITEM-70 | ITEM-71 | — |
| `--base` no longer the body's hash, or the store's compare-and-swap lost | — | — | ITEM-72 | — |
| no `--base` | — | — | ITEM-73 | — |
| a piped body failing the shape check | — | — | ITEM-74 | — |
| `storage = "github"`, a piped body with no aco block, the item labelled idea or not | — | — | ITEM-79, ITEM-80 | — |
| `storage = "github"`, the `--parent` relation write fails | ITEM-32 | — | — | — |
| `storage = "github"`, GitHub drops the issue type | ITEM-34 | — | — | — |
| an open or recently closed look-alike title, either storage | ITEM-33 | — | — | — |
| `storage = "github"`, a re-run or an exact duplicate | ITEM-35 | — | — | — |
| a delivered `[record]`, present or absent | — | — | ITEM-12..ITEM-14 | — |
| no flag, and nothing piped or redirected | — | — | ITEM-63 | — |
| a delivered `blocked_by` the item does not carry, naming no item, a malformed item or the item itself, or one blocker twice | — | — | ITEM-43, ITEM-44 | — |
| a title or body whose stored bytes the read would refuse | ITEM-52 | — | ITEM-52, BODY-63 | — |
| `item show`/`edit`/`close --json` | — | ITEM-09, ITEM-101 | ITEM-15 | ITEM-16 |
| a malformed piped body | ITEM-27 | — | ITEM-25 | — |
| another item malformed | ITEM-37, ITEM-42 | ITEM-37 | ITEM-53, ITEM-54, PIN-29 | ITEM-53, ITEM-54, PIN-29 |
| an `items/` entry whose file name names no item | PIN-36 | PIN-35 | PIN-35 | PIN-35 |
| the item itself malformed | — | ITEM-38, ITEM-77 | ITEM-39..ITEM-41 | ITEM-38 |
| another item naming a blocker `items/` lacks | — | — | — | ITEM-55 |
| `--size`, `--whole`, `--caller` or `--now-append` on `github`, the body check answers the write | — | — | ITEM-66 | — |
| a GitHub issue body the check refuses before the write (OUT-15, OUT-17) | — | — | ITEM-100 | — |
| `--restore-revision` on `github`: restored, already equal, no revision, transferred after it | — | — | ITEM-95..ITEM-98 | — |
| `--restore-revision` under `state-ref` | — | — | ITEM-99 | — |
| a refusal reached with `--json` | ITEM-17, ITEM-18 | ITEM-17, ITEM-18 | ITEM-17, ITEM-18 | ITEM-17, ITEM-18 |

## `item new`

Ruled by the operator.

- ITEM-01: `aco item new --title TITLE` with no `--kind` and nothing piped mints the id, then writes the skeleton body once, `kind = "task"` in its `[record]`; PIN-06/PIN-07 own id and `--json` (see E-ITEM-01).
- ITEM-02: `--kind container` with nothing piped writes `Blocked by: nichts` ahead of the block, and `kind = "container"` in the stored `[record]` (see E-ITEM-01).
- ITEM-03: `--parent PARENT` sets `record.parent` to `PARENT`'s id, an open Task retyped first (ITEM-45); unlike `cut`'s child body, it never writes a `Parent: #<n>` line.
- ITEM-04: Repeated `--scope` values write a sorted top-level `scope = [...]` ahead of the `[record]` table, CLAIM-19..CLAIM-23's own canonical form (see E-ITEM-01).
- ITEM-05: A `--scope` value that is absolute, `..`, or `~`-prefixed refuses with CLAIM-19's own sentence; a duplicate refuses with CLAIM-21's `claim scope contains duplicate paths`, before any write.
- ITEM-19: `--origin`'s grammar is ASCII-only, case-insensitive `forge#n`/`host/owner/repo#n` tokens; an accepted value is stored in `record.origin` with its original case (PIN-20).
- ITEM-20: `--size S|M|L` writes the item's own top-level `size` (BODY-57..BODY-59); argparse refuses an invalid value first. `id`/`--json` stay ITEM-01's shape; `size` is never printed.

  ```
  $ aco item new --title "Ship it" --size M
  writes size = "M" at the block's top level, ahead of [record]
  ```
- ITEM-23: `--whole REASON` writes the item's own top-level `whole` (BODY-60..BODY-62), the same bound `claim`'s own `--whole` enforces; `claim`/`start` read it back when their own call names none (CLM-21).
- ITEM-87: `--caller operator|person|incident|ruling|agent` writes the item's own `[caller]` table with that `kind` (BODY-164..BODY-168); argparse refuses any other value first.

## `item new` in another repository

Decided by the head.

- ITEM-67: `aco --repo OWNER/NAME item new` naming another repository creates the item in its checkout, found by MCP-19's scan, under its own storage, rules and canonical remote (PIN-57).
- ITEM-57 (retired).
- ITEM-69: A `--repo` naming this checkout's own repository (its canonical remote's) creates the item here without any scan, so a checkout outside the configured root works; under `state-ref` PIN-04 refuses it.

## The body `item new` stores

Decided by the head.

- ITEM-58: Either storage keeps prose piped without a block byte for byte, CRLF and trailing blanks too, above a block the flags build in its line ending; a key no flag names stays `""` (see E-ITEM-16).
- ITEM-60: Under either storage `item new` reads a body from a file or pipe on stdin, never dropping it; a socket, terminal, `/dev/null` or closed stdin is never read.
- ITEM-61: Under `storage = "state-ref"`, each empty section prints one stderr line naming `item edit <item-id> --base <body_hash>` and `item show <item-id> --json` for the hash (see E-ITEM-01).
- ITEM-62: A piped block is stored verbatim when the flags add nothing to it under `storage = "github"`, otherwise in its canonical rendering, a comment typed inside it not kept.

## `item new` under `storage = "github"`

Decided by the head.

- ITEM-26: Under `storage = "github"`, `aco item new --title T < BODY` opens one GitHub issue titled `T` whose body is the piped one, its block built or completed from the flags (ITEM-58, ITEM-59).
- ITEM-27: The body to store passes `aco check <n>`'s own body check first; a failing body refuses exactly like ITEM-25, and nothing is created (see E-ITEM-08).
- ITEM-28: `--kind task|feature|container` sets the organization's own issue type `Task`, `Feature`, or `Container`, by name.
- ITEM-45: Under either storage, `--parent N` on an open Task retypes it Container after the twin search, before the create; stderr: `retyped #N to Container for its first child` (see E-ITEM-12).
- ITEM-30: Success prints `#<n>`, exit `0`; `--json` prints the envelope, `reason: "created"`, then `item` (`#<n>`) and `number`, the state-ref shape (see E-ITEM-07).
- ITEM-32: A failed `--parent` relation write refuses CUT-17's `created` sentence ending `; record that sub-issue relation on the forge by hand`, `--json` shaped as CUT-28.

## The twin search

Decided by the head.

- ITEM-33: Under either storage, `item new` runs `cut`'s twin search (CUT-29..CUT-31) before it creates, `--parent` excepted as `cut` excepts its container (see E-ITEM-07).
- ITEM-35: A re-run of the same GitHub `item new`, after a success, ITEM-32, or ITEM-34, meets its own issue as `possible twin #<n>`; `--not-a-twin` creates anyway, even an exact duplicate.

## `item show`

Decided by the head.

- ITEM-07: `aco item show ITEM` prints one header, `<id> · #<n> · <state> · parent <parent-or-none> · origin <origin-or-none>`, then the stored body as ITEM-56 shows it, exit `0` (see E-ITEM-02).
- ITEM-56: Text shows the body with each display control but the line feed escaped (NEXT-37): `a\x1b[2J` prints as typed; line breaks, TAB and `Größe` as is; `--json`'s `body` keeps it as stored.
- ITEM-08: A closed item prints ITEM-07's same header, `state closed`; closing rewrites the body's `[record]` with `state = "closed"`, `closed_at`, and `updated_at`, the rest byte-identical.
- ITEM-09: `aco item show ITEM --json` prints the envelope, `reason: "shown"`, then `item`, `number`, `state`, `parent`, `origin`, `body`, `body_hash`, `now`, `next` (unset ones `null`) (see E-ITEM-02).
- ITEM-82: `aco item show ITEM` reads the parent from the answer that carries the body, so a `github` show costs one request; under `state-ref` it reads the record, and a parent `items/` lacks refuses PIN-16.
- ITEM-11: `aco item show ITEM` under `storage = "github"` reads the forge issue's own body through ITEM-07/ITEM-09's same header and `--json` shape.
- ITEM-70: `item show --json`'s `body_hash` is `sha256:` and 64 lowercase hex digits over the UTF-8 body it shows, under both storages; the text header is unchanged (see E-ITEM-02).
- ITEM-101: `item show --json`'s `now` and `next` are the block's values with surrounding whitespace stripped, `null` when the block lacks them or cannot parse.

## `item edit`

Decided by the head.

- ITEM-12: Under `storage = "state-ref"`, `aco item edit ITEM --base HASH < BODY` takes `title`, `labels`, `blocked_by` from a delivered `[record]` when the piped body carries one valid (see E-ITEM-03).
- ITEM-13: `item edit`'s every other field — `parent`, `state`, `origin`, `kind`, `created_at`, `closed_at` — stays stored, except a malformed item (ITEM-39) or `--kind` (ITEM-47); `updated_at` moves to now.
- ITEM-14: A delivered body carrying no `[record]` table at all leaves `title`, `labels`, `blocked_by` unchanged too, exactly `item edit`'s own behaviour, except a malformed item (ITEM-39).
- ITEM-43: A delivered `blocked_by` refuses before any write when it names one blocker twice, `item <item-id> lists blocker <blocker-id> more than once`, or a new one naming no item, PIN-17's (see E-ITEM-11).
- ITEM-44: So does a new blocker naming a malformed item, PIN-14/PIN-15's then ITEM-38's, or the item itself, `item <item-id> is listed as its own blocker`; a stored list delivered unchanged is never re-judged.
- ITEM-15: `item edit ITEM --base HASH --json` prints the envelope, `reason: "edited"`, then `item`, `number`, `body_hash` of the body written, and under state-ref the written blob's `oid` (see E-ITEM-03).
- ITEM-72: The compare runs under the item's lock (RULE-40) on a fresh read; a changed body, or under state-ref a store write meanwhile (CAS-20), refuses `stale`, exit `2`, nothing written (see E-ITEM-19).
- ITEM-74: The body passes the shape check (ITEM-27; state-ref ITEM-39, ITEM-43, ITEM-44, ITEM-52) before the lock and refuses `body_invalid` (ITEM-25) whatever the base; ITEM-79 excepts one defect.
- ITEM-76: Under `storage = "github"` a write the body check answers (OUT-10) refuses with its sentence, exit `2`, `--json` OUT-11's `reason` and `kept` instead of ITEM-17's; the body is written.
- ITEM-100: Under `storage = "github"` a write OUT-15 or OUT-17 refuses prints that sentence, exit `2`, `--json` OUT-16's or OUT-17's `reason` and key; no writer sets the body.
- ITEM-79: Under `storage = "github"` a piped body with no aco block, and no other defect, is replaced like any body (ITEM-71, ITEM-72) when the item read under the lock carries the board's idea label.
- ITEM-80: Without that label the same body refuses `body_invalid` as ITEM-25 says, exit `2`, nothing written; a body that carries an aco block is checked as ITEM-74 says, labelled or not.
- ITEM-21: `item edit --size S|M|L` patches only the top-level `size`, reads no stdin, works under both storages; state-ref also bumps `record.updated_at`.

  ```
  $ aco item edit <item-id> --size L
  patches size = "L" only; every other field, including the body outside it, is untouched
  ```
- ITEM-90: `item edit --now-append TEXT` appends TEXT to the block's `now` after one space, an empty `now` taking TEXT alone; reads no stdin, works under both storages; state-ref also bumps `record.updated_at`.
- ITEM-65: `--size`/`--whole`/`--caller`/`--now-append` run in RULE-40's item turn: a held lock prints RULE-42's line; one they cannot take refuses as RULE-41, `reason: "precondition_failed"` (see E-ITEM-17).
- ITEM-66: A `--size`/`--whole`/`--caller`/`--now-append` write the body check answers (OUT-10) prints its sentence, exit `2`, `--json` OUT-11's `reason`, `kept`, not ITEM-17's; the field is set (see E-ITEM-18).
- ITEM-50: `--size`/`--whole`/`--caller`/`--now-append`/`--kind`/`--base` clash: argparse refuses a second, `argument <second>: not allowed with argument <first>`, exit `2`; so does a non-ITEM-70 `--base`.
- ITEM-51: A socket, terminal, `/dev/null` or closed stdin on `--kind`, `--size`, `--whole`, `--caller` or `--now-append` passes unread, as an agent harness hands a socket when nothing was piped.

## An item in another repository

Decided by the head.

- ITEM-107: `item show`, in text and `--json`, names a parent outside the repository the command runs in `OWNER/REPO#<n>`; a parent inside it stays ITEM-07's id (see E-ITEM-23).
- ITEM-108: `item show` and `item edit --now-append` also take another repository's item as `OWNER/REPO#<n>` and act in its checkout, found by MCP-19's scan, under its own storage, rules and lock (see E-ITEM-23).
- ITEM-109: `OWNER/REPO#<n>` naming this checkout's own repository is `#<n>` to `item show` and every form of `item edit`, without any scan, so a checkout outside the configured root works.
- ITEM-110: Beside `OWNER/REPO#<n>`, `--repo` is judged for this checkout as beside `#<n>`: PIN-04 under `state-ref`, PIN-53 for another repository, each before the scan, and nothing is written.

## `item close`

Decided by the head.

- ITEM-16: `aco item close ITEM --json` prints `reason: "closed"`, then `item`, `number`, `closed_at`, `parent_closable` (the parent hint); overlaps ITEM-09's `item`/`number` (see E-ITEM-04).
- ITEM-55: After the write, only hints: a `freed:` read another item refuses (PIN-16/17/34) prints LAND-38's or LAND-65's `hint:` line instead (`--json`: on stderr), exit `0` (see E-ITEM-15).

## One malformed item

Ruled by the operator.

- ITEM-37: Under `storage = "state-ref"`, an item whose file PIN-14/PIN-15 refuse never stops `item new`, nor `item show` of any other item.
- ITEM-42: That item's `record.title`, while it still reads as a non-empty string, joins ITEM-33's twin search as an open item's title.
- ITEM-53: Beside a malformed item, `item close` refuses only if it is its item, its parent, or a child, and `item edit --kind` only if it is its item or a child; any other malformed item stops neither (PIN-29).
- ITEM-54: For ITEM-53 and the board's child counts alike, a malformed item whose `[record]`, or its `parent`, does not read is an open child of every Container; one read without a parent is no child.
- ITEM-38: Reading that item (`item show`, `item close`, `item edit --size`/`--whole`/`--caller`/`--now-append`/`--kind`) refuses PIN-14/PIN-15's sentence, then E-ITEM-10's repair clause (naming `--base`).
- ITEM-77: `item show --json` of that item adds `body_hash` before `message`, over its stored bytes (a file that is not UTF-8 too), the base `item edit` compares under the lock (see E-ITEM-10).
- ITEM-39: `aco item edit <id> --base HASH < BODY` on that item takes BODY's complete `[record]` as the item's own, `updated_at` moved to now; BODY without a `[record]` refuses as ITEM-38 (see E-ITEM-10).
- ITEM-40: That `[record]`'s `parent` or `blocked_by` naming a missing item refuses PIN-16/PIN-17's sentence, a malformed one or the item itself ITEM-38's, before any write.

## The attempt label

Decided by the head.

The forge label `attempt` is a view of the body's `[attempt]` table (BODY-129..BODY-137): the read across
boards lists attempts by it. Three writes can add the table and each sets the label under
`storage = "github"`: `item new`, a whole-body `item edit` and `aco outcome` (OUTCOME-08). The narrow
writes (`--size`, `--whole`, `--caller`, `--now-append`, `--kind`, `rule`, `wait`, `cut`, `handover`, `rescope`) only keep a table
one of those three labelled. A table added outside aco, through `gh issue edit`, is labelled at the next
whole-body `item edit`.

- ITEM-83: Under `github`, `item new` with an `[attempt]` table in its body, open or ended, sets the label `attempt` on the created issue after the create; a body without one makes no label call.
- ITEM-84: Under `github`, a whole-body `item edit` whose written body has the table sets the label after its write, an `UNCHANGED` one too, so repeating the call finishes one whose label failed.
- ITEM-85: A label the forge will not set keeps the write: exit `2`, `reason: "partial_write"` with `written` (the issue) and `failed`, naming `gh issue edit <n> --add-label attempt` (see E-ITEM-20).
- ITEM-86: Under `storage = "state-ref"` neither write calls a label: the item carries none, and a reader finds an attempt by its table.

## The audit label

Decided by the head.

A recurring audit's distributor issue carries the label of its `[[audit]]` entry (PIN-58), which
NEXT-62..NEXT-68 read it by. `--audit` takes that label from the entry, its one owner, and combines
with every other flag of `item new`.

- ITEM-102: `aco item new --audit NAME` labels the new item with the label of the `[[audit]]` entry `NAME` of the target checkout's `.aco/board.toml`, ITEM-67's under `--repo` (see E-ITEM-22).
- ITEM-103: Under `storage = "state-ref"` that label is in the item's `[record]` `labels` from the one write that creates it.
- ITEM-104: Under `github` the label is set after the create, made if missing; if refused, exit `2`, `partial_write`: `gh issue edit <n> --add-label <label>`, plus ITEM-83's unset one (see E-ITEM-22).
- ITEM-105: A `github` type or `--parent` write failing after the create adds `; the label <label> was not set, set it with gh issue edit <n> --add-label <label>` to its ITEM-32 or ITEM-34 sentence.

## `--json` and the shared envelope

Decided by the head.

- ITEM-17: Every other runtime refusal from `item new`/`show`/`edit`/`close`, reached with `--json`, prints `docs/specs/output.spec.md`'s envelope, `reason: "precondition_failed"`, exit `2`.
- ITEM-18: An argparse-level refusal — a malformed `--origin`, a blank `--title`, or an item argument PIN-08 refuses — prints the `ERROR:` line, exit `2`, and under `--json` OUT-06's envelope.
- ITEM-25: A malformed piped body (`item edit`'s PIN-24, `item new`'s ITEM-27) reports `reason: "body_invalid"` instead, `defects` the same list `check -`'s own `--json` carries, exit `2`.

## Printed wording

Decided by the head.

- ITEM-81: Each row of the table below is one criterion under its own ID: when its trigger holds, the command prints or refuses with the third column's sentence exactly as written and as the fourth column says.

| ID | When | Prints or refuses | Then |
|---|---|---|---|
| ITEM-06 | `--origin FORGE#N` fails its grammar | `'<value>' is not an origin; use forge#n or host/owner/repo#n, e.g. gitlab#42` | exit `2`, before `item new`'s own body ever runs |
| ITEM-36 | Under either storage, an empty or whitespace-only `--title` | `--title must be a non-empty string` | exit `2`, before anything is read, created, or minted (see E-ITEM-09) |
| ITEM-68 | A `--repo`, or ITEM-108's repository, no discovered repository carries | `no repository <OWNER/NAME> found` | exit `2`, under `--json` as ITEM-25's `precondition_failed`, and writes nothing |
| ITEM-78 | A `--repo`, or ITEM-108's repository, whose checkout cannot be read | `repository <OWNER/NAME> is unreadable: <directory>: <reason>` | as MCP-18 lists it, exit `2`, `precondition_failed`, no write |
| ITEM-59 | A piped body keeps its prose and fence lines byte for byte; a flag names another value | `--<flag> <value> contradicts the piped block's <key> = <value>` | exit `2` (see E-ITEM-16) |
| ITEM-89 | A flag whose block value is a table, against a piped block holding another | `--caller { kind = "<kind>" } contradicts the piped block's caller = { kind = "<kind>" }` | exit `2`, nothing created |
| ITEM-29 | `--parent N` records the issue as `#N`'s sub-issue; `#N` not open, or neither Container nor Task | `#N is not an open container`, `#N is not a container` | exit `2` (see E-ITEM-08) |
| ITEM-46 | A retype GitHub drops | `GitHub did not set #N's type Container; set that type on the forge by hand` | exit `2`, before anything is created (see E-ITEM-12) |
| ITEM-31 | `--origin` under `storage = "github"` | `--origin needs storage = "state-ref"` | exit `2`, before stdin is read |
| ITEM-34 | An issue GitHub creates untyped | `created #<n> but GitHub did not set its type <Type>; set that type[ and record it under #<N>] on the forge by hand` | `--json` as CUT-28 |
| ITEM-10 | `aco item show ITEM` against an unknown id | `#<n> does not exist in <owner/repo>` | exit `2` |
| ITEM-52 | A state-ref write whose stored body PIN-14/PIN-15 would refuse | `<defect>; stored, that body would not read back, so nothing was written` | exit `2`, before any write (see E-ITEM-14) |
| ITEM-63 | With `--base`, a socket, terminal, `/dev/null` or closed stdin | `item edit <item-id> needs the new body on stdin: aco item edit <item> --base <hash> < body.md` | exit `2`, before any write |
| ITEM-71 | A whole-body `item edit` whose `--base` is the stored body's hash | `EDITED <item-id>` | replaces the body, exit `0`; github stores it as piped, under both storages (see E-ITEM-19) |
| ITEM-73 | No `--base` | `item edit <item-id> needs --base <hash>; aco item show <item> --json prints it` | exit `2`, before stdin is read or any write (see E-ITEM-19) |
| ITEM-75 | Under `storage = "github"` a body equal to the stored one | `UNCHANGED <item-id>` | `--json`: `reason: "unchanged"`, ITEM-15's keys; exit `0`, writing nothing; state-ref always writes (ITEM-13) |
| ITEM-22 | `item edit --size` | `EDITED #<n> size=<S\|M\|L>` | `--json`: the envelope, `reason: "edited"`, then `item`, `size`; an invalid value is refused by argparse before any write |
| ITEM-24 | `item edit --whole REASON` patches only the top-level `whole`, reads no stdin, works under both storages | `EDITED #<n> whole=<reason>` | `--json`: `reason: "edited"`, `item`, `whole` |
| ITEM-47 | `item edit --kind task\|container` sets only an open item's type, both storages; else `#<n> is not an open item` | `EDITED #<n> kind=<kind>` | `--json`: `item`, `number`, `kind` (see E-ITEM-13) |
| ITEM-48 | `--kind task` on an item with an open child | `#<n> has an open child; a container with open children stays a container` | exit `2`, before any write (see E-ITEM-13) |
| ITEM-49 | A file or pipe on the stdin of `--kind`, `--size`, `--whole`, `--caller` or `--now-append` | `item edit --<flag> reads no stdin; drop the redirect` | exit `2`, before any write |
| ITEM-64 | `--size`, `--whole`, `--caller` or `--kind` naming the value already set | `UNCHANGED #<n> <field>=<value>` | `--json`: `reason: "unchanged"`, ITEM-22/24/47/88's keys; exit `0`, and writes nothing |
| ITEM-88 | `item edit --caller KIND` writes only `[caller]`, reads no stdin, either storage, as ITEM-21 does `size` | `EDITED #<n> caller=<kind>` | `--json`: `reason: "edited"`, `item`, `caller` |
| ITEM-91 | `item edit --now-append TEXT` prints the `now` written, display controls escaped as ITEM-56 shows them | `EDITED #<n> now=<now>` | `--json`: `reason: "edited"`, `item`, `now` (as stored) |
| ITEM-92 | A TEXT that is empty, padded with a blank, holding a line break, TAB or display control, or over 512 characters | `--now-append must be one bounded non-empty line` | exit `2`, before any read |
| ITEM-93 | Under `github`, a body without a valid aco block (none, or no `now`) | `#<n> <body defect sentence>; item edit --now-append needs a valid aco block` | exit `2`, nothing written; state-ref: ITEM-38 |
| ITEM-94 | A `now` that already is TEXT or ends with one space and TEXT | `UNCHANGED #<n> now=<now>` | `--json`: `reason: "unchanged"`, ITEM-91's keys; exit `0`, and writes nothing |
| ITEM-95 | `item edit --restore-revision` writes the newest edit revision as the whole body (OUT-15) | `EDITED #<n>` | `--json`: ITEM-15's keys; no other field flag, no stdin body (ITEM-49) (see E-ITEM-21) |
| ITEM-96 | `--restore-revision` on an issue with no edit revision, or whose newest one was deleted | `#<n> has no edit revision to restore` | exit `2`, `reason: "precondition_failed"`, nothing written |
| ITEM-97 | `--restore-revision` after a later transfer | `#<n> was transferred after its newest revision; restoring it would re-point its references` | exit `2`, `precondition_failed`, nothing written |
| ITEM-98 | `--restore-revision` on a live body already equal to the newest revision | `UNCHANGED #<n>` | `--json`: `reason: "unchanged"`, ITEM-15's keys; exit `0`, writes nothing |
| ITEM-99 | `--restore-revision` under `storage = "state-ref"` | `--restore-revision reads GitHub's edit history; this board's storage is state-ref` | exit `2`, `precondition_failed`, before any read |
| ITEM-106 | `--audit NAME` naming no entry; `<names>` or `none` | `--audit '<name>' names no [[audit]] entry; .aco/board.toml declares <names>` | exit `2`, nothing read or written (see E-ITEM-22) |
| ITEM-41 | That `[record]` naming `state = "closed"` | `a repair records state = "open"; close <id> afterwards with aco item close <id>` | before any write |
| ITEM-111 | Any other `item edit` form on another repository's item | `item edit writes only --now-append in another repository; edit <OWNER/REPO>#<n> from that repository's checkout` | exit `2`, no write |
| ITEM-112 | An ITEM of `item show` or `item edit` with a `/` before its `#` that is no `OWNER/REPO#<n>` | `'<value>' is not OWNER/REPO#n`, or OUT-08's sentence | exit `2`, as ITEM-18 |

In the third column, `<...>` and `#N` stand for the value the command names; every other spec and test cites a row by its ID.

ITEM-63, ITEM-49 and ITEM-64 in a shell:

```console
$ aco item edit aco-00013a --base sha256:0000000000000000000000000000000000000000000000000000000000000000
2> ERROR: item edit aco-00013a needs the new body on stdin: aco item edit aco-00013a --base <hash> < body.md
exit 2
$ printf 'body\n' | aco item edit 484 --size S
2> ERROR: item edit --size reads no stdin; drop the redirect
exit 2
$ aco item edit 484 --size S
EDITED #484 size=S
$ aco item edit 484 --size S
UNCHANGED #484 size=S
exit 0
```

ITEM-90 to ITEM-94 in a shell, the `now` being `Ready.`:

```console
$ aco item edit 484 --now-append 'Landed with PR #7.'
EDITED #484 now=Ready. Landed with PR #7.
$ aco item edit 484 --now-append 'Landed with PR #7.'
UNCHANGED #484 now=Ready. Landed with PR #7.
exit 0
$ aco item edit 484 --now-append ''
2> ERROR: --now-append must be one bounded non-empty line
exit 2
$ aco item edit 72 --now-append 'Done.'
2> ERROR: #72 body malformed: aco: no aco block; item edit --now-append needs a valid aco block
exit 2
```

## Never

- `aco item new --scope` never applies CLAIM-25/CLAIM-26's wide-scope gate: a bare directory or four-plus paths write cleanly into the item's own `scope`; only a later `aco claim` on that item enforces width.
- `aco item new` under `storage = "github"` never adds a `Parent: #<n>` line or a `[record]` table to the piped body: the forge's own sub-issue relation and issue type carry both.
- `aco item show` never refuses merely for its storage value itself (ITEM-11 covers both); it does resolve the state-ref forge like `item new`/`edit`/`close`, so `--repo` there refuses same as `edit`/`close` (PIN-04, PIN-05); `item new` alone accepts another discovered repository's label in `--repo` (PIN-57); `item show` and `item edit --now-append` take it in ITEM (ITEM-108).
- `aco item edit`/`close` never reach ITEM-17's refusal object ahead of PIN-08's own argparse-level check: the item argument is parsed before either command body ever runs.

## Examples

`Setup: bare-remote` is a fresh work repository whose `origin` is a local bare
repository with `main` at one commit, a git identity, `origin/HEAD`, and
`ACO_AGENT` set to `Ada`; `<remote>`, `<tmp>`, and `<home>` are the runner's
own paths, `<item-id>` an id the session itself minted. Sessions whose stdin
carries a fenced block use a four-backtick console fence.

### E-ITEM-01 — a fresh task, then a scoped container

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped

```console
$ aco item new --title "Ship it"
<item-id>
2> <item-id> misses Now; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Next; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Done when; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
exit 0
$ aco item new --title "Docs pass" --kind container --scope docs/README.md --scope docs/PRODUCT.md --now "Cut." --next "Cut slice 1." --done-when "All slices landed." --json
{"ok": true, "reason": "created", "item": "<item-id-2>", "number": <n2>}
exit 0
```

### E-ITEM-02 — item show, text and `--json`

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped, `<item-id>`
already `aco item new --title "Ship it"`

````console
$ aco item show <item-id>
<item-id> · #<n> · open · parent none · origin none
```aco
version = 1
now = ""
next = ""
done_when = ""

[record]
title = "Ship it"
state = "open"
kind = "task"
labels = []
blocked_by = []
created_at = "<created_at>"
updated_at = "<updated_at>"
```
exit 0
$ aco item show <item-id> --json
{"ok": true, "reason": "shown", "item": "<item-id>", "number": <n>, "state": "open", "parent": null, "origin": null, "body": "```aco\nversion = 1\nnow = \"\"\nnext = \"\"\ndone_when = \"\"\n\n[record]\ntitle = \"Ship it\"\nstate = \"open\"\nkind = \"task\"\nlabels = []\nblocked_by = []\ncreated_at = \"<created_at>\"\nupdated_at = \"<updated_at>\"\n```\n", "body_hash": "sha256:<hex>", "now": "", "next": ""}
exit 0
````

### E-ITEM-03 — item edit, text and `--json`

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped, `<item-id>`
already open

````console
$ aco item edit <item-id> --base sha256:<hex> <<'BODY'
```aco
version = 1
now = "Cut on 19.09.2026."
next = "Build it."
done_when = "It is built."
```
BODY
EDITED <item-id>
exit 0
$ aco item edit <item-id> --base sha256:<hex> --json <<'BODY'
```aco
version = 1
now = "Cut on 19.09.2026."
next = "Ship it."
done_when = "It is built."
```
BODY
{"ok": true, "reason": "edited", "item": "<item-id>", "number": <n>, "body_hash": "sha256:<hex>", "oid": "<oid>"}
exit 0
````

### E-ITEM-04 — item close, text and `--json`

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped, `<item-a>`
open with no live claim, `<item-b>` open and blocked only by `<item-a>`,
`<item-c>` open with no live claim

```console
$ aco item close <item-a>
CLOSED <item-a>
freed: <item-b>
exit 0
$ aco item close <item-c> --json
{"ok": true, "reason": "closed", "item": "<item-c>", "number": <n-c>, "closed_at": "<closed_at>", "parent_closable": null}
exit 0
```

### E-ITEM-05 — the `storage = "github"` refusal

Setup: bare-remote, `.aco/board.toml` tracked with no `storage` key
(the default)

```console
$ aco item close 42
2> ERROR: the forge closes its issues; aco never governs them
exit 2
```

### E-ITEM-06 — `item edit --json` on a malformed piped body

Setup: bare-remote, `storage = "state-ref"` tracked, bootstrapped, `<item-id>` already open

```console
$ aco item edit <item-id> --base sha256:<hex> --json <<'BODY'
no block
BODY
{"ok": false, "reason": "body_invalid", "defects": ["body malformed: aco: no aco block"], "message": "body malformed: aco: no aco block"}
2> ERROR: body malformed: aco: no aco block
exit 2
```

### E-ITEM-07 — a GitHub issue under a container, then a twin

Setup: bare-remote, `.aco/board.toml` tracked with no `storage` key,
fake `gh`, open container `#90`, open task `#91` titled `Ship the importer`,
`#92` the next free number; `body.md` a complete `aco` block

```console
$ aco item new --title "Write the importer docs" --kind feature --parent 90 < body.md
#92
exit 0
$ aco item new --title "Ship importer" --json < body.md
{"ok": false, "reason": "precondition_failed", "message": "possible twin #91; pass --not-a-twin"}
2> ERROR: possible twin #91; pass --not-a-twin
exit 2
$ aco item new --title "Ship importer" --not-a-twin --json < body.md
{"ok": true, "reason": "created", "item": "#93", "number": 93}
exit 0
```

### E-ITEM-08 — refused before anything is created

Setup: as E-ITEM-07, `#85` closed, `#94` an open feature

```console
$ aco item new --title "Another slice" --parent 94 < body.md
2> ERROR: #94 is not a container
exit 2
$ aco item new --title "Another slice" --parent 85 < body.md
2> ERROR: #85 is not an open container
exit 2
$ aco item new --title "Another slice" --json <<'BODY'
no block
BODY
{"ok": false, "reason": "body_invalid", "defects": ["body incomplete: Now, Next, Done when"], "message": "body incomplete: Now, Next, Done when"}
2> ERROR: body incomplete: Now, Next, Done when
exit 2
```

### E-ITEM-09 — a blank title, refused before anything is minted

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked

```console
$ aco item new --title "   "
2> ERROR: --title must be a non-empty string
exit 2
$ aco item new --title "" --json
{"ok": false, "reason": "invalid_usage", "message": "--title must be a non-empty string"}
2> ERROR: --title must be a non-empty string
exit 2
```

### E-ITEM-10 — one malformed item, refused alone and repaired

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `items/aco-3e26d9.md` hand-written with `title = ""` in its `[record]`, `<item-id>` another open item, `repaired.md` a body whose block carries a complete `[record]`

```console
$ aco item show aco-3e26d9
2> ERROR: item aco-3e26d9 has a malformed aco block (body malformed: record.title: record.title must be a non-empty string); repair it with aco item edit aco-3e26d9 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-3e26d9 --json prints the body_hash
exit 2
$ aco item show aco-3e26d9 --json
2> ERROR: item aco-3e26d9 has a malformed aco block (body malformed: record.title: record.title must be a non-empty string); repair it with aco item edit aco-3e26d9 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-3e26d9 --json prints the body_hash
{"ok": false, "reason": "precondition_failed", "body_hash": "sha256:<hex>", "message": "item aco-3e26d9 has a malformed aco block (body malformed: record.title: record.title must be a non-empty string); repair it with aco item edit aco-3e26d9 --base <body_hash> and a body whose aco block carries a valid [record]; aco item show aco-3e26d9 --json prints the body_hash"}
exit 2
$ aco item new --title "Fresh item"
<item-id>
2> <item-id> misses Now; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Next; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
2> <item-id> misses Done when; aco item edit <item-id> --base <body_hash> fills it (hash: aco item show <item-id> --json)
exit 0
$ aco item edit aco-3e26d9 --base sha256:<hex> < repaired.md
EDITED aco-3e26d9
exit 0
```

### E-ITEM-11 — item edit refuses a blocker that does not resolve

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>`
open, `unknown.md` a body whose `[record]` names `blocked_by = ["aco-ffffff"]`
and no `items/aco-ffffff.md`, `itself.md` one naming `blocked_by = ["<item-id>"]`,
`twice.md` one naming `blocked_by = ["<blocker-id>", "<blocker-id>"]` of an open item

```console
$ aco item edit <item-id> --base sha256:<hex> < unknown.md
2> ERROR: item <item-id> lists blocker aco-ffffff, which does not exist
exit 2
$ aco item edit <item-id> --base sha256:<hex> < itself.md
2> ERROR: item <item-id> is listed as its own blocker
exit 2
$ aco item edit <item-id> --base sha256:<hex> < twice.md
2> ERROR: item <item-id> lists blocker <blocker-id> more than once
exit 2
```

### E-ITEM-12 — a Task parent becomes a Container with its first child

Setup: as E-ITEM-07, `#91` still the open task `Ship the importer`; in the second session GitHub drops the type, since the caller lacks push access

```console
$ aco item new --title "Document the importer" --parent 91 < body.md
2> retyped #91 to Container for its first child
#92
exit 0
$ aco item new --title "Document the importer" --parent 91 < body.md
2> ERROR: GitHub did not set #91's type Container; set that type on the forge by hand
exit 2
```

Under `storage = "state-ref"` the retype is its own write (CAS-71), and the child is created only if the parent still has the blob that retype wrote (CAS-70).

### E-ITEM-13 — a childless container turns Task, one with an open child stays

Setup: `storage = "state-ref"`, `<item-id>` a container with one uncut row and no open child, `<container-id>` a container with an open child

```console
$ aco item edit <item-id> --kind task
EDITED <item-id> kind=task
exit 0
$ aco item edit <container-id> --kind task
2> ERROR: <container-id> has an open child; a container with open children stays a container
exit 2
```

Under `storage = "state-ref"` `record.kind` and `updated_at` move and every other byte stays; under `storage = "github"` the issue's organization type moves, and a type GitHub drops refuses ITEM-46's sentence naming that type.

Under `storage = "state-ref"` a child written since the parent was read is caught by CAS-51 and CAS-70.

### E-ITEM-14 — a write the read would refuse lands nothing

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-id>` open, `vt.md` a body whose `[[slice]]` title is `"Line one\u000bLine two"`

```console
$ aco item edit <item-id> --base sha256:<hex> < vt.md
2> ERROR: body malformed: slice[0].title: slice[0].title of row 1 holds U+000B; a slice title stays on one line
exit 2
$ aco item new --title "$(printf 'a\377b')"
2> ERROR: body malformed: item: item file is not valid UTF-8; stored, that body would not read back, so nothing was written
exit 2
```

`refs/aco/state` keeps its tip after both refusals.

### E-ITEM-15 — a close stands although `freed:` does not read

Setup: bare-remote, bootstrapped, `storage = "state-ref"` tracked, `<item-a>` open with no live claim, `<item-m>` open with `blocked_by = ["aco-ffffff"]`, an id `items/` lacks

```console
$ aco item close <item-a>
CLOSED <item-a>
hint: could not read the board to report what this write freed (item <item-m> lists blocker aco-ffffff, which does not exist); run `aco board --json` once it is repaired
exit 0
$ aco item close <item-a>
2> ERROR: <item-a> is already closed (closed on <closed_at>)
exit 2
```

`refs/aco/state` holds the first close; the second refuses before any write.

### E-ITEM-16 — prose above a block the flags build, then a contradicting block

Setup: bare-remote, `.aco/board.toml` tracked with no `storage` key,
fake `gh`, `#95` the next free number; `body.md` a complete `aco`
block with `size = "S"`

```console
$ printf 'Ship the importer.\n' | aco item new --title "Import the feed" --now "Ready." --next "Build it." --done-when "Merged." --size S
#95
exit 0
$ aco item new --title "Import the archive" --size M < body.md
2> ERROR: --size "M" contradicts the piped block's size = "S"
exit 2
```

`#95`'s body is `Ship the importer.`, a blank line, then the block holding
`now`, `next`, `done_when` and `size = "S"`; the refused run creates nothing.

### E-ITEM-17 — a narrow edit waits for the item's lock, or cannot take it

Setup: bare-remote, bootstrapped, `<n>` open with a valid `aco` block, another `aco` writer of `<n>` running; then `XDG_STATE_HOME` naming a regular file

```console
$ aco item edit <n> --size L
2> waiting for the item lock at <state>/aco/item-locks/<digest>
EDITED #<n> size=L
exit 0
$ aco item edit <n> --size L --json
2> ERROR: cannot lock the item at <state>/aco/item-locks/<digest>: <detail>
{"ok": false, "reason": "precondition_failed", "message": "cannot lock the item at <state>/aco/item-locks/<digest>: <detail>"}
exit 2
```

The refused run reads and writes nothing.

### E-ITEM-18 — the check finds the `--size` write overwritten

Setup: bare-remote, `storage = "github"`, fake `gh`, `#<n>` open with a valid `aco` block, `ghost` editing `#<n>`'s body by hand right after `aco` wrote it

```console
$ aco item edit <n> --size L --json
2> ERROR: #<n> body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z
{"ok": false, "reason": "overwritten", "kept": false, "message": "#<n> body written, but overwritten in the meantime by ghost at 2026-11-08T10:05:00Z"}
exit 2
```

### E-ITEM-19 — a whole-body edit against the hash `item show` printed

Setup: bare-remote, `storage = "github"`, fake `gh`, `#<n>` open with a valid `aco` block; `body.md` a complete `aco` block; a second writer rules a line in `#<n>` after the first `item show`

```console
$ aco item show <n> --json
{"ok": true, "reason": "shown", "item": "<item-id>", "number": <n>, "state": "open", "parent": null, "origin": null, "body": "<body>", "body_hash": "sha256:<first>", "now": "<now>", "next": "<next>"}
exit 0
$ aco item edit <n>
2> ERROR: item edit #<n> needs --base <hash>; aco item show <n> --json prints it
exit 2
$ aco item edit <n> --base sha256:<first> < body.md
2> ERROR: #<n> changed since it was read (base sha256:<first>, now sha256:<second>); read it again with aco item show <n> --json and apply your change to that body
exit 2
$ aco item edit <n> --base sha256:<second> --json < body.md
{"ok": true, "reason": "edited", "item": "#<n>", "number": <n>, "body_hash": "sha256:<third>"}
exit 0
$ aco item edit <n> --base sha256:<third> < body.md
UNCHANGED #<n>
exit 0
```

An idea (`#<m>`, labelled as the board's `idea_label` says) takes a body with no aco block, ITEM-79; `#<n>`, without the label, refuses it, ITEM-80:

```console
$ aco item edit <m> --base sha256:<hash> < idea.md
EDITED #<m>
exit 0
$ aco item edit <n> --base sha256:<hash> < idea.md
2> ERROR: body malformed: aco: no aco block
exit 2
```

The refused runs write nothing; the stale one reads `#<n>` afresh under its lock first. In the refusal's `aco item show <item>`, `<item>` is the argument a command takes: the bare number under github, the item id under state-ref.

### E-ITEM-20 — the forge will not set the label of an attempt

Setup: bare-remote, `storage = "github"`, fake `gh` whose label call fails with `label refused`, `body.md` a complete `aco` block with an `[attempt]` table

```console
$ aco item new --title "Try the trial" --not-a-twin --json < body.md
2> ERROR: #<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt
{"ok": false, "reason": "partial_write", "written": <n>, "failed": "set the label attempt on #<n>", "message": "#<n> is written, but the label attempt was not set: label refused; set it with gh issue edit <n> --add-label attempt"}
exit 2
```

Forge requests of the call: create `#<n>`, add the label `attempt` to `#<n>`. The same message follows a whole-body `aco item edit <n> --base <hash> < body.md`, and repeating that call, once the cause is gone, sets the label.

### E-ITEM-21 — a body GitHub rewrote without a revision is restored from its newest revision

Setup: bare-remote, `storage = "github"`, fake `gh`, `#<n>` open whose live body differs from its newest revision (a body GitHub rewrote at a transfer), never transferred since

```console
$ aco item edit <n> --caller operator
2> ERROR: #<n> body not written: it differs from its newest revision by ghost at 2026-12-05T09:00:00Z without a revision of its own; restore that revision first: aco item edit <n> --restore-revision
exit 2
$ aco item edit <n> --restore-revision
EDITED #<n>
$ aco item edit <n> --restore-revision
UNCHANGED #<n>
$ aco item edit <n> --caller operator
EDITED #<n> caller=operator
```

The refused run sends no write. An issue transferred after its newest revision refuses `--restore-revision` with ITEM-97's sentence, and its edit with `--caller` is written as OUT-15 says.

### E-ITEM-22 — a distributor issue takes its audit's label

Setup: bare-remote, `.aco/board.toml` with no `storage` key and one `[[audit]]` entry `tests` with `label = "audit-tests"`, fake `gh`, `#<n>` the next free number; `body.md` a complete `aco` block

```console
$ aco item new --title "Test audit findings" --audit tests < body.md
#<n>
exit 0
$ aco item new --title "Test audit findings" --audit docs < body.md
2> ERROR: --audit 'docs' names no [[audit]] entry; .aco/board.toml declares tests
exit 2
```

The first call creates `#<n>` and then adds the label `audit-tests` to it; the second sends no forge request. Where the forge refuses the label with `label refused`, the first call exits `2` with `#<n> is written, but the label audit-tests was not set: label refused; set it with gh issue edit <n> --add-label audit-tests`.

### E-ITEM-23 — a parent in another repository, read and appended to by its printed name

Setup: the checkouts of `example/child` and `example/program` under the configured root, both `storage = "github"`, fake `gh`; #7 of `example/child` is a sub-issue of #1511 of `example/program`, whose `now` is `Ready.`; the commands run in `example/child`

```console
$ aco item show 7
aco-000007 · #7 · open · parent example/program#1511 · origin none
<body>
exit 0
$ aco item edit example/program#1511 --now-append 'The first slice landed.'
EDITED #1511 now=Ready. The first slice landed.
exit 0
$ aco item edit example/program#1511 --size S
2> ERROR: item edit writes only --now-append in another repository; edit example/program#1511 from that repository's checkout
exit 2
$ aco item show example/absent#4
2> ERROR: no repository example/absent found
exit 2
$ aco item show example/program#x
2> ERROR: 'example/program#x' is not OWNER/REPO#n
exit 2
```
